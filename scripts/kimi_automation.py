"""LM Arena (arena.ai) browser automation with Playwright.

Usage:
    python scripts/kimi_automation.py

Requires:
    pip install playwright
    playwright install chromium
"""

from __future__ import annotations

import json
import random
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import (
    ElementHandle,
    Page,
    sync_playwright,
)
from playwright.sync_api import TimeoutError as PlaywrightTimeout

ARENA_BASE_URL = "https://arena.ai"
DATA_DIR = Path("./data/arena")
DATA_DIR.mkdir(parents=True, exist_ok=True)
SESSION_FILE = DATA_DIR / "session.json"
FORM_SELECTOR = "form.flex.w-full.flex-col"
ARIA_HIDDEN_CHECK = f"""
    () => {{
        const form = document.querySelector('{FORM_SELECTOR}');
        return form && form.getAttribute('aria-hidden') !== 'true';
    }}
"""


@dataclass
class ArenaSession:
    eval_id: str | None = None
    created_at: str | None = None

    def save(self) -> None:
        SESSION_FILE.write_text(
            json.dumps({"eval_id": self.eval_id, "created_at": self.created_at}, indent=2)
        )

    @classmethod
    def load(cls) -> ArenaSession:
        if SESSION_FILE.exists():
            try:
                data = json.loads(SESSION_FILE.read_text())
                return cls(eval_id=data.get("eval_id"), created_at=data.get("created_at"))
            except (json.JSONDecodeError, KeyError):
                pass
        return cls()


@dataclass
class AutomationState:
    session: ArenaSession = field(default_factory=ArenaSession)
    page: Page | None = None
    last_message_time: float = 0.0
    pending_response: bool = False


state = AutomationState()


# ── helpers ──────────────────────────────────────────────────────────


def log(msg: str, level: str = "INFO") -> None:
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:12]
    print(f"[{ts}] [{level}] {msg}")


def random_delay(min_s: float = 2.0, max_s: float = 3.0) -> None:
    delay = round(random.uniform(min_s, max_s), 1)
    log(f"pacing: waiting {delay}s")
    time.sleep(delay)


# ── CAPTCHA handling ─────────────────────────────────────────────────


def handle_recaptcha(page: Page) -> bool:
    """Full CAPTCHA flow: wait for widget, click checkbox, wait for form to become interactive."""

    # Step 1: wait for reCAPTCHA iframe
    try:
        iframe_el = page.wait_for_selector(
            'iframe[src*="recaptcha"][src*="anchor"]',
            timeout=15000,
        )
        if not iframe_el:
            log("no reCAPTCHA iframe found", "WARN")
            return True
    except PlaywrightTimeout:
        log("no reCAPTCHA iframe appeared within 15s — proceeding")
        return True

    # Step 2: wait 2000ms for widget to fully initialize
    log("reCAPTCHA iframe detected, waiting 2000ms for widget init")
    time.sleep(2.0)

    iframe = iframe_el.content_frame()
    if not iframe:
        log("could not access reCAPTCHA iframe content", "ERROR")
        return False

    # Step 3: click checkbox (max 3 retries)
    clicked = False
    for attempt in range(1, 4):
        log(f"reCAPTCHA: clicking checkbox (attempt {attempt}/3)")
        try:
            checkbox = iframe.wait_for_selector(".recaptcha-checkbox-border", timeout=5000)
            if checkbox:
                checkbox.click()
                clicked = True
            else:
                log("reCAPTCHA checkbox not found", "WARN")
        except PlaywrightTimeout:
            log("reCAPTCHA checkbox not found within timeout", "WARN")

        time.sleep(1)

        # Step 4: wait for checkmark to confirm token generated
        try:
            checkmark = iframe.wait_for_selector(".recaptcha-checkbox-checked", timeout=3000)
            if checkmark:
                log("reCAPTCHA checkbox solved — token generated")
                clicked = True
                break
        except PlaywrightTimeout:
            log("no checkmark detected", "WARN")

        # Check for visual challenge
        try:
            challenge = iframe.wait_for_selector(".rc-imageselect-desc-wrapper", timeout=1000)
            if challenge:
                log(
                    "reCAPTCHA visual challenge (image grid) detected — "
                    "please solve it manually in the browser window",
                    "WARN",
                )
                input("Press Enter after solving the CAPTCHA manually...")
                clicked = True
                break
        except PlaywrightTimeout:
            pass

        if attempt < 3:
            log("retrying CAPTCHA click in 1s")
            time.sleep(1)

    if not clicked:
        log("reCAPTCHA checkbox could not be solved after 3 attempts", "ERROR")
        return False

    # Step 5: wait for CAPTCHA modal to CLOSE and form to become interactive
    log("waiting for CAPTCHA modal to close and form to become interactive")
    try:
        page.wait_for_function(ARIA_HIDDEN_CHECK, timeout=15000)
        log("form is visible and interactive — aria-hidden removed")
    except PlaywrightTimeout:
        log("form did not become interactive within 15s — trying direct check", "WARN")
        form = page.query_selector(FORM_SELECTOR)
        if form:
            hidden = form.get_attribute("aria-hidden")
            if hidden == "true":
                log("form is still aria-hidden=true after CAPTCHA", "ERROR")
                return False
            log("form found and not aria-hidden — proceeding")
            return True
        log("form not found in DOM at all", "ERROR")
        return False

    return True


