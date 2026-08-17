var BRIDGE_URL = 'http://localhost:8000/push';
var MAX_RETRIES = 3;

chrome.runtime.onMessage.addListener(function (msg, sender, sendResponse) {
  if (msg.type === 'getCookies') {
    chrome.cookies.getAll(
      {},
      function (allCookies) {
        var map = {};
        if (allCookies) {
          for (var i = 0; i < allCookies.length; i++) {
            var c = allCookies[i];
            if (c.domain.indexOf('arena.ai') !== -1) {
              map[c.name] = c.value;
            }
          }
        }
        console.log('[LMArena] Cookies found:', Object.keys(map));
        sendResponse(map);
      }
    );
    return true; // keep channel open for async response
  }

  if (msg.type === 'pushToBridge') {
    pushWithRetry(msg.payload, MAX_RETRIES, function (result) {
      sendResponse(result);
    });
    return true;
  }

  if (msg.type === 'getStatus') {
    chrome.storage.local.get(
      ['lastPush', 'lastStatus'],
      function (data) {
        sendResponse(data);
      }
    );
    return true;
  }

  if (msg.type === 'getBridgeStatus') {
    fetch('http://localhost:8000/status', { signal: AbortSignal.timeout(5000) })
      .then(function (r) { return r.json(); })
      .then(function (data) { sendResponse({ ok: true, data: data }); })
      .catch(function (err) { sendResponse({ ok: false, error: err.message }); });
    return true;
  }
});

function pushWithRetry(payload, retriesLeft, callback) {
  var attempt = MAX_RETRIES - retriesLeft + 1;
  fetch(BRIDGE_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
    .then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    })
    .then(function (data) {
      var now = Date.now();
      chrome.storage.local.set({
        lastPush: now,
        lastStatus: data.store || data,
      });
      console.log('[LMA Bridge] Push successful:', data);
      if (callback) callback({ ok: true, data: data });
    })
    .catch(function (err) {
      console.warn('[LMA Bridge] Push failed (attempt ' + attempt + '):', err);
      if (retriesLeft > 1) {
        setTimeout(function () {
          pushWithRetry(payload, retriesLeft - 1, callback);
        }, 2000);
      } else {
        if (callback) callback({ ok: false, error: err.message });
      }
    });
}
