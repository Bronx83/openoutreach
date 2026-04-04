# linkedin_skill/api/client.py
import json
import logging
from typing import Optional, Any
from urllib.parse import urlencode

from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from linkedin_skill.api.voyager import parse_linkedin_voyager_response, parse_connection_degree
from linkedin_skill.url_utils import url_to_public_id
from linkedin_skill.exceptions import AuthenticationError

logger = logging.getLogger(__name__)


class _FetchResponse:
    __slots__ = ("status", "ok", "_text")

    def __init__(self, raw: dict):
        self.status: int = raw["status"]
        self.ok: bool = raw["ok"]
        self._text: str = raw["body"]

    def json(self) -> Any:
        return json.loads(self._text)

    def text(self) -> str:
        return self._text


class PlaywrightLinkedinAPI:

    def __init__(self, session: "BrowserSession", timeout_ms: int = 30_000):
        self.session = session
        self.page = session.page
        self.context = session.context
        self.timeout_ms = timeout_ms

        cookies = self.context.cookies()
        cookies_dict = {c["name"]: c["value"] for c in cookies}
        jsessionid = cookies_dict.get("JSESSIONID", "").strip('"')

        self.headers = {
            "accept": "application/vnd.linkedin.normalized+json+2.1",
            "csrf-token": jsessionid,
            "x-li-lang": "en_US",
            "x-restli-protocol-version": "2.0.0",
        }

    def _fetch(self, method: str, url: str, headers: dict, body: str | None = None) -> _FetchResponse:
        raw = self.page.evaluate(
            """([method, url, headers, body, timeoutMs]) => {
                const controller = new AbortController();
                const timer = setTimeout(() => controller.abort(), timeoutMs);
                const init = {method, headers, credentials: "include",
                              signal: controller.signal};
                if (body !== null) init.body = body;
                return fetch(url, init).then(async r => {
                    clearTimeout(timer);
                    return {status: r.status, ok: r.ok, body: await r.text()};
                });
            }""",
            [method, url, headers, body, self.timeout_ms],
        )
        return _FetchResponse(raw)

    def get(self, url: str, *, headers: dict | None = None, params: dict | None = None) -> _FetchResponse:
        h = {**self.headers, **(headers or {})}
        if params:
            url = f"{url}?{urlencode(params)}"
        return self._fetch("GET", url, h)

    def post(self, url: str, *, headers: dict | None = None, data: str | None = None) -> _FetchResponse:
        h = {**self.headers, **(headers or {})}
        return self._fetch("POST", url, h, body=data)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        retry=retry_if_exception_type(IOError),
        reraise=True,
    )
    def get_profile(
        self, public_identifier: Optional[str] = None, profile_url: Optional[str] = None
    ) -> tuple[None, None] | tuple[dict, Any]:
        if not public_identifier and profile_url:
            public_identifier = url_to_public_id(profile_url)
        if not public_identifier:
            raise ValueError("Need public_identifier or profile_url")

        params = {
            "decorationId": "com.linkedin.voyager.dash.deco.identity.profile.FullProfileWithEntities-91",
            "memberIdentity": public_identifier,
            "q": "memberIdentity",
        }
        res = self.get("https://www.linkedin.com/voyager/api/identity/dash/profiles", params=params)

        if res.status == 401:
            raise AuthenticationError("LinkedIn API returned 401 Unauthorized.")
        if res.status in (403, 404):
            logger.info("Profile inaccessible → %s (HTTP %d)", public_identifier, res.status)
            return None, None
        if not res.ok:
            raise IOError(f"LinkedIn API error {res.status}: {res.text()[:500]}")

        data = res.json()
        extracted = parse_linkedin_voyager_response(data, public_identifier=public_identifier)
        return extracted, data

    TOPCARD_DECORATION = (
        "com.linkedin.voyager.dash.deco.identity.profile.TopCardSupplementary-120"
    )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        retry=retry_if_exception_type(IOError),
        reraise=True,
    )
    def get_connection_degree(self, public_identifier: str) -> int | None:
        res = self.get(
            "https://www.linkedin.com/voyager/api/identity/dash/profiles",
            params={
                "decorationId": self.TOPCARD_DECORATION,
                "memberIdentity": public_identifier,
                "q": "memberIdentity",
            },
        )
        if res.status == 401:
            raise AuthenticationError("LinkedIn API returned 401 Unauthorized.")
        if not res.ok:
            raise IOError(f"LinkedIn API error {res.status}")
        return parse_connection_degree(res.json())
