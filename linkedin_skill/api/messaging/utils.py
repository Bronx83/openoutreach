# linkedin_skill/api/messaging/utils.py
import logging
from urllib.parse import quote

from linkedin_skill.exceptions import AuthenticationError

logger = logging.getLogger(__name__)


def encode_urn(urn: str) -> str:
    return quote(urn, safe="")


def check_response(res, context: str) -> None:
    if res.status == 401:
        raise AuthenticationError(f"Messaging API 401 ({context})")
    if res.status in (403, 404):
        raise IOError(f"Messaging API {res.status} ({context})")
    if not res.ok:
        raise IOError(f"Messaging API {res.status} ({context}): {res.text()[:500]}")
