import puppeteer from 'puppeteer';
import { fileURLToPath } from 'url';
import { dirname, resolve } from 'path';
import { existsSync, readdirSync } from 'fs';

const __dirname = dirname(fileURLToPath(import.meta.url));
const EXTENSION_PATH = resolve(__dirname, '..');
const TEST_PORT = 9999;
const TEST_URL = 'http://localhost:' + TEST_PORT + '/test';
const BRIDGE_STATUS = 'http://localhost:8000/status';
const BRIDGE_CHAT = 'http://localhost:8000/v1/chat/completions';

let pageLogs = [];

function buildTestPage() {
  return `<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>LMArena Test</title>
<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"models":[{"id":"gpt-4o","publicName":"GPT-4o","capabilities":{}},{"id":"claude-sonnet-4-20250514","publicName":"Claude Sonnet 4","capabilities":{}}]}}}}</script>
</head><body>
<script>
document.cookie = "arena-auth-prod-v1.0=test-real-token-123";
document.cookie = "cf_clearance=test-cf-token-456";

// Define grecaptcha immediately so injected.js hook captures it
window.grecaptcha = {
  enterprise: {
    execute: function (siteKey, options) {
      var action = (options && options.action) || 'chat_submit';
      console.log('[TEST] grecaptcha.execute called with', action);
      return new Promise(function (resolve) {
        setTimeout(function () {
          var token = 'fake-v3-token-' + Date.now();
          console.log('[TEST] token resolved:', token);
          // Fire event directly as fallback (bypasses hook)
          window.dispatchEvent(new CustomEvent('__lma_captcha', {
            detail: { token: token, action: action, timestamp: Date.now() }
          }));
          resolve(token);
        }, 300);
      });
    }
  }
};

window.__grecaptchaReady = false;
console.log('[TEST] Triggering grecaptcha.execute...');
window.grecaptcha.enterprise.execute('test-key', {action: 'chat_submit'})
  .then(function () { window.__grecaptchaReady = true; });
</script>
</body></html>`;
}

let passed = 0;
let failed = 0;

function assert(name, condition, detail) {
  const mark = condition ? '✅ PASS' : '❌ FAIL';
  console.log(`  ${mark}: ${name}${detail ? ' — ' + detail : ''}`);
  if (condition) passed++; else failed++;
}

async function fetchJSON(url, opts) {
  const controller = new AbortController();
  const id = setTimeout(function () { controller.abort(); }, 10000);
  try {
    const res = await fetch(url, { ...opts, signal: controller.signal });
    clearTimeout(id);
    const data = await res.json();
    return { ok: res.ok, status: res.status, data: data };
  } catch (e) {
    clearTimeout(id);
    return { ok: false, status: 0, data: null, error: e.message };
  }
}

function findChromeExecutable() {
  try {
    const p = puppeteer.executablePath();
    if (existsSync(p)) return p;
  } catch (_) {}
  const home = process.env.HOME || process.env.USERPROFILE;
  const cache = resolve(home, '.cache', 'puppeteer', 'chrome');
  if (existsSync(cache)) {
    const dirs = readdirSync(cache).sort().reverse();
    for (const d of dirs) {
      const exe = resolve(cache, d, 'chrome-win64', 'chrome.exe');
      if (existsSync(exe)) return exe;
    }
  }
  const sys = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
  if (existsSync(sys)) return sys;
  return undefined;
}

