"""crawl -> extract -> classify -> store, with per-source diagnostics."""
import logging
from collections import Counter
from datetime import date, datetime, timezone
from urllib.parse import urlparse

from . import db
from .classifier import classify
from .crawl import crawl_source
from .extract import parse_posting
from .fetch import Fetcher, check_public_url
from .source_rules import canonical_url, deadline_from_text, location_country, readable_date

log = logging.getLogger("finder.pipeline")


def make_fetcher(settings: dict) -> Fetcher:
    return Fetcher(user_agent=settings.get("user_agent", "InternshipFinderBot/1.0"),
                   delay=settings.get("delay_seconds", 3), timeout=settings.get("timeout_seconds", 20),
                   respect_robots=settings.get("respect_robots_txt", True))


def run(cfg: dict, db_path: str, progress=None, fetcher=None) -> dict:
    """Run every source in cfg ({'settings': {...}, 'sources': [...]}). Returns per-source counters.

    A posting is kept when it is an internship AND (it contains a biomedical keyword OR it matches one of the
    study programmes/tracks in taxonomy.py). Postings without a biomedical keyword are stored as "related".
    """
    st = cfg.get("settings") or {}
    say = progress or (lambda msg: None)
    db.init(db_path)
    own_fetcher = fetcher is None
    fetcher = fetcher or make_fetcher(st)
    min_score = st.get("min_biomedical_score", 1)
    stats, total_kept = {}, 0
    seen_urls = set()
    try:
        for src in cfg.get("sources") or []:
            if src.get("enabled", True) is False:
                continue
            name = src.get("name", "?")
            before = Counter(getattr(fetcher, "stats", {}))
            err_before = len(getattr(fetcher, "errors", []))
            counters = Counter()
            seen = kept = 0
            say(f"Crawling {name} ...")
            try:
                for posting in crawl_source(src, fetcher, st.get("max_pages", 2), st.get("max_links", 30), counters):
                    seen += 1
                    posting["url"] = canonical_url(posting["url"])
                    if urlparse(posting["url"]).scheme not in ("http", "https"):
                        counters["skipped_invalid_url"] += 1
                        continue
                    if posting["url"] in seen_urls:
                        counters["skipped_duplicate"] += 1
                        continue
                    posting["deadline"] = readable_date(posting.get("deadline")) or deadline_from_text(posting["description"])
                    posting["posted_at"] = readable_date(posting.get("posted_at"))
                    if posting["deadline"] and posting["deadline"] < date.today().isoformat():
                        counters["skipped_expired"] += 1
                        continue
                    country = location_country(posting["location"]) or src.get("country", "")
                    region = ("tunisia" if country == "TN" else "international") if country else src.get("region", "auto")
                    c = classify(posting["title"], posting["description"], posting["url"],
                                 posting["emails"], region)
                    if not c.is_internship and not src.get("internships_only"):
                        counters["skipped_not_internship"] += 1
                    elif c.biomedical_score < min_score and (src.get("core_only") or not c.programs):
                        counters["skipped_not_relevant"] += 1
                    else:
                        posting["country"] = country or ("TN" if c.region == "tunisia" else "")
                        db.upsert(db_path, posting, c)
                        seen_urls.add(posting["url"])
                        kept += 1
                    say(f"{name}: {kept} kept / {seen} pages")
            except Exception as e:  # one broken source must not stop the others
                log.exception("source %s failed", name)
                counters["source_error"] += 1
                say(f"{name}: failed ({e})")
            delta = Counter(getattr(fetcher, "stats", {}))
            delta.subtract(before)
            stats[name] = {"pages": seen, "kept": kept, **counters,
                           **{f"fetch_{k}": v for k, v in delta.items() if v > 0},
                           "sample_errors": list(getattr(fetcher, "errors", []))[err_before:][:3]}
            total_kept += kept
    finally:
        if own_fetcher:
            fetcher.close()
    db.set_meta(db_path, "last_crawl_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    db.set_meta(db_path, "last_crawl_kept", total_kept)
    if total_kept:
        db.set_meta(db_path, "last_successful_crawl_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return stats


def explain(s: dict) -> list:
    """Plain-language reasons why a source produced little or nothing."""
    out = []
    if s.get("fetch_robots_unreachable"):
        out.append("robots.txt could not be downloaded, so the site was skipped "
                   "(no internet access from this machine/server, or the site refuses it).")
    elif s.get("fetch_robots_blocked"):
        out.append(f"{s['fetch_robots_blocked']} page(s) are disallowed by the site's robots.txt and were not fetched. "
                   "Use another listing URL (a category page without a search query often works).")
    if s.get("source_error"):
        out.append("The source crashed while crawling; see the server log.")
    elif not out and not s.get("listing_pages"):
        out.append("The listing page could not be loaded (network or HTTP error). "
                   "Check the URL in sources.yaml and the server's internet access.")
    elif not out and not s.get("links"):
        out.append("The listing page loaded but no posting links were recognised. "
                   "Set link_pattern (or selectors.link) for this source in sources.yaml.")
    elif not out and not s.get("pages"):
        out.append("Posting pages could not be downloaded.")
    elif not out and not s.get("kept"):
        out.append(f"{s['pages']} posting page(s) were read but none was kept: "
                   f"{s.get('skipped_not_internship', 0)} were not internships and "
                   f"{s.get('skipped_not_relevant', 0)} were internships unrelated to your programmes. "
                   "The source may simply have no biomedical internships right now.")
    if not s.get("kept") and s.get("sample_errors"):
        out.append("First problem seen: " + s["sample_errors"][0])
    return out


def ingest_url(url: str, db_path: str, settings=None, region="auto", fetcher=None, check_public=True) -> dict:
    """Fetch ONE posting page and store it, bypassing the relevance filters (manual curation).

    Raises ValueError with a readable reason when the page cannot be added.
    """
    if check_public:
        check_public_url(url)
    db.init(db_path)
    own = fetcher is None
    fetcher = fetcher or make_fetcher(settings or {})
    try:
        html = fetcher.get(url, public_only=True)
        if not html:
            raise ValueError("page could not be fetched (blocked by the site's robots.txt, network error, "
                             "or not an HTML page)")
        posting = parse_posting(html, url, {"name": urlparse(url).hostname or "manual"})
        c = classify(posting["title"], posting["description"], url, posting["emails"], region)
        db.upsert(db_path, posting, c)
        return {"url": url, "title": posting["title"], "organization": posting["organization"],
                "emails": posting["emails"], "phones": posting["phones"], "region": c.region,
                "programs": c.programs, "is_internship": c.is_internship, "biomedical_score": c.biomedical_score}
    finally:
        if own:
            fetcher.close()
