# linkedin_skill/actions/status.py
import logging
from typing import Dict, Any

from linkedin_skill.actions.connect import _SELECTORS as CONNECT_SELECTORS
from linkedin_skill.actions.nav import find_top_card, goto_page
from linkedin_skill.url_utils import public_id_to_url

logger = logging.getLogger(__name__)

_SELECTORS = {
    "pending_button": '[aria-label*="Pending"]',
    "invite_to_connect": CONNECT_SELECTORS["invite_to_connect"],
    "more_button": CONNECT_SELECTORS["more_button"],
    "connect_option": CONNECT_SELECTORS["connect_option"],
}


def get_connection_status(session, public_id: str) -> str:
    """Return connection status: 'connected', 'pending', or 'not_connected'.

    Checks API degree first (degree 1 = connected), then inspects the
    profile page UI for Pending / Connect buttons.
    """
    session.ensure_browser()
    logger.debug("Checking connection status → %s", public_id)

    from linkedin_skill.api.client import PlaywrightLinkedinAPI
    api = PlaywrightLinkedinAPI(session)
    degree = api.get_connection_degree(public_id)

    if degree == 1:
        logger.debug("API degree 1 → connected")
        return "connected"

    # Navigate to profile and inspect UI
    url = public_id_to_url(public_id)
    goto_page(session, action=lambda: session.page.goto(url), expected_url_pattern=f"/in/{public_id}", error_message="Failed to navigate to profile")
    session.wait()
    top_card = find_top_card(session)

    if top_card.locator(_SELECTORS["pending_button"]).count() > 0:
        logger.debug("UI → 'Pending' button — pending")
        return "pending"

    if top_card.locator(_SELECTORS["invite_to_connect"]).count() > 0:
        logger.debug("UI → 'Connect' button — not_connected")
        return "not_connected"

    if _has_connect_in_more(session, top_card):
        logger.debug("UI → 'Connect' in More menu — not_connected")
        return "not_connected"

    # No pending / connect indicators — already connected or unknown
    return "connected"


def _has_connect_in_more(session, top_card) -> bool:
    more = top_card.locator(_SELECTORS["more_button"])
    if more.count() == 0:
        return False
    more.first.click()
    session.wait()
    found = session.page.locator(_SELECTORS["connect_option"]).count() > 0
    if not found:
        session.page.keyboard.press("Escape")
    return found
