# linkedin_skill/browser.py
"""Standalone browser session — no Django, no ORM.

Credentials: username + password (first run logs in, cookies saved to file).
Subsequent runs load cookies from the file and skip the login page.
"""
from __future__ import annotations

import json
import logging
import random
import time
from functools import cached_property
from pathlib import Path

from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth

from linkedin_skill.conf import (
    BROWSER_DEFAULT_TIMEOUT_MS,
    BROWSER_LOGIN_TIMEOUT_MS,
    BROWSER_SLOW_MO,
    HUMAN_TYPE_MIN_DELAY_MS,
    HUMAN_TYPE_MAX_DELAY_MS,
    MIN_DELAY,
    MAX_DELAY,
)

logger = logging.getLogger(__name__)

_AUTH_COOKIE_NAME = "li_at"

LINKEDIN_LOGIN_URL = "https://www.linkedin.com/login"
LINKEDIN_FEED_URL = "https://www.linkedin.com/feed/"

_LOGIN_SELECTORS = {
    "email": "input#username",
    "password": "input#password",
    "submit": 'button[type="submit"]',
}


def _human_type(locator, text: str):
    locator.type(text, delay=random.randint(HUMAN_TYPE_MIN_DELAY_MS, HUMAN_TYPE_MAX_DELAY_MS))


class BrowserSession:
    """Manages a Playwright browser session for LinkedIn automation.

    Args:
        username: LinkedIn email address.
        password: LinkedIn password.
        cookies_file: Path to persist session cookies (JSON). Created on first login.
        headless: Run browser in headless mode (default False — LinkedIn detects headless).
    """

    def __init__(
        self,
        username: str,
        password: str,
        cookies_file: str = "linkedin_cookies.json",
        headless: bool = False,
    ):
        self.username = username
        self.password = password
        self.cookies_file = Path(cookies_file)

        self._headless = headless
        self.page = None
        self.context = None
        self.browser = None
        self.playwright = None
        self._self_profile_cache: dict | None = None

    # ── browser lifecycle ────────────────────────────────────────────

    def ensure_browser(self):
        """Launch browser and log in (or restore saved session)."""
        if self.page and not self.page.is_closed():
            self._maybe_refresh_cookies()
            return
        self._start_session()

    def _start_session(self):
        storage_state = None
        if self.cookies_file.exists():
            storage_state = json.loads(self.cookies_file.read_text())
            logger.info("Loading saved session from %s", self.cookies_file)

        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=self._headless, slow_mo=BROWSER_SLOW_MO)
        self.context = self.browser.new_context(storage_state=storage_state)
        self.context.set_default_timeout(BROWSER_DEFAULT_TIMEOUT_MS)
        Stealth().apply_stealth_sync(self.context)
        self.page = self.context.new_page()

        if not storage_state:
            self._login()
            self._save_cookies()
            logger.info("Login successful — session saved to %s", self.cookies_file)
        else:
            self.page.goto(LINKEDIN_FEED_URL, wait_until="domcontentloaded", timeout=BROWSER_DEFAULT_TIMEOUT_MS)
            self.page.wait_for_load_state("load")

    def _login(self):
        logger.info("Logging in as %s", self.username)
        self.page.goto(LINKEDIN_LOGIN_URL, wait_until="domcontentloaded", timeout=BROWSER_DEFAULT_TIMEOUT_MS)
        self.page.wait_for_url(lambda url: "/login" in url, timeout=BROWSER_DEFAULT_TIMEOUT_MS)

        _human_type(self.page.locator(_LOGIN_SELECTORS["email"]), self.username)
        time.sleep(random.uniform(0.5, 1.5))
        _human_type(self.page.locator(_LOGIN_SELECTORS["password"]), self.password)
        time.sleep(random.uniform(0.5, 1.5))

        self.page.locator(_LOGIN_SELECTORS["submit"]).click()
        self.page.wait_for_url(lambda url: "/feed" in url, timeout=BROWSER_LOGIN_TIMEOUT_MS)
        self.page.wait_for_load_state("load")

    def _save_cookies(self):
        state = self.context.storage_state()
        self.cookies_file.write_text(json.dumps(state))

    def _maybe_refresh_cookies(self):
        if not self.cookies_file.exists():
            return
        cookie_data = json.loads(self.cookies_file.read_text())
        for cookie in cookie_data.get("cookies", []):
            if cookie.get("name") == _AUTH_COOKIE_NAME:
                expires = cookie.get("expires", -1)
                if expires > 0 and expires < time.time():
                    logger.warning("Auth cookie expired — re-authenticating")
                    self.close()
                    self._start_session()
                return

    def close(self):
        try:
            if self.context:
                self.context.close()
            if self.browser:
                self.browser.close()
            if self.playwright:
                self.playwright.stop()
        except Exception as e:
            logger.debug("Error closing browser: %s", e)
        finally:
            self.page = self.context = self.browser = self.playwright = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    # ── helpers ──────────────────────────────────────────────────────

    def wait(self, min_delay: float = MIN_DELAY, max_delay: float = MAX_DELAY):
        delay = random.uniform(min_delay, max_delay)
        logger.debug("Pause: %.2fs", delay)
        time.sleep(delay)
        if self.page and not self.page.is_closed():
            self.page.wait_for_load_state("load")

    # ── self profile (own URN, needed for messaging API) ─────────────

    @cached_property
    def self_profile(self) -> dict:
        """Return the authenticated user's own profile dict (fetched once, cached).

        The returned dict includes 'urn' which is required as mailbox_urn
        for the Voyager Messaging API.
        """
        if self._self_profile_cache:
            return self._self_profile_cache

        self.ensure_browser()

        # Navigate to /me/ and capture the redirect to the real profile URL
        self.page.goto("https://www.linkedin.com/in/me/", wait_until="domcontentloaded", timeout=BROWSER_DEFAULT_TIMEOUT_MS)
        self.page.wait_for_load_state("load")

        from urllib.parse import urlparse
        from linkedin_skill.url_utils import url_to_public_id

        public_id = url_to_public_id(self.page.url)
        if not public_id:
            raise RuntimeError(f"Could not resolve own public_id from {self.page.url}")

        from linkedin_skill.api.client import PlaywrightLinkedinAPI
        api = PlaywrightLinkedinAPI(self)
        profile, _ = api.get_profile(public_identifier=public_id)
        if not profile:
            raise RuntimeError(f"Could not fetch own profile for {public_id}")

        self._self_profile_cache = profile
        return profile

    def __repr__(self) -> str:
        return f"BrowserSession({self.username})"
