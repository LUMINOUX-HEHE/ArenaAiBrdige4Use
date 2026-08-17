var BRIDGE_STATUS_URL = 'http://localhost:8000/status';

function fmtTime(ts) {
  if (!ts) return 'Never';
  var d = new Date(ts);
  return d.toLocaleTimeString();
}

function updateUI(data) {
  var dot = document.getElementById('statusDot');
  var serverEl = document.getElementById('serverStatus');
  var lastPushEl = document.getElementById('lastPush');
  var hasAuthEl = document.getElementById('hasAuth');
  var hasCfEl = document.getElementById('hasCf');
  var v3CountEl = document.getElementById('v3Count');
  var modelCountEl = document.getElementById('modelCount');

  if (!data || !data.store) {
    // data from bridge /status
    if (data && data.active !== undefined) {
      dot.className = 'dot ' + (data.active ? 'green' : 'red');
      serverEl.textContent = data.active ? 'Active' : 'Inactive';
      hasAuthEl.textContent = data.has_auth ? 'Yes' : 'No';
      hasCfEl.textContent = data.has_cf ? 'Yes' : 'No';
      v3CountEl.textContent = data.v3_tokens || 0;
      modelCountEl.textContent = data.text_models || 0;
    }
  } else {
    var s = data.store;
    dot.className = 'dot ' + (s.active ? 'green' : 'red');
    serverEl.textContent = s.active ? 'Active' : 'Inactive';
    hasAuthEl.textContent = s.has_auth ? 'Yes' : 'No';
    hasCfEl.textContent = s.has_cf ? 'Yes' : 'No';
    v3CountEl.textContent = s.v3_tokens || 0;
    modelCountEl.textContent = (s.text_models || 0) + (s.image_models || 0);
  }

  if (data.lastPush) {
    lastPushEl.textContent = fmtTime(data.lastPush);
  }
}

function fetchBridgeStatus() {
  var errorEl = document.getElementById('errorMsg');
  errorEl.textContent = '';
  fetch(BRIDGE_STATUS_URL, { signal: AbortSignal.timeout(5000) })
    .then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    })
    .then(function (data) {
      chrome.storage.local.set({ lastStatus: data });
      updateUI(data);
    })
    .catch(function (err) {
      var dot = document.getElementById('statusDot');
      var serverEl = document.getElementById('serverStatus');
      dot.className = 'dot red';
      serverEl.textContent = 'Unreachable';
      errorEl.textContent = 'Bridge not running on :8000';
    });
}

function triggerManualPush() {
  var btn = document.getElementById('pushNow');
  btn.disabled = true;
  btn.textContent = 'Pushing...';
  var errorEl = document.getElementById('errorMsg');
  errorEl.textContent = '';

  chrome.tabs.query(
    { url: 'https://arena.ai/*' },
    function (tabs) {
      if (!tabs || tabs.length === 0) {
        errorEl.textContent = 'No arena.ai tabs open';
        btn.disabled = false;
        btn.textContent = 'Push Now';
        return;
      }
      // Send message to content script in first matching tab
      chrome.tabs.sendMessage(
        tabs[0].id,
        { type: 'manualPush' },
        function () {
          btn.disabled = false;
          btn.textContent = 'Push Now';
          if (chrome.runtime.lastError) {
            errorEl.textContent =
              'Could not reach content script - reload the extension, then refresh the arena.ai tab';
          } else {
            errorEl.textContent = 'Push triggered!';
            errorEl.style.color = '#4ade80';
          }
          setTimeout(fetchBridgeStatus, 2000);
        }
      );
    }
  );
}

function init() {
  fetchBridgeStatus();
  document.getElementById('pushNow').addEventListener('click', triggerManualPush);
  document.getElementById('checkStatus').addEventListener('click', fetchBridgeStatus);
}

document.addEventListener('DOMContentLoaded', init);
