# linkedin_skill/actions/connect.py
import logging
from typing import Dict, Any

from linkedin_skill.actions.nav import find_top_card
from linkedin_skill.exceptions import SkipProfile, ReachedConnectionLimit

logger = logging.getLogger(__name__)

_SELECTORS = {
    "weekly_limit": 'div[class*="ip-fuse-limit-alert__warning"]',
    "invite_to_connect": (
        '[aria-label*="Invite"][aria-label*="to connect"]:visible, '
        'a:has(span:text-is("Connect")):visible, '
        'button:has(span:text-is("Connect")):visible'
    ),
    "error_toast": 'div[data-test-artdeco-toast-item-type="error"]',
    "more_button": (
        'button[aria-label="More"]:visible, '
        'button[id*="overflow"]:visible, '
        'button[aria-label*="More actions"]:visible, '
        'button:has(span:text-is("More")):visible'
    ),
    "connect_option": (
        'div[role="button"][aria-label^="Invite"][aria-label*=" to connect"], '
        'div[role="button"]:text-is("Connect"), '
        '[role="menuitem"][aria-label*="Connect"], '
        '[role="menuitem"]:has-text("Connect"), '
        'li:text-is("Connect"), '
        'span[role="button"]:text-is("Connect")'
    ),
    "send_now": 'button:has-text("Send now"), button[aria-label*="Send without"], button[aria-label*="Send invitation"]',
}


def send_connection_request(session, public_id: str) -> str:
    """Send a LinkedIn connection request (no note).

    Navigates to the profile page first. Returns 'pending' if sent,
    'not_connected' if the Connect button was not found.
    Raises ReachedConnectionLimit if the weekly invite cap is hit.
    """
    from linkedin_skill.actions.nav import goto_page
    from linkedin_skill.url_utils import public_id_to_url

    session.ensure_browser()
    url = public_id_to_url(public_id)
    goto_page(session, action=lambda: session.page.goto(url), expected_url_pattern=f"/in/{public_id}", error_message="Failed to navigate to profile")

    if not _connect_direct(session) and not _connect_via_more(session):
        logger.debug("Connect button not found for %s", public_id)
        return "not_connected"

    _click_without_note(session)
    _check_weekly_limit(session)

    logger.info("Connection request sent to %s", public_id)
    return "pending"


def _check_weekly_limit(session):
    if session.page.locator(_SELECTORS["weekly_limit"]).count() > 0:
        raise ReachedConnectionLimit("Weekly connection limit reached")


def _connect_direct(session) -> bool:
    session.wait()
    top_card = find_top_card(session)
    direct = top_card.locator(_SELECTORS["invite_to_connect"])
    if direct.count() == 0:
        return False
    direct.first.click()
    logger.debug("Clicked direct 'Connect' button")
    error = session.page.locator(_SELECTORS["error_toast"])
    if error.count() > 0:
        raise SkipProfile(error.inner_text().strip())
    return True


def _connect_via_more(session) -> bool:
    session.wait()
    top_card = find_top_card(session)
    page = session.page
    connect_option = page.locator(_SELECTORS["connect_option"])
    if connect_option.count() == 0:
        more = top_card.locator(_SELECTORS["more_button"])
        if more.count() == 0:
            return False
        more.first.click()
        session.wait()
    connect_option = page.locator(_SELECTORS["connect_option"])
    if connect_option.count() == 0:
        return False
    connect_option.first.click()
    logger.debug("Used 'More → Connect' flow")
    return True


def _click_without_note(session):
    session.wait()
    send_btn = session.page.locator(_SELECTORS["send_now"])
    send_btn.first.click(force=True)
    session.wait()
