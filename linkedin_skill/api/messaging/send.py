# linkedin_skill/api/messaging/send.py
import json
import logging
import os
import uuid

from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from linkedin_skill.api.messaging.utils import check_response

logger = logging.getLogger(__name__)


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=2, min=2, max=30),
    retry=retry_if_exception_type(IOError),
    reraise=True,
)
def send_message(api, conversation_urn: str, message_text: str, mailbox_urn: str) -> dict:
    payload = {
        "message": {
            "body": {"attributes": [], "text": message_text},
            "renderContentUnions": [],
            "conversationUrn": conversation_urn,
            "originToken": str(uuid.uuid4()),
        },
        "mailboxUrn": mailbox_urn,
        "trackingId": os.urandom(16).hex(),
        "dedupeByClientGeneratedToken": False,
    }

    url = (
        "https://www.linkedin.com/voyager/api"
        "/voyagerMessagingDashMessengerMessages?action=createMessage"
    )

    headers = {**api.headers, "accept": "application/json", "content-type": "text/plain;charset=UTF-8"}
    res = api.post(url, headers=headers, data=json.dumps(payload))
    check_response(res, "send_message")

    data = res.json()
    logger.info("Message delivered → %s", conversation_urn)
    return data
