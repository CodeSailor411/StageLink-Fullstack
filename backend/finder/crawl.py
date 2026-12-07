"""Walk a source's listing pages and yield parsed postings from the detail pages they link to.

Link detection, in order of reliability (set per source in sources.yaml):
  link_pattern   regex on the URL path, e.g. "/job/\\d+/"   <- best: works on any board with predictable URLs
  selectors.link CSS selector for the links
  (neither)      guess: the link text/URL must mention an internship or biomedical keyword
"""
import logging
import re
from collections import Counter
from urllib.parse import urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup

from .extract import parse_posting
from .source_rules import INTERNSHIP_LABEL, canonical_url, deadline_from_text, readable_date
from .taxonomy import BIOMED_CORE, INTERNSHIP_KEYWORDS
from .textutil import find_matches, normalize

log = logging.getLogger("finder.crawl")

_SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "#")
_SKIP_EXT = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|zip|png|jpe?g|gif|svg)(\?|$)", re.I)
_NEXT_TEXT = re.compile(r"^(suivant|next|page suivante|›|»|>)$", re.I)


def candidate_links(soup, base_url: str, src: dict):
    """Links on a listing page that probably lead to one internship posting."""
    css = (src.get("selectors") or {}).get("link")
    pattern = re.compile(src["link_pattern"]) if src.get("link_pattern") else None
    anchors = soup.select(css) if css else soup.select("a[href]")
    base_host = urlparse(base_url).hostname
    seen, out = set(), []
    for a in anchors:
        href = (a.get("href") or "").strip()
        if not href or href.lower().startswith(_SKIP_SCHEMES) or _SKIP_EXT.search(href):
            continue
        url = urldefrag(urljoin(base_url, href))[0]
        if pattern:
            parts = urlparse(url)
            if not pattern.search(parts.path):
                continue
            url = canonical_url(url)
        if url == base_url or url in seen:
            continue
        if not src.get("follow_external") and urlparse(url).hostname != base_host:
            continue
        if src.get("require_internship_label"):
            row = a.find_parent("tr") if src.get("listing_table") else a.find_parent("article")
            label = row.get_text(" ", strip=True) if row else a.get_text(" ", strip=True)
            if not INTERNSHIP_LABEL.search(label):
                continue
        if not css and not pattern:  # generic mode: guess from anchor text / URL
            if a.find_parent(["nav", "header", "footer"]):
                continue
            text = a.get_text(" ", strip=True)
            if len(text) < 10:
                continue
            probe = normalize(f"{text} {urlparse(url).path}")
            if not (find_matches(probe, INTERNSHIP_KEYWORDS) or find_matches(probe, BIOMED_CORE)):
                continue
        seen.add(url)
        out.append(url)
    return out


def next_page(soup, base_url: str, src: dict):
    css = (src.get("selectors") or {}).get("next")
    a = soup.select_one(css) if css else (soup.select_one("a[rel~=next]") or
                                          next((x for x in soup.select("a[href]")
                                                if _NEXT_TEXT.match(x.get_text(strip=True))), None))
    href = a.get("href") if a else None
    if not href:
        return None
    target = urldefrag(urljoin(base_url, href))[0]
    return target if urlparse(target).hostname == urlparse(base_url).hostname else None


def listing_context(soup, base_url, src):
    hints = {}
    if src.get("listing_table"):
        for row in soup.select("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td", recursive=False)]
            anchor = row.select_one("td a[href]")
            if len(cells) < 10 or not anchor or not INTERNSHIP_LABEL.search(" ".join(cells[2:4])):
                continue
            url = canonical_url(urljoin(base_url, anchor["href"]))
            hints[url] = {"organization": cells[5], "location": cells[6], "deadline": readable_date(cells[8]),
                          "posted_at": readable_date(cells[9])}
    elif src.get("listing_deadlines"):
        for heading in soup.select("h2 a[href], h3 a[href]"):
            block = heading.find_parent("li")
            if block:
                text = block.get_text("\n", strip=True).replace(" :\n", " : ")
                url = canonical_url(urljoin(base_url, heading["href"]))
                hints[url] = {"deadline": deadline_from_text(text)}
    return hints