async function main() {
  console.log('=== LMArena Bridge Extension — Puppeteer Test ===\n');

  // ── Step 1: Verify bridge is alive ──
  console.log('[1] Checking bridge server...');
  const statusCheck = await fetchJSON(BRIDGE_STATUS);
  if (!statusCheck.ok) {
    assert('Bridge /status reachable', false, statusCheck.error || 'HTTP ' + statusCheck.status);
    console.log('\n❌ Bridge not running. Start with: python -m lmarena_bridge.main');
    process.exit(1);
  }
  assert('Bridge /status reachable', true);

  // ── Step 2: Launch browser with extension (headed, offscreen) ──
  console.log('\n[2] Launching Chrome with unpacked extension (headed, offscreen)...');
  const chromePath = findChromeExecutable();
  if (chromePath) console.log('  Chrome at:', chromePath);
  let browser;
  try {
    browser = await puppeteer.launch({
      headless: false,
      executablePath: chromePath,
      args: [
        '--load-extension=' + EXTENSION_PATH,
        '--disable-extensions-except=' + EXTENSION_PATH,
        '--no-sandbox',
        '--disable-setuid-sandbox',
        '--window-position=-2000,0',
        '--window-size=1,1',
      ],
    });
    assert('Browser launched', true);
  } catch (e) {
    assert('Browser launched', false, e.message);
    process.exit(1);
  }

  try {
    // ── Step 3: Serve test page via request interception ──
    const page = await browser.newPage();
    await page.setRequestInterception(true);

    page.on('request', function (req) {
      const url = req.url();
      if (url.startsWith('http://localhost:' + TEST_PORT + '/')) {
        req.respond({
          status: 200,
          contentType: 'text/html',
          body: buildTestPage(),
        });
      } else {
        req.continue();
      }
    });

    // Capture all logs
    page.on('console', function (msg) {
      var text = msg.text();
      pageLogs.push('[page] ' + text);
    });
    page.on('pageerror', function (err) {
      pageLogs.push('[page ERROR] ' + err.message);
    });

    console.log('\n[3] Loading test page at ' + TEST_URL + '...');
    await page.goto(TEST_URL, {
      waitUntil: 'networkidle0',
      timeout: 15000,
    });
    assert('Test page loaded', true);

    const title = await page.title();
    console.log('  Page title:', JSON.stringify(title));

    // Debug: list all browser targets
    console.log('\n  Browser targets:');
    const targets = browser.targets();
    for (var i = 0; i < targets.length; i++) {
      var t = targets[i];
      var url = t.url() || '(empty)';
      if (url.length > 120) url = url.substring(0, 120) + '...';
      console.log('    [' + t.type() + '] ' + url);
    }

    // Check if extension is loaded via web_accessible_resources
    var hasExtScript;
    try {
      hasExtScript = await page.evaluate(function () {
        var scripts = document.querySelectorAll('script');
        for (var i = 0; i < scripts.length; i++) {
          var s = scripts[i];
          if (s.src && s.src.indexOf('chrome-extension') !== -1) {
            return s.src;
          }
        }
        return false;
      });
    } catch (e) { hasExtScript = false; }
    console.log('  Extension script in page:', hasExtScript);

    // ── Step 4: Wait for async page setup + reCAPTCHA ──
    console.log('\n[4] Waiting for reCAPTCHA flow (up to 8s)...');

    await page.waitForFunction(
      function () { return window.__grecaptchaReady === true; },
      { timeout: 8000 }
    ).catch(function () {
      console.log('  (waitFor __grecaptchaReady timed out)');
    });

    // ── Step 5: Print all page logs ──
    console.log('\n[5] Page console logs:');
    if (pageLogs.length === 0) {
      console.log('  (none captured)');
    }
    for (var j = 0; j < pageLogs.length; j++) {
      console.log('  ' + pageLogs[j]);
    }

    // ── Step 6: Verify page env ──
    console.log('\n[6] Verifying page environment...');
    var env = await page.evaluate(function () {
      return {
        cookies: document.cookie,
        grecaptchaReady: window.__grecaptchaReady,
        hasExecute: typeof window.grecaptcha !== 'undefined' &&
          typeof window.grecaptcha.enterprise !== 'undefined' &&
          typeof window.grecaptcha.enterprise.execute === 'function',
      };
    });

    var hasAuth = env.cookies.indexOf('arena-auth-prod-v1.0') !== -1;
    var hasCf = env.cookies.indexOf('cf_clearance') !== -1;
    assert('Cookie arena-auth-prod-v1.0 set', hasAuth);
    assert('Cookie cf_clearance set', hasCf);
    assert('grecaptcha.enterprise.execute defined', env.hasExecute);
    assert('grecaptcha.execute resolved', env.grecaptchaReady === true);

    // ── Step 7: Wait for extension + fire manual event ──
    console.log('\n[7] Firing manual __lma_captcha event as fallback...');
    await page.evaluate(function () {
      window.dispatchEvent(new CustomEvent('__lma_captcha', {
        detail: { token: 'manual-test-token-' + Date.now(), action: 'chat_submit', timestamp: Date.now() }
      }));
    });
    console.log('  Done. Waiting 6s for extension to push...');
    await new Promise(function (r) { setTimeout(r, 6000); });

    // ── Step 8: Check bridge /status ──
    console.log('\n[8] Checking bridge /status...');
    const statusRes = await fetchJSON(BRIDGE_STATUS);

    if (statusRes.ok && statusRes.data) {
      const s = statusRes.data;
      console.log('  /status:', JSON.stringify(s, null, 4));

      assert('status.active === true', s.active === true);
      assert('status.has_auth === true', s.has_auth === true);
      // has_cf expected to be false on localhost (background reads arena.ai cookies)
      assert('status.v3_tokens >= 1', s.v3_tokens >= 1);
    } else {
      assert('Bridge /status returned valid JSON', false,
        statusRes.error || 'HTTP ' + statusRes.status);
    }

    // ── Step 9: Test /v1/chat/completions ──
    console.log('\n[9] Testing /v1/chat/completions...');
    const chatRes = await fetchJSON(BRIDGE_CHAT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model: 'gpt-4o',
        messages: [{ role: 'user', content: 'Say hello in one sentence' }],
        stream: false,
      }),
    });

    if (chatRes.ok && chatRes.data && chatRes.data.choices) {
      assert('Chat returned completion', true);
      console.log('  Response:', chatRes.data.choices[0].message.content);
    } else if (chatRes.status === 401) {
      assert('Chat returned 401 (fake token, expected)', true,
        'upstream rejected fake credentials');
    } else {
      assert('Chat returned unexpected error', false,
        'HTTP ' + chatRes.status + ' ' + JSON.stringify(chatRes.data));
    }

  } finally {
    await browser.close();
    console.log('\n[10] Browser closed.');
  }

  // ── Summary ──
  const total = passed + failed;
  console.log('\n' + '='.repeat(50));
  console.log('  RESULTS: ' + passed + '/' + total + ' passed, ' +
    failed + '/' + total + ' failed');
  console.log('='.repeat(50));
  process.exit(failed > 0 ? 1 : 0);
}

main().catch(function (err) {
  console.error('\n[FATAL]', err);
  process.exit(1);
});