def wait_for_form_ready(page: Page, timeout: float = 15.0) -> bool:
    """Wait until the form is no longer aria-hidden."""
    try:
        page.wait_for_function(ARIA_HIDDEN_CHECK, timeout=int(timeout * 1000))
        return True
    except PlaywrightTimeout:
        log("form not ready (aria-hidden still true) within timeout", "WARN")
        return False


# ── navigation / session ────────────────────────────────────────────


def navigate_to_evaluation(page: Page, eval_id: str | None = None) -> str | None:
    """Navigate to LM Arena and start/rejoin an evaluation session."""
    if eval_id:
        url = f"{ARENA_BASE_URL}/evaluation/{eval_id}"
        log(f"navigating to existing evaluation: {eval_id}")
    else:
        url = f"{ARENA_BASE_URL}/evaluation"
        log("navigating to create new evaluation")

    page.goto(url, wait_until="networkidle")
    log("network idle — page loaded")

    # Run full CAPTCHA flow
    if not handle_recaptcha(page):
        log("CAPTCHA flow failed", "ERROR")
        return None

    # Extract eval ID from URL
    new_eval_id = extract_eval_id(page)
    if new_eval_id:
        state.session.eval_id = new_eval_id
        state.session.created_at = datetime.now(timezone.utc).isoformat()
        state.session.save()
        log(f"eval_id: {new_eval_id}")
        return new_eval_id

    log("could not extract eval_id from URL", "ERROR")
    return None


def extract_eval_id(page: Page) -> str | None:
    """Extract evaluation ID from the current URL."""
    url = page.url
    log(f"current URL: {url}")

    m = re.search(r"/evaluation/([a-zA-Z0-9_-]+)", url)
    if m:
        return m.group(1)

    m = re.search(r"/post-to-evaluation/([a-zA-Z0-9_-]+)", url)
    if m:
        return m.group(1)

    m = re.search(r"evaluation[=/]([a-zA-Z0-9_-]+)", url)
    if m:
        return m.group(1)

    return None


def resume_or_create_evaluation(page: Page) -> str | None:
    """Reuse existing eval session or create a new one."""
    session = ArenaSession.load()
    state.session = session

    if session.eval_id:
        log(f"resuming existing evaluation: {session.eval_id}")
        return navigate_to_evaluation(page, eval_id=session.eval_id)

    log("no existing session — creating new evaluation")
    return navigate_to_evaluation(page, eval_id=None)


# ── send message ─────────────────────────────────────────────────────


def verify_ready(page: Page) -> bool:
    """Verify conditions before sending: eval ID set and form is interactive."""
    if not state.session.eval_id:
        log("PRE-SEND FAIL: eval_id is not set", "ERROR")
        return False

    extracted = extract_eval_id(page)
    if extracted and extracted != state.session.eval_id:
        log(
            f"PRE-SEND FAIL: eval_id mismatch "
            f"(stored={state.session.eval_id}, actual={extracted})",
            "ERROR",
        )
        return False

    # CRITICAL: do NOT interact with textarea while aria-hidden is true
    form = page.query_selector(FORM_SELECTOR)
    if form:
        hidden = form.get_attribute("aria-hidden")
        if hidden == "true":
            log("PRE-SEND FAIL: form is aria-hidden=true — CAPTCHA modal still blocking", "ERROR")
            return False

    # Check previous response complete
    gen_selector = '[class*="generating"], [class*="typing"], [class*="streaming"]'
    generating = page.query_selector(gen_selector)
    if generating:
        log("PRE-SEND: previous response still generating — waiting")
        try:
            page.wait_for_selector(gen_selector, state="hidden", timeout=30000)
            log("previous response completed")
        except PlaywrightTimeout:
            log("PRE-SEND FAIL: previous response did not complete within 30s", "ERROR")
            return False

    return True


def send_message(page: Page, text: str) -> bool:
    """Send a message in the current evaluation."""
    if not verify_ready(page):
        return False

    elapsed = time.time() - state.last_message_time
    if elapsed < 2.0:
        time.sleep(2.0 - elapsed)

    random_delay(2.0, 3.0)

    input_selectors = [
        f"{FORM_SELECTOR} textarea",
        f"{FORM_SELECTOR} [contenteditable=\"true\"]",
        f"{FORM_SELECTOR} [role=\"textbox\"]",
        'textarea[placeholder*="message"]',
        'textarea[placeholder*="Type"]',
        'textarea:not([type="hidden"])',
        '[role="textbox"]',
    ]

    input_el: ElementHandle | None = None
    for sel in input_selectors:
        input_el = page.query_selector(sel)
        if input_el:
            log(f"found input element with selector: {sel}")
            break

    if not input_el:
        log("could not find input element", "ERROR")
        return False

    input_el.click()
    time.sleep(0.3)
    input_el.fill(text)
    time.sleep(0.5)

    send_selectors = [
        f"{FORM_SELECTOR} button[type=\"submit\"]",
        'button:has-text("Send")',
        'button:has-text("Submit")',
        'button[type="submit"]',
        'svg[class*="send"]',
    ]
    sent = False
    for sel in send_selectors:
        send_btn = page.query_selector(sel)
        if send_btn:
            log(f"clicking send button: {sel}")
            send_btn.click()
            sent = True
            break

    if not sent:
        log("no send button found — trying Enter key")
        page.keyboard.press("Enter")

    state.last_message_time = time.time()
    state.pending_response = True
    log("message sent")
    return True


