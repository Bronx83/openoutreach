# linkedin_skill/actions/search.py
import logging
from urllib.parse import urlencode, urlparse, parse_qs

from linkedin_skill.actions.nav import goto_page, extract_in_urls
from linkedin_skill.url_utils import url_to_public_id

logger = logging.getLogger(__name__)


def _initiate_search(session, keyword: str):
    params = urlencode({"keywords": keyword, "origin": "GLOBAL_SEARCH_HEADER"})
    url = f"https://www.linkedin.com/search/results/people/?{params}"
    goto_page(session, action=lambda: session.page.goto(url), expected_url_pattern="/search/results/people/", error_message="Failed to reach People search results")


def _paginate(session, page_num: int):
    page = session.page
    current = urlparse(page.url)
    params = parse_qs(current.query)
    params["page"] = [str(page_num)]
    from urllib.parse import urlencode as _enc
    new_url = current._replace(query=_enc(params, doseq=True)).geturl()
    goto_page(session, action=lambda: page.goto(new_url), expected_url_pattern="/search/results/", error_message="Pagination failed")


def search_people(session, keyword: str, pages: int = 1) -> list[str]:
    """Search LinkedIn People by keyword. Returns a list of public_ids."""
    session.ensure_browser()
    public_ids = []

    for page_num in range(1, pages + 1):
        if page_num == 1:
            _initiate_search(session, keyword)
        else:
            _paginate(session, page_num)

        urls = extract_in_urls(session.page)
        for url in urls:
            pid = url_to_public_id(url)
            if pid:
                public_ids.append(pid)
        logger.info("Page %d: found %d profiles", page_num, len(urls))

    # Deduplicate preserving order
    seen = set()
    result = []
    for pid in public_ids:
        if pid not in seen:
            seen.add(pid)
            result.append(pid)
    return result


def fetch_profile(session, public_id: str) -> dict | None:
    """Fetch full Voyager profile data for a public_id. Returns profile dict or None."""
    from linkedin_skill.api.client import PlaywrightLinkedinAPI
    session.ensure_browser()
    api = PlaywrightLinkedinAPI(session)
    profile, _ = api.get_profile(public_identifier=public_id)
    return profile
