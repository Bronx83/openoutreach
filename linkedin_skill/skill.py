# linkedin_skill/skill.py
"""LinkedIn outreach skill — high-level tool functions for an AI agent.

All functions take a BrowserSession as their first argument. Create one with:

    from linkedin_skill.browser import BrowserSession
    session = BrowserSession(username="you@email.com", password="...")
    session.ensure_browser()

Then pass it to any function below.

Tool functions
--------------
search_profiles      Search by keyword → list of public_ids
fetch_profile        Fetch full profile data for a public_id
get_connection_status  Check if connected / pending / not_connected
send_connection      Send a connection request (no note)
send_message         Send a message to a profile
get_conversations    List all recent conversations
get_messages         Get messages with a specific profile
reply                Reply to a conversation
"""
from __future__ import annotations

import logging
import time

from linkedin_skill.browser import BrowserSession
from linkedin_skill.actions.search import search_people
from linkedin_skill.actions.search import fetch_profile as _fetch_profile
from linkedin_skill.actions.connect import send_connection_request
from linkedin_skill.actions.status import get_connection_status as _get_status
from linkedin_skill.actions.message import send_message as _send_message
from linkedin_skill.actions.conversations import get_conversation, get_all_conversations
from linkedin_skill.exceptions import ReachedConnectionLimit, SkipProfile

logger = logging.getLogger(__name__)


def search_profiles(session: BrowserSession, query: str, pages: int = 1) -> list[str]:
    """Search LinkedIn People for a keyword query.

    Args:
        session: Active BrowserSession.
        query: Search terms (e.g. "Head of Sales fintech London").
        pages: Number of result pages to scrape (10 profiles per page).

    Returns:
        List of LinkedIn public_ids (e.g. ["john-doe-123", "jane-smith"]).
    """
    return search_people(session, keyword=query, pages=pages)


def fetch_profile(session: BrowserSession, public_id: str) -> dict | None:
    """Fetch full Voyager profile data for a public_id.

    Returns a dict with keys: urn, full_name, headline, summary, location_name,
    positions, educations, connection_degree, url, etc.
    Returns None if the profile is private or deleted.
    """
    return _fetch_profile(session, public_id)


def get_connection_status(session: BrowserSession, public_id: str) -> str:
    """Return the connection status with a profile.

    Returns one of: 'connected', 'pending', 'not_connected'.
    """
    return _get_status(session, public_id)


def send_connection(session: BrowserSession, public_id: str) -> dict:
    """Send a LinkedIn connection request (no note).

    Returns:
        {"success": bool, "status": "pending" | "not_connected" | "already_connected",
         "error": str | None}
    """
    try:
        # Check if already connected / pending first
        status = get_connection_status(session, public_id)
        if status == "connected":
            return {"success": False, "status": "already_connected", "error": None}
        if status == "pending":
            return {"success": False, "status": "pending", "error": None}

        result = send_connection_request(session, public_id)
        return {"success": result == "pending", "status": result, "error": None}

    except ReachedConnectionLimit as e:
        return {"success": False, "status": "limit_reached", "error": str(e)}
    except SkipProfile as e:
        return {"success": False, "status": "skipped", "error": str(e)}
    except Exception as e:
        logger.error("send_connection failed for %s: %s", public_id, e)
        return {"success": False, "status": "error", "error": str(e)}


def send_message(
    session: BrowserSession,
    public_id: str,
    message: str,
    full_name: str | None = None,
) -> dict:
    """Send a message to a LinkedIn profile.

    Args:
        session: Active BrowserSession.
        public_id: Target profile's public identifier.
        message: Message text to send.
        full_name: Optional full name — improves the thread search fallback.

    Returns:
        {"success": bool, "error": str | None}
    """
    try:
        ok = _send_message(session, public_id=public_id, message=message, full_name=full_name)
        return {"success": ok, "error": None}
    except Exception as e:
        logger.error("send_message failed for %s: %s", public_id, e)
        return {"success": False, "error": str(e)}


def get_conversations(session: BrowserSession) -> list[dict]:
    """Return a list of recent conversations.

    Each entry: {"conversation_urn": str, "participants": [{"name": str, "urn": str}]}.
    """
    return get_all_conversations(session)


def get_messages(session: BrowserSession, public_id: str) -> list[dict] | None:
    """Get the message thread with a specific profile.

    Returns list of {"sender": str, "text": str, "timestamp": str, "is_outgoing": bool},
    sorted chronologically. Returns None if no conversation exists.
    """
    return get_conversation(session, public_id)


def reply(
    session: BrowserSession,
    public_id: str,
    message: str,
    full_name: str | None = None,
) -> dict:
    """Reply to an existing conversation with a profile.

    Same as send_message — LinkedIn's API doesn't distinguish new vs reply.

    Returns:
        {"success": bool, "error": str | None}
    """
    return send_message(session, public_id=public_id, message=message, full_name=full_name)


def connect_and_build_outreach_list(
    session: BrowserSession,
    query: str,
    pages: int = 1,
    delay_between: float = 3.0,
) -> list[dict]:
    """Search for profiles matching a query and send connection requests.

    A convenience wrapper for bulk outreach. Searches the query, then
    sends a connection request to each result that isn't already connected.

    Args:
        session: Active BrowserSession.
        query: Search query string.
        pages: Number of search result pages to process.
        delay_between: Seconds to wait between connection requests.

    Returns:
        List of {"public_id": str, "status": str, "error": str | None}.
    """
    public_ids = search_profiles(session, query=query, pages=pages)
    logger.info("Found %d profiles for query '%s'", len(public_ids), query)

    results = []
    for public_id in public_ids:
        result = send_connection(session, public_id)
        results.append({"public_id": public_id, **result})
        logger.info("%s → %s", public_id, result["status"])

        if result["status"] == "limit_reached":
            logger.warning("Weekly connection limit reached — stopping")
            break

        if delay_between > 0:
            time.sleep(delay_between)

    return results
