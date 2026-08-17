(function () {
  'use strict';

  function fireEvent(token, action) {
    window.dispatchEvent(
      new CustomEvent('__lma_captcha', {
        detail: { token: token, action: action, timestamp: Date.now() },
      })
    );
  }

  function hookExecute(ep) {
    if (!ep || typeof ep.execute !== 'function') return;
    if (ep.execute.__lmaHooked) return;
    var orig = ep.execute.bind(ep);
    ep.execute = function (sitekey, opts) {
      if (sitekey && typeof sitekey === 'string') lmaSiteKey = sitekey;
      var p = orig(sitekey, opts);
      if (p && typeof p.then === 'function') {
        p.then(function (token) {
          fireEvent(token, (opts && opts.action) || 'chat_submit');
          return token;
        }).catch(function () {});
      }
      return p;
    };
    ep.execute.__lmaHooked = true;
  }

  function hookEnterprise(g) {
    if (!g) return;
    hookExecute(g.enterprise);
    var _ent = g.enterprise;
    Object.defineProperty(g, 'enterprise', {
      get: function () { return _ent; },
      set: function (v) { hookExecute(v); _ent = v; },
      configurable: true,
      enumerable: true,
    });
  }

  // Hook reCAPTCHA v2 render callback
  function hookV2Render(g) {
    if (!g || typeof g.render !== 'function') return;
    var origRender = g.render.bind(g);
    g.render = function (container, params) {
      if (params && typeof params.callback === 'function') {
        var origCallback = params.callback;
        params.callback = function (token) {
          window.dispatchEvent(
            new CustomEvent('__lma_captcha_v2', {
              detail: { token: token, timestamp: Date.now() },
            })
          );
          if (origCallback) origCallback(token);
        };
      }
      return origRender(container, params);
    };
  }

  // Hook if grecaptcha already exists
  if (window.grecaptcha) {
    hookEnterprise(window.grecaptcha);
    hookV2Render(window.grecaptcha);
  }

  // Hook when grecaptcha is set later
  var _grecaptcha = window.grecaptcha;
  var existingDesc = Object.getOwnPropertyDescriptor(window, 'grecaptcha');
  Object.defineProperty(window, 'grecaptcha', {
    get: function () { return _grecaptcha; },
    set: function (v) {
      hookEnterprise(v);
      hookV2Render(v);
      _grecaptcha = v;
      if (existingDesc && existingDesc.set) existingDesc.set(v);
    },
    configurable: true,
    enumerable: true,
  });

  // Poll: grecaptcha/enterprise may load or be replaced after our hook ran.
  // Idempotent thanks to the __lmaHooked marker.
  setInterval(function () {
    if (window.grecaptcha) {
      hookEnterprise(window.grecaptcha);
      hookV2Render(window.grecaptcha);
    }
  }, 1500);

  // Proactive minting: keep the bridge supplied with fresh tokens so rapid
  // agent prompts never fire without one. arena.ai's widget times out token
  // requests after ~15s and tokens die server-side after ~2min, so mint on a
  // 15s cadence and push immediately (age_ms stays tiny).
  var LMA_MINT_INTERVAL_MS = 20000;
  var LMA_MIN_SPACING_MS = 15000;
  var lmaLastMintAt = 0;
  var lmaMinting = false;
  var lmaFailCooldownUntil = 0;

  function lmaReportMint(ok, info) {
    window.dispatchEvent(
      new CustomEvent('__lma_mint_status', {
        detail: { ok: ok, info: info, ts: Date.now() },
      })
    );
  }

  // Discover the real v3 sitekey from the page's recaptcha script tag
  // (e.g. https://www.google.com/recaptcha/enterprise.js?render=KEY),
  // or from a recaptcha iframe URL (bframe ...&k=KEY).
  function lmaFindSiteKey() {
    var scripts = document.getElementsByTagName('script');
    for (var i = 0; i < scripts.length; i++) {
      var src = scripts[i].src || '';
      var m = src.match(/recaptcha(?:\.enterprise)?\.js\?(?:[^#]*&)?render=([^&]+)/);
      if (m && m[1]) return m[1];
    }
    var frames = document.getElementsByTagName('iframe');
    for (var j = 0; j < frames.length; j++) {
      var fsrc = frames[j].src || '';
      var fm = fsrc.match(/recaptcha\/bframe[^?]*\?[^#]*[&?]k=([^&]+)/);
      if (fm && fm[1]) return fm[1];
    }
    return null;
  }

  // Primary: real arena.ai v3 sitekey (from recaptcha/enterprise.js?render=
  // in the page HTML). Fallbacks: discovery + capture from page execute().
  var lmaSiteKey = '6LeTGMcsAAAAALuIlkVwIxaAuZA8VledA6d3Nnb0';

  function lmaMint(force) {
    if (lmaMinting) return;
    if (Date.now() < lmaFailCooldownUntil) return;
    if (Date.now() - lmaLastMintAt < (force ? LMA_MIN_SPACING_MS : LMA_MINT_INTERVAL_MS)) return;
    var g = window.grecaptcha;
    if (!g || !g.enterprise || typeof g.enterprise.execute !== 'function') {
      lmaReportMint(false, 'no grecaptcha.enterprise.execute');
      return;
    }
    if (!lmaSiteKey) lmaSiteKey = lmaFindSiteKey();
    lmaMinting = true;
    try {
      var p = g.enterprise.execute(lmaSiteKey, { action: 'chat_submit' });
      if (p && typeof p.then === 'function') {
        p.then(function (token) {
          lmaLastMintAt = Date.now();
          lmaFailCooldownUntil = 0;
          lmaReportMint(true, 'token sitekey=' + lmaSiteKey);
          fireEvent(token, 'chat_submit');
        }).catch(function (err) {
          lmaFailCooldownUntil = Date.now() + 20000;
          lmaReportMint(false, 'execute rejected: ' + (err && err.message || err));
        }).then(function () {
          lmaMinting = false;
        });
      } else {
        lmaMinting = false;
        lmaReportMint(false, 'execute did not return a promise');
      }
    } catch (e) {
      lmaMinting = false;
      lmaFailCooldownUntil = Date.now() + 20000;
      lmaReportMint(false, 'execute threw: ' + (e && e.message || e));
    }
  }

  // Fire the hook as soon as grecaptcha.enterprise exists, then keep re-arming.
  function lmaStartMinting() {
    var g = window.grecaptcha;
    if (g && g.enterprise && typeof g.enterprise.execute === 'function') {
      lmaMint();
    }
  }
  setInterval(lmaStartMinting, 5000);
  setTimeout(lmaStartMinting, 10000);

  // Content script triggers an immediate mint when the bridge buffer runs low.
  window.addEventListener('__lma_mint_now', function () {
    lmaMint(true);
  });
})();
