// Inject injected.js into page context before any page script runs
var s = document.createElement('script');
s.src = chrome.runtime.getURL('injected.js');
s.onload = function () {
  this.remove();
};
(document.head || document.documentElement).appendChild(s);

var pendingCaptcha = null;
var lastUrl = location.href;
var lastPushedToken = null;
var mintStatus = null;

// Survive extension reloads: after chrome://extensions reloads the extension,
// still-running content scripts get an invalidated context and every
// chrome.runtime call throws. Swallow it and retry after the tab is refreshed.
function safeSendMessage(msg, cb) {
  try {
    if (!chrome.runtime || !chrome.runtime.id) {
      if (cb) cb();
      return;
    }
    chrome.runtime.sendMessage(msg, cb);
  } catch (e) {
    if (cb) cb();
  }
}

// Mint diagnostics from injected.js (included in pushes for remote debugging)
window.addEventListener('__lma_mint_status', function (e) {
  mintStatus = e.detail;
});

// Listen for reCAPTCHA tokens from injected.js
window.addEventListener('__lma_captcha', function (e) {
  var detail = e.detail;
  if (detail.token === 'pending' || detail.token === lastPushedToken) return;
  pendingCaptcha = {
    token: detail.token,
    action: detail.action,
    timestamp: detail.timestamp,
  };
  lastPushedToken = detail.token;
  doPush();
});

// Listen for reCAPTCHA v2 tokens from injected.js
window.addEventListener('__lma_captcha_v2', function (e) {
  var docCookies = {};
  document.cookie.split(';').forEach(function(pair) {
    var idx = pair.indexOf('=');
    if (idx < 0) return;
    docCookies[pair.slice(0, idx).trim()] = pair.slice(idx + 1).trim();
  });
  var authToken = docCookies['arena-auth-prod-v1.0'] || '';
  if (docCookies['arena-auth-prod-v1.1']) authToken += docCookies['arena-auth-prod-v1.1'];

  safeSendMessage({
    type: 'pushToBridge',
    payload: {
      cookies: docCookies,
      auth_token: authToken,
      v3_tokens: [],
      v2_token: { token: e.detail.token, age_ms: 0 },
      models: [],
      current_evaluation_id: currentEvalId(),
    },
  }, function() {});
});

function extractModels() {
  // Primary: inline scripts carrying "initialModels" (current arena.ai structure).
  // The data is JSON-escaped inside a large script blob, so match via regex.
  var scripts = [].slice.call(document.scripts);
  for (var i = 0; i < scripts.length; i++) {
    var src = scripts[i].textContent || '';
    if (src.indexOf('initialModels') === -1) continue;
    var re =
      /\\"id\\":\\"([0-9a-f-]{36})\\"[\s\S]{0,1500}?\\"publicName\\":\\"([^"]+)\\"[\s\S]{0,500}?\\"userSelectable\\":(true|false)/g;
    var models = [];
    var seen = {};
    var m;
    while ((m = re.exec(src))) {
      if (m[3] !== 'true' || seen[m[1]]) continue;
      seen[m[1]] = 1;
      models.push({ id: m[1], publicName: m[2], capabilities: {} });
    }
    if (models.length > 0) return models;
  }
  // Fallback: __NEXT_DATA__
  try {
    var el = document.getElementById('__NEXT_DATA__');
    if (!el) return [];
    var data = JSON.parse(el.textContent);
    var pageProps = data && data.props && data.props.pageProps;
    if (!pageProps) return [];
    var sources = [
      pageProps.models,
      pageProps.initialModels,
      pageProps.availableModels,
    ];
    for (var j = 0; j < sources.length; j++) {
      var modelsList = sources[j];
      if (Array.isArray(modelsList) && modelsList.length > 5) {
        return modelsList
          .filter(function (mm) {
            return mm && typeof mm.id === 'string' && mm.publicName;
          })
          .map(function (mm) {
            return { id: mm.id, publicName: mm.publicName, capabilities: mm.capabilities || {} };
          });
      }
    }
    for (var key in pageProps) {
      if (Array.isArray(pageProps[key]) && pageProps[key].length > 5) {
        var candidate = pageProps[key].filter(function (mm) {
          return mm && typeof mm.id === 'string' && mm.publicName;
        });
        if (candidate.length > 0) {
          return candidate.map(function (mm) {
            return { id: mm.id, publicName: mm.publicName, capabilities: mm.capabilities || {} };
          });
        }
      }
    }
  } catch (e) {
    console.warn('[LMA Bridge] Failed to parse __NEXT_DATA__:', e);
  }
  return [];
}