def wait_for_response(page: Page, timeout: float = 120.0) -> bool:
    """Wait for the AI to finish generating a response."""
    log("waiting for response...")
    try:
        page.wait_for_selector(
            '[class*="generating"], [class*="typing"], [class*="streaming"]',
            state="attached",
            timeout=15000,
        )
        log("generation indicator appeared")
    except PlaywrightTimeout:
        log("no generation indicator detected — response may already be complete")
        state.pending_response = False
        return True

    try:
        page.wait_for_selector(
            '[class*="generating"], [class*="typing"], [class*="streaming"]',
            state="hidden",
            timeout=timeout,
        )
        log("response generation complete")
        state.pending_response = False
        return True
    except PlaywrightTimeout:
        log("response did not complete within timeout", "WARN")
        return False


# ── error handling ────────────────────────────────────────────────────


def handle_429(page: Page, text: str) -> bool:
    """429 means form was aria-hidden when submission was attempted.
    Reload page, redo full captcha flow, wait for aria-hidden removal, then submit.
    """
    log("429 detected: form was aria-hidden during submission — reloading", "WARN")
    page.reload(wait_until="networkidle")

    if not handle_recaptcha(page):
        log("429 recovery: CAPTCHA flow failed on reload", "ERROR")
        return False

    if not wait_for_form_ready(page):
        log("429 recovery: form not ready after reload", "ERROR")
        return False

    log("429 recovery: page reloaded, CAPTCHA solved, form ready — retrying send")
    return send_message(page, text)


def handle_500(page: Page, text: str) -> bool:
    """500 server error: wait 10s, retry up to 3 times."""
    last_error: Exception | None = None
    for attempt in range(1, 4):
        log(f"500 server error: retry {attempt}/3, waiting 10s")
        time.sleep(10)
        try:
            result = send_message(page, text)
            if result:
                return True
        except Exception as e:
            last_error = e
            log(f"500 retry {attempt} failed: {e}", "ERROR")
    log(f"500 error persisted after 3 retries: {last_error}", "ERROR")
    raise last_error if last_error else RuntimeError("500 error unrecoverable")


# ── main loop ─────────────────────────────────────────────────────────


def interactive_loop(page: Page) -> None:
    """Interactive chat loop with proper error handling."""
    log("=== LM Arena interactive session started ===")
    print("\nType your messages (or /exit to quit, /new for new eval, /help for commands):\n")

    while True:
        try:
            user_input = input(">>> ").strip()
        except (EOFError, KeyboardInterrupt):
            log("interrupted")
            break

        if not user_input:
            continue

        if user_input.lower() in ("/exit", "/quit", "/q"):
            log("exiting interactive session")
            break

        if user_input.lower() in ("/new", "/neweval"):
            log("creating new evaluation")
            navigate_to_evaluation(page, eval_id=None)
            continue

        if user_input.lower() == "/help":
            print(
                "Commands:\n"
                "  /exit, /quit, /q  — exit the session\n"
                "  /new, /neweval    — start a new evaluation\n"
                "  /status           — show current session info\n"
                "  /help             — show this help\n"
                "  anything else     — send as a message to LM Arena"
            )
            continue

        if user_input.lower() == "/status":
            print(
                f"  eval_id:         {state.session.eval_id}\n"
                f"  created_at:      {state.session.created_at}\n"
                f"  current URL:     {state.page.url if state.page else 'N/A'}"
            )
            continue

        try:
            success = send_message(page, user_input)
            if not success:
                log("failed to send message", "ERROR")
                continue
        except Exception as e:
            estr = str(e)
            if "429" in estr or "aria-hidden" in str(page.content()).lower():
                log("429-like condition detected — running 429 recovery", "WARN")
                handle_429(page, user_input)
                continue
            elif "500" in estr:
                log("500 detected during send_message", "WARN")
                handle_500(page, user_input)
                continue
            else:
                log(f"unexpected error during send: {e}", "ERROR")
                continue

        wait_for_response(page)

    log("session ended")


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/125.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        state.page = page

        page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
        """)

        try:
            cid = resume_or_create_evaluation(page)
            if not cid:
                log("could not establish an evaluation session", "ERROR")
                browser.close()
                return

            interactive_loop(page)
        finally:
            log("closing browser")
            browser.close()


if __name__ == "__main__":
    main()
