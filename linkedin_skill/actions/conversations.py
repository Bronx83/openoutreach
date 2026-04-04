# linkedin_skill/actions/conversations.py
import logging
from datetime import datetime, timezone

from linkedin_skill.api.messaging import fetch_conversations, fetch_messages, encode_urn

logger = logging.getLogger(__name__)


def find_conversation_urn(api, target_urn: str, mailbox_urn: str) -> str | None:
    """Find conversation URN by scanning the recent conversations list."""
    raw = fetch_conversations(api, mailbox_urn)
    elements = raw.get("data", {}).get("messengerConversationsBySyncToken", {}).get("elements", [])
    for conv in elements:
        for p in conv.get("conversationParticipants", []):
            if p.get("hostIdentityUrn") == target_urn:
                return conv.get("entityUrn")
    return None


def find_conversation_urn_via_navigation(session, target_urn: str) -> str | None:
    """Navigate to the messaging thread page and capture the conversation URN from the API response."""
    page = session.page
    captured_urn = [None]

    def on_response(response):
        if "messengerMessages" not in response.url:
            return
        try:
            data = response.json()
            elements = data.get("data", {}).get("messengerMessagesBySyncToken", {}).get("elements", [])
            if elements:
                captured_urn[0] = elements[0].get("conversation", {}).get("entityUrn")
        except Exception:
            pass

    session.context.on("response", on_response)
    try:
        url = f"https://www.linkedin.com/messaging/thread/new/?recipient={encode_urn(target_urn)}"
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        page.wait_for_timeout(8_000)
    except Exception as e:
        logger.warning("Navigation to messaging thread failed: %s", e)
    finally:
        session.context.remove_listener("response", on_response)

    return captured_urn[0]


def parse_message_element(msg: dict) -> dict | None:
    body = msg.get("body", {})
    text = body.get("text", "") if isinstance(body, dict) else str(body)
    if not text:
        return None

    sender = msg.get("sender", {})
    participant = sender.get("participantType", {}).get("member", {})
    first = (participant.get("firstName") or {}).get("text", "")
    last = (participant.get("lastName") or {}).get("text", "")
    sender_name = f"{first} {last}".strip() or "unknown"

    delivered_at = msg.get("deliveredAt")
    ts = datetime.fromtimestamp(delivered_at / 1000, tz=timezone.utc) if delivered_at else None

    return {
        "entityUrn": msg.get("entityUrn"),
        "text": text,
        "sender_name": sender_name,
        "sender_host_urn": sender.get("hostIdentityUrn", ""),
        "delivered_at": ts,
    }


def parse_messages(raw: dict, self_urn: str | None = None) -> list[dict]:
    """Parse raw Voyager messages response.

    Returns list of {sender, text, timestamp, is_outgoing} dicts sorted chronologically.
    """
    elements = raw.get("data", {}).get("messengerMessagesBySyncToken", {}).get("elements", [])
    messages = []
    for msg in elements:
        parsed = parse_message_element(msg)
        if not parsed:
            continue
        ts = parsed["delivered_at"]
        is_outgoing = bool(self_urn and parsed["sender_host_urn"] == self_urn)
        messages.append({
            "sender": parsed["sender_name"],
            "text": parsed["text"],
            "timestamp": ts.strftime("%Y-%m-%d %H:%M") if ts else "",
            "is_outgoing": is_outgoing,
        })
    messages.sort(key=lambda m: m["timestamp"])
    return messages


def get_conversation(session, public_id: str) -> list[dict] | None:
    """Get messages with a profile identified by public_id.

    Returns list of {sender, text, timestamp, is_outgoing} or None if no conversation.
    """
    from linkedin_skill.api.client import PlaywrightLinkedinAPI

    session.ensure_browser()
    api = PlaywrightLinkedinAPI(session)

    # Resolve target URN
    profile, _ = api.get_profile(public_identifier=public_id)
    if not profile:
        logger.warning("Could not fetch profile for %s", public_id)
        return None
    target_urn = profile.get("urn")
    if not target_urn:
        logger.warning("No URN in profile for %s", public_id)
        return None

    mailbox_urn = session.self_profile["urn"]

    conversation_urn = find_conversation_urn(api, target_urn, mailbox_urn)
    if not conversation_urn:
        logger.debug("Not in recent conversations, trying navigation fallback")
        conversation_urn = find_conversation_urn_via_navigation(session, target_urn)
    if not conversation_urn:
        logger.info("No conversation found for %s", public_id)
        return None

    raw = fetch_messages(api, conversation_urn)
    return parse_messages(raw, self_urn=mailbox_urn)


def get_all_conversations(session) -> list[dict]:
    """Return a summary of all recent conversations.

    Each entry: {public_id, name, conversation_urn, participants}.
    """
    from linkedin_skill.api.client import PlaywrightLinkedinAPI

    session.ensure_browser()
    api = PlaywrightLinkedinAPI(session)
    mailbox_urn = session.self_profile["urn"]

    raw = fetch_conversations(api, mailbox_urn)
    elements = raw.get("data", {}).get("messengerConversationsBySyncToken", {}).get("elements", [])

    conversations = []
    for conv in elements:
        participants = []
        for p in conv.get("conversationParticipants", []):
            member = p.get("participantType", {}).get("member", {})
            first = (member.get("firstName") or {}).get("text", "")
            last = (member.get("lastName") or {}).get("text", "")
            host_urn = p.get("hostIdentityUrn", "")
            name = f"{first} {last}".strip()
            if name and host_urn != mailbox_urn:
                participants.append({"name": name, "urn": host_urn})

        conversations.append({
            "conversation_urn": conv.get("entityUrn"),
            "participants": participants,
        })
    return conversations
