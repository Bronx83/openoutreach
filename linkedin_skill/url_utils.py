# linkedin_skill/url_utils.py
from typing import Optional
from urllib.parse import quote, urlparse, unquote


def url_to_public_id(url: str) -> Optional[str]:
    if not url:
        return None
    path = urlparse(url.strip()).path
    parts = path.strip("/").split("/")
    if len(parts) < 2 or parts[0] != "in":
        return None
    return unquote(parts[1])


def public_id_to_url(public_id: str) -> str:
    if not public_id:
        return ""
    return f"https://www.linkedin.com/in/{quote(public_id.strip('/'), safe='')}/"
