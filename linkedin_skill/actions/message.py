# linkedin_skill/actions/message.py
import json
import logging
from typing import Dict, Any

from playwright.sync_api import Error as PlaywrightError, Locator

from linkedin_skill.actions.nav import goto_page, human_type
from linkedin_skill.url_utils import public_id_to_url

logger = logging.getLogger(__name__)

LINKEDIN_MESSAGING_URL = "https://www.linkedin.com/messaging/thread/new/"

_SELECTOR_CHAINS = {
    "message_button": [
        'button[aria-label*="Message"]:visible',
        'button:has-text("Message"):visible',
    ],
    "overflow_action": [
        'button[id$="profile-overflow-action"]:visible',
        'button[aria-label="More actions"]:visible',
        'main section button:has-text("More"):visible',
    ],
    "message_option": [
        'div[role="menu"] a[href*="/messaging/"]:visible',
        'div[role="menuitem"]:has-text("Message"):visible',
        'div[aria-label$="to message"]:visible',
        'li:has-text("Message"):visible',
    ],
    "message_input": [
        'div[role="textbox"][aria-label*="Write a message"]:visible',
        'div[role="textbox"][aria-label*="message"i]:visible',
        'div[class*="msg-form__contenteditable"]:visible',
        'div[contenteditable="true"]:visible',
    ],
    "send_button": [
        'button[type="submit"][class*="msg-form"]:visible',
        'form button[type="submit"]:visible',
        'button[type="submit"]:visible',
    ],
    "connections_input": [
        'input[role="combobox"][placeholder*="name"]',
        'input[class*="msg-connections"]',
        'input[placeholder*="Type a name"]',
        'input[type="text"][aria-owns]',
    ],
    "search_result_row": [
        'ul[role="listbox"] li[role="option"]',
        'div[class*="msg-connections-typeahead__search-result-row"]',
        'li[class*="search-result"]',
    ],
    "compose_input": [
        'div[role="textbox"][aria-label*="Write a message"]',
        'div[role="textbox"][aria-label*="message"i]',
        'div[class*="msg-form__contenteditable"]',
        'div[contenteditable="true"]',
    ],
    "compose_send": [
        'button[type="submit"][class*="msg-form"]',
        'button[class*="send-btn"]',
        'button[class*="send-button"]',
        'form button[type="submit"]',
        'button[type="submit"]',
    ],
}


def _find(page, key: str, timeout: int = 5000) -> Locator:
    chain = _SELECTOR_CHAINS[key]
    for sel in chain:
        loc = page.locator(sel)
        try:
            loc.first.wait_for(state="attached", timeout=timeout)
            return loc
        except (PlaywrightError, TimeoutError):
            continue
    raise PlaywrightError(f"No selector matched for '{key}'. Tried: {', '.join(chain)}")


def _open_compose_popup(session, page) -> bool:
    try:
        direct = _find(page, "message_button", timeout=3000)
        direct.first.click()
        return True
    except PlaywrightError:
        pass
    try:
        _find(page, "overflow_action").first.click()
        session.wait()
        _find(page, "message_option").first.click()
        return True
    except PlaywrightError:
        return False


def _type_message(session, page, message: str):
    input_area = _find(page, "message_input").first
    try:
        input_area.fill(message, timeout=10000)
    except Exception:
        input_area.click()
        page.evaluate(f"() => navigator.clipboard.writeText({json.dumps(message)})")
        session.wait()
        input_area.press("ControlOrMeta+V")
        session.wait()


def _click_send_and_verify(session, page) -> bool:
    send_btn = _find(page, "send_button").first
    send_btn.click(force=True)
    session.wait(4, 5)
    try:
        remaining = _find(page, "message_input", timeout=2000).first
        text = remaining.inner_text(timeout=2000).strip()
        if text:
            return False
    except (PlaywrightError, TimeoutError):
        pass
    return True


def send_message(session, public_id: str, message: str, full_name: str | None = None) -> bool:
    """Send a message to a LinkedIn profile. Returns True if sent.

    Tries three strategies in order:
    1. Compose popup on the profile page.
    2. /messaging/thread/new/ with name search (requires full_name).
    3. Voyager Messaging API fallback (requires profile URN in session cache).
    """
    url = public_id_to_url(public_id)
    goto_page(session, action=lambda: session.page.goto(url), expected_url_pattern=f"/in/{public_id}", error_message="Failed to navigate to profile")

    if _send_msg_popup(session, message):
        return True

    if full_name and _send_via_thread(session, public_id, full_name, message):
        return True

    if _send_via_api(session, public_id, message):
        return True

    logger.error("All send strategies failed for %s", public_id)
    return False


def _send_msg_popup(session, message: str) -> bool:
    session.wait()
    page = session.page
    try:
        if not _open_compose_popup(session, page):
            return False
        session.wait()
        _type_message(session, page, message)
        if not _click_send_and_verify(session, page):
            page.keyboard.press("Escape")
            session.wait()
            return False
        page.keyboard.press("Escape")
        session.wait()
        return True
    except (PlaywrightError, TimeoutError) as e:
        logger.error("Popup send failed: %s", e)
        return False


def _send_via_thread(session, public_id: str, full_name: str, message: str) -> bool:
    try:
        goto_page(session, action=lambda: session.page.goto(LINKEDIN_MESSAGING_URL), expected_url_pattern="/messaging", timeout=30_000, error_message="Failed to open messaging")
        conn_input = _find(session.page, "connections_input").first
        conn_input.fill("")
        session.wait(0.5, 1)
        human_type(conn_input, full_name, min_delay=10, max_delay=50)
        session.wait(2, 3)
        item = _find(session.page, "search_result_row").first
        dt = item.locator("dt").first
        name_in_result = dt.inner_text(timeout=5_000).split("•")[0].strip()
        if name_in_result.lower() != full_name.lower():
            logger.error("Recipient mismatch: expected '%s' got '%s'", full_name, name_in_result)
            return False
        item.scroll_into_view_if_needed()
        item.click(delay=200)
        session.wait(1, 2)
        human_type(_find(session.page, "compose_input").first, message, min_delay=10, max_delay=50)
        _find(session.page, "compose_send").first.click(delay=200)
        session.wait(0.5, 1)
        return True
    except (PlaywrightError, TimeoutError) as e:
        logger.error("Thread send failed: %s", e)
        return False


def _send_via_api(session, public_id: str, message: str) -> bool:
    from linkedin_skill.api.client import PlaywrightLinkedinAPI
    from linkedin_skill.api.messaging import send_message as api_send
    from linkedin_skill.actions.conversations import find_conversation_urn, find_conversation_urn_via_navigation

    api = PlaywrightLinkedinAPI(session)

    # Need the target profile URN — fetch profile to get it
    profile, _ = api.get_profile(public_identifier=public_id)
    if not profile:
        return False
    target_urn = profile.get("urn")
    if not target_urn:
        return False

    mailbox_urn = session.self_profile["urn"]
    conversation_urn = find_conversation_urn(api, target_urn, mailbox_urn)
    if not conversation_urn:
        conversation_urn = find_conversation_urn_via_navigation(session, target_urn)
    if not conversation_urn:
        logger.error("API send failed for %s — no conversation found", public_id)
        return False

    try:
        api_send(api, conversation_urn, message, mailbox_urn)
        return True
    except Exception as e:
        logger.error("API send failed for %s: %s", public_id, e)
        return False