def _dig(obj, path):
    for part in str(path).split("."):
        obj = obj.get(part) if isinstance(obj, dict) else None
    return obj


def crawl_json_source(src: dict, fetcher, max_pages=2, max_links=30, counters=None):
    """A public JSON job API. src: type json_api, urls (page=1 URL; "{page}" is replaced), items (path to the list,
    default "data"), fields: {title, organization, location, description, url, posted_at} -> key paths."""
    import json
    from .extract import _html_to_text, extract_emails, extract_phones
    counters = counters if counters is not None else Counter()
    f = {"title": "title", "organization": "company_name", "location": "location", "description": "description",
         "url": "url", "posted_at": "created_at", **(src.get("fields") or {})}
    for start in src.get("urls", []):
        for page in range(1, src.get("max_pages", max_pages) + 1):
            raw = fetcher.get(start.replace("{page}", str(page)), accept_json=True)
            if not raw:
                break
            try:
                items = _dig(json.loads(raw), src.get("items", "data")) or []
            except ValueError:
                fetcher._err(f"{start} -> the answer was not JSON")
                break
            counters["listing_pages"] += 1
            counters["links"] += len(items)
            if not items:
                break
            for it in items:
                try:
                    text = _html_to_text(str(_dig(it, f["description"]) or ""))
                    tags = " ".join(map(str, _dig(it, src.get("tags", "tags")) or []))
                    posted = _dig(it, f["posted_at"])
                    if not _dig(it, f["url"]):
                        continue
                    yield {"url": str(_dig(it, f["url"]) or ""), "title": str(_dig(it, f["title"]) or "")[:200],
                           "organization": str(_dig(it, f["organization"]) or "")[:200],
                           "location": str(_dig(it, f["location"]) or "")[:100],
                           "description": (tags + " " + text)[:6000], "emails": extract_emails(text),
                           "phones": extract_phones(text), "source": src.get("name", ""),
                           "posted_at": str(posted or "")[:10], "deadline": ""}
                except Exception as e:
                    counters["detail_failed"] += 1
                    log.warning("json item skipped: %s", e)
            if "{page}" not in start:
                break


def crawl_source(src: dict, fetcher, max_pages=2, max_links=30, counters=None):
    if src.get("type") == "json_api":
        yield from crawl_json_source(src, fetcher, max_pages, max_links, counters)
        return
    yield from _crawl_html(src, fetcher, max_pages, max_links, counters)


def _crawl_html(src: dict, fetcher, max_pages=2, max_links=30, counters=None):
    """Yield postings. `counters` (a Counter) receives listing_pages, links and detail_failed for diagnostics."""
    counters = counters if counters is not None else Counter()
    max_pages = src.get("max_pages", max_pages)
    max_links = src.get("max_links", max_links)
    render = bool(src.get("render"))
    seen_details = set()
    for start in src.get("urls", []):
        url, seen_pages = start, set()
        for _ in range(max_pages):
            if not url or url in seen_pages or len(seen_details) >= max_links:
                break
            seen_pages.add(url)
            html = fetcher.get(url, render=render)
            if not html:
                break
            counters["listing_pages"] += 1
            soup = BeautifulSoup(html, "lxml")
            links = [link for link in candidate_links(soup, url, src) if link not in seen_details]
            links = links[:max_links - len(seen_details)]
            hints = listing_context(soup, url, src)
            counters["links"] += len(links)
            for link in links:
                if link in seen_details:
                    continue
                seen_details.add(link)
                page = fetcher.get(link, render=render)
                if not page:
                    counters["detail_failed"] += 1
                    continue
                try:
                    post = parse_posting(page, link, src)
                    for name, value in hints.get(link, {}).items():
                        if value:
                            post[name] = value
                    yield post
                except Exception as e:
                    counters["detail_failed"] += 1
                    log.warning("parse failed %s: %s", link, e)
            url = next_page(soup, url, src)