// Extract the eval id of the conversation currently open in the arena tab
// (URL shape: /c/<uuid>), so the bridge can post into it instead of creating.
function currentEvalId() {
  var m = location.pathname.match(/^\/c\/([0-9a-f-]{36})/i);
  return m ? m[1] : null;
}

function doPush() {
  // Read auth token directly from page's document.cookie
  // (chrome.cookies API can't see partitioned/path-restricted cookies)
  var docCookies = {};
  document.cookie.split(';').forEach(function(pair) {
    var idx = pair.indexOf('=');
    if (idx < 0) return;
    var key = pair.slice(0, idx).trim();
    var val = pair.slice(idx + 1).trim();
    docCookies[key] = val;
  });

  // Reconstruct split auth token (arena splits long values across v1.0 + v1.1)
  var authToken = docCookies['arena-auth-prod-v1.0'] || '';
  if (docCookies['arena-auth-prod-v1.1']) {
    authToken = authToken + docCookies['arena-auth-prod-v1.1'];
  }

  safeSendMessage(
    { type: 'getCookies' },
    function (cookieResponse) {
      if (chrome.runtime && chrome.runtime.lastError) return;
      var cookies = cookieResponse || {};

      // Override auth with page-readable cookie value
      if (authToken) {
        cookies['arena-auth-prod-v1.0'] = authToken;
      }

      var v3 = [];
      if (pendingCaptcha && pendingCaptcha.token && pendingCaptcha.token !== 'pending') {
        v3.push({
          token: pendingCaptcha.token,
          action: pendingCaptcha.action || 'chat_submit',
          age_ms: Date.now() - (pendingCaptcha.timestamp || Date.now()),
        });
      }
      var models = extractModels();
      safeSendMessage(
        {
          type: 'pushToBridge',
          payload: {
            cookies: cookies,
            auth_token: authToken,
            v3_tokens: v3,
            v2_token: null,
            models: models,
            debug_mint: mintStatus,
            current_evaluation_id: currentEvalId(),
          },
        },
        function() {}
      );
    }
  );
}

// Re-push on SPA navigation
function watchUrl() {
  var current = location.href;
  if (current !== lastUrl) {
    lastUrl = current;
    setTimeout(doPush, 1000);
  }
  requestAnimationFrame(watchUrl);
}

// Auto-supply: when the bridge's token buffer runs low, mint immediately.
function pollBridgeBuffer() {
  safeSendMessage({ type: 'getBridgeStatus' }, function (resp) {
    if (chrome.runtime && chrome.runtime.lastError) return;
    if (!resp || !resp.ok || !resp.data) return;
    var tokens = resp.data.v3_tokens;
    if (typeof tokens === 'number' && tokens < 6) {
      window.dispatchEvent(new CustomEvent('__lma_mint_now', {}));
    }
  });
}
setInterval(pollBridgeBuffer, 5000);

window.addEventListener('popstate', function () {
  setTimeout(doPush, 1500);
});

// Listen for manual push trigger from popup
chrome.runtime.onMessage.addListener(function (msg, sender, sendResponse) {
  if (msg.type === 'manualPush') {
    pendingCaptcha = null; // clear stale token
    doPush();
    sendResponse({ ok: true });
  }
});

// Initial push after DOM is ready
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', function () {
    setTimeout(doPush, 2000);
    setInterval(doPush, 60000);
    setTimeout(watchUrl, 3000);
  });
} else {
  setTimeout(doPush, 2000);
  setInterval(doPush, 60000);
  setTimeout(watchUrl, 3000);
}
