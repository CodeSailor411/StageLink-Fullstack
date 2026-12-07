"""Bounded live collection from public, configured internship sources."""
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from finder import db
from finder.catalog import COUNTRIES, normalized, query_terms
from finder.classifier import classify
from finder.source_rules import canonical_url, deadline_from_text, location_country, readable_date


@dataclass(frozen=True)
class Source:
    name: str
    country: str
    index: str
    pattern: str
    organization: str = ""
    internships: bool = False


SOURCES = (
    Source("SFBI", "FR", "https://www.sfbi.fr/emplois/offres-en-cours",
           r"/(?:en/)?emplois/offre/[^/]+/?$", internships=True),
    Source("Inria", "FR", "https://jobs.inria.fr/public/classic/fr/offres?filtre=stage-recherche",
           r"/public/classic/fr/offres/\d{4}-\d+/?$", "Inria", internships=True),
    Source("Worko Santé", "TN", "https://worko.tn/emploi/secteur-sante", r"/offres/[^/]+/?$"),
    Source("Tanitjobs Stages", "TN", "https://www.tanitjobs.com/categories/977/stage-jobs/",
           r"/job/\d+/[^/?]+/?$", internships=True),
    Source("Axia Solutions", "TN", "https://axiasolution.com/pfe", r"/pfe/[^/]+/?$",
           "Axia Solutions", internships=True),
)
AGENT = "StageLink/2.0 (public internship index)"
BODY_LIMIT = 1_600_000
PERIOD_SECONDS = 300
TERMS = re.compile(r"\b(stage|stages|stagiaire|internship|intern|pfe|trainee)\b", re.I)
BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "li", "br", "section", "article", "tr", "main", "dd", "dt"}
IGNORED = {"script", "style", "noscript", "footer", "nav", "svg"}


class Document(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.rows, self.jsonld, self.chunks, self.titles = [], [], [], [], []
        self._hidden = self._script = self._anchor = self._row = self._cell = self._heading = None
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self._hidden:
            if tag == self._hidden:
                self._skip_depth += 1
            return
        if tag in IGNORED:
            self._hidden = tag
            self._skip_depth = 1
            if tag == "script" and attrs.get("type", "").lower() == "application/ld+json":
                self._script = []
            return
        if tag in BLOCKS:
            self.chunks.append("\n")
        if tag == "a" and attrs.get("href"):
            self._anchor = (attrs["href"], [])
        if tag == "tr":
            self._row = ([], [])
        if tag == "td" and self._row is not None:
            self._cell = []
        if tag in ("h1", "title"):
            self._heading = (tag, [])

    def handle_endtag(self, tag):
        if self._hidden:
            if tag == self._hidden:
                self._skip_depth -= 1
                if not self._skip_depth:
                    if self._script:
                        self.jsonld.append("".join(self._script))
                    self._hidden = self._script = None
            return
        if tag in BLOCKS:
            self.chunks.append("\n")
        if tag == "a" and self._anchor:
            link = (self._anchor[0], clean(" ".join(self._anchor[1])))
            self.links.append(link)
            if self._row is not None:
                self._row[1].append(link)
            self._anchor = None
        if tag == "td" and self._cell is not None:
            self._row[0].append(clean(" ".join(self._cell)))
            self._cell = None
        if tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = self._cell = None
        if self._heading and tag == self._heading[0]:
            self.titles.append((tag, clean(" ".join(self._heading[1]))))
            self._heading = None

    def handle_data(self, data):
        if self._script is not None:
            self._script.append(data)
        if self._hidden:
            return
        if self._anchor:
            self._anchor[1].append(data)
        if self._cell is not None:
            self._cell.append(data)
        if self._heading:
            self._heading[1].append(data)
        self.chunks.append(data)

    @property
    def text(self):
        return "\n".join(filter(None, (clean(value) for value in " ".join(self.chunks).splitlines())))


def clean(value):
    return " ".join(str(value or "").split())


def parse(html):
    doc = Document()
    doc.feed(html)
    doc.close()
    return doc


def structured_post(doc):
    for text in doc.jsonld:
        try:
            stack = [json.loads(text)]
        except (ValueError, RecursionError):
            continue
        while stack:
            value = stack.pop()
            if isinstance(value, list):
                stack.extend(value)
            elif isinstance(value, dict):
                kind = value.get("@type")
                if kind == "JobPosting" or isinstance(kind, list) and "JobPosting" in kind:
                    return value
                if "@graph" in value:
                    stack.append(value["@graph"])
    return {}


def candidates(source, doc, query):
    base = urlsplit(source.index)
    listing_meta = {}
    for cells, links in doc.rows:
        if source.name == "SFBI" and len(cells) >= 10:
            for link, _ in links[:1]:
                listing_meta[canonical_url(urljoin(source.index, link))] = {
                    "stage": bool(TERMS.search(" ".join(cells[2:4]))),
                    "organization": cells[5], "location": cells[6],
                    "deadline": readable_date(cells[8]), "posted_at": readable_date(cells[9]),
                }
    found = {}
    tokens = set(query_terms(query))
    for href, label in doc.links:
        try:
            target = canonical_url(urljoin(source.index, href))
        except ValueError:
            continue
        url = urlsplit(target)
        if url.scheme != "https" or url.netloc != base.netloc or not re.search(source.pattern, url.path):
            continue
        if not label or label in ("Voir", "Postuler"):
            continue
        meta = listing_meta.get(target, {})
        if source.name == "SFBI" and not meta.get("stage"):
            continue
        priority = 4 * len(tokens.intersection(query_terms(label)))
        if TERMS.search(label):
            priority += 2
        if re.search(r"biomed|imagerie|medical|biostat|bioinformat|mri|sante|health|clinical",
                     normalized(label)):
            priority += 3
        previous = found.get(target)
        if not previous or priority > previous[0]:
            found[target] = (priority, label, meta)
    return [(url, title, meta) for url, (_, title, meta) in sorted(
        found.items(), key=lambda item: item[1][0], reverse=True)]


def source_post(source, url, label, metadata, doc):
    js = structured_post(doc)
    title = clean(js.get("title")) or (
        label if source.name == "SFBI" else next((content for tag, content in doc.titles if tag == "h1"), "")
    ) or label
    title = label if not title or len(title) > 210 else title
    if len(title) < 8:
        return None
    published_text = js.get("description")
    text = parse(published_text).text if isinstance(published_text, str) else doc.text
    if len(text) < 70:
        return None
    org = js.get("hiringOrganization")
    organization = clean(org.get("name")) if isinstance(org, dict) else ""
    if not organization and source.name == "Worko Santé":
        lines = text.splitlines()
        office = next((i + 1 for i, line in enumerate(lines) if line == title), -1)
        if 0 <= office < len(lines) and len(lines[office]) <= 80 and not TERMS.search(lines[office]):
            organization = lines[office]
    place = js.get("jobLocation")
    if isinstance(place, list):
        place = next(iter(place), {})
    address = place.get("address", {}) if isinstance(place, dict) else {}
    city = clean(address.get("addressLocality")) if isinstance(address, dict) else ""
    if not city:
        named = re.search(r"(?im)^[ \t]*(?:ville|location|lieu)[ \t]*(?::[ \t]*|\n)[ \t]*([^\n]{2,75})", text)
        city = clean(named[1]) if named else ""
    location = metadata.get("location") or city
    country_code = address.get("addressCountry") if isinstance(address, dict) else None
    country = (country_code if isinstance(country_code, str) and country_code in COUNTRIES else
               location_country(location) or location_country(country_code) or source.country)
    location = re.split(r",|\s+\(", location, maxsplit=1)[0].strip()
    if normalized(location) in {normalized(COUNTRIES.get(country, "")), "tunisia"}:
        location = ""
    classified = classify(title, text[:3500], url, [], "tunisia" if country == "TN" else "international")
    if not (classified.is_internship or source.internships
            or TERMS.search(f"{label} {js.get('employmentType', '')}")):
        return None
    if not classified.biomedical_score and not classified.programs:
        return None
    deadline = (metadata.get("deadline") or readable_date(js.get("validThrough"))
                or deadline_from_text(doc.text))
    if deadline and deadline < date.today().isoformat():
        return None
    return {
        "url": url, "title": title, "organization": metadata.get("organization") or organization or source.organization,
        "location": location, "country": country, "source": source.name, "emails": [], "phones": [],
        "description": text[:6000], "posted_at": metadata.get("posted_at") or readable_date(js.get("datePosted")),
        "deadline": deadline,
    }, classified


class SameOriginRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        if new.scheme != "https" or new.netloc != old.netloc:
            raise URLError("Redirection hors source.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class PublicFetcher:
    def __init__(self, source):
        parts = urlsplit(source.index)
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.opener = build_opener(SameOriginRedirect())
        self.robots = RobotFileParser()
        self.last = 0.0
        self.gap = 0.8
        try:
            policy = self._read(self.origin + "/robots.txt")
            self.robots.parse(policy.splitlines())
        except HTTPError as error:
            if error.code not in (404, 410):
                raise
            self.robots.parse([])
        rate = self.robots.request_rate(AGENT)
        requested = rate.seconds / rate.requests if rate and rate.requests else 0
        self.gap = max(self.gap, self.robots.crawl_delay(AGENT) or 0, requested)
        if self.gap > 10:
            raise PermissionError("Cadence imposée par robots.txt hors budget.")

    def _read(self, url):
        parts = urlsplit(url)
        if f"{parts.scheme}://{parts.netloc}" != self.origin:
            raise ValueError("Adresse hors source.")
        pause = self.gap - (time.monotonic() - self.last)
        if pause > 0:
            time.sleep(pause)
        self.last = time.monotonic()
        req = Request(url, headers={"User-Agent": AGENT, "Accept-Language": "fr,en;q=0.7"})
        with self.opener.open(req, timeout=7) as response:
            body = response.read(BODY_LIMIT + 1)
            if len(body) > BODY_LIMIT:
                raise ValueError("Page trop volumineuse.")
            encoding = response.headers.get_content_charset() or "utf-8"
        try:
            return body.decode(encoding, errors="replace")
        except LookupError:
            return body.decode("utf-8", errors="replace")

    def get(self, url):
        if not self.robots.can_fetch(AGENT, url):
            raise PermissionError("robots.txt refuse cette page.")
        return self._read(url)


def error_label(error):
    if isinstance(error, PermissionError):
        return "robots.txt"
    if isinstance(error, HTTPError):
        return f"HTTP {error.code}"
    if isinstance(error, (URLError, OSError)):
        return "Réseau indisponible"
    return "Page non exploitable"


class LiveCatalog:
    """Queue refreshes by source. All searches share the same rolling cooldown."""

    def __init__(self, path, *, sources=SOURCES, factory=PublicFetcher, cooldown=120):
        self.path, self.sources, self.factory, self.cooldown = path, sources, factory, cooldown
        self.lock = threading.Condition()
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="stagelink-source")
        self.state = {source.name: self._initial() for source in sources}
        self.source_locks = {source.name: threading.Lock() for source in sources}
        self.stop_periodic = threading.Event()
        self.periodic = None
        self.next_run = ""
        self.revision = 0
        self.manual = {"phase": "idle", "offerId": "", "country": ""}

    def start_periodic(self, interval=PERIOD_SECONDS):
        def loop():
            while not self.stop_periodic.is_set():
                with self.lock:
                    if self.stop_periodic.is_set():
                        break
                    self.next_run = (datetime.now(timezone.utc) + timedelta(seconds=interval)).isoformat()
                    self.start(force=True)
                self.stop_periodic.wait(interval)

        with self.lock:
            if self.periodic is None:
                self.periodic = threading.Thread(target=loop, name="stagelink-periodic", daemon=True)
                self.periodic.start()

    def close(self):
        with self.lock:
            self.stop_periodic.set()
        self.pool.shutdown(wait=False, cancel_futures=True)

    @staticmethod
    def _initial():
        return {"phase": "idle", "indexed": 0, "added": 0, "checked": 0, "errors": 0,
                "reason": "", "checkedAt": "", "started": float("-inf")}

    def _selected(self, country):
        return [source for source in self.sources if not country or source.country == country]

    def start(self, country="", query="", *, force=False):
        interval = min(20, self.cooldown) if force else self.cooldown
        with self.lock:
            for source in self._selected(country):
                record = self.state[source.name]
                if record["phase"] == "running" or time.monotonic() - record["started"] < interval:
                    continue
                previous = record["checkedAt"]
                record.update(self._initial(), phase="running", started=time.monotonic(), checkedAt=previous)
                self.pool.submit(self._collect, source, query)
        return self.status(country)

    def start_one(self, catalog, filters):
        country = filters["country"]
        with self.lock:
            if self.manual["phase"] != "running":
                self.manual = {"phase": "running", "offerId": "", "country": country}
                self.pool.submit(self._collect_one, catalog, dict(filters))
        return self.status(country)

    def status(self, country=""):
        with self.lock:
            entries = [{"name": source.name, **{key: value for key, value in self.state[source.name].items()
                                                if key != "started"}}
                       for source in self._selected(country)]
            manual = dict(self.manual)
            return {"running": any(item["phase"] == "running" for item in entries), "sources": entries,
                    "indexed": sum(item["indexed"] for item in entries), "added": sum(item["added"] for item in entries),
                    "revision": self.revision, "nextRunAt": self.next_run, "manual": manual}

    def wait_for_index(self, country, seconds=2.5):
        with self.lock:
            self.lock.wait_for(lambda: (self.status(country)["indexed"] or not self.status(country)["running"]),
                               timeout=seconds)

    def _update(self, source, **values):
        with self.lock:
            self.state[source.name].update(values)
            self.lock.notify_all()

    def _collect(self, source, query):
        with self.source_locks[source.name]:
            self._collect_source(source, query)

    def _known(self):
        with db.connect(self.path) as conn:
            return {row[0] for row in conn.execute(
                "SELECT url FROM postings UNION SELECT source_url FROM catalog_details WHERE demo = 0")}

    def _index(self, post, classified, *, catalog=None, filters=None):
        url = post["url"]
        with db.connect(self.path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute("SELECT 1 FROM postings WHERE url = ?", (url,)).fetchone()
            covered = conn.execute("SELECT 1 FROM catalog_details WHERE source_url = ? AND demo = 0",
                                   (url,)).fetchone()
            if covered or (catalog is not None and exists):
                return "", False
            offer_id = db.write_posting(conn, post, classified)
            if catalog is not None and not catalog.matches_offer(conn, offer_id, filters):
                conn.rollback()
                return "", False
        with self.lock:
            self.revision += 1
        return str(offer_id), not exists

    def _collect_one(self, catalog, filters):
        budget = time.monotonic() + 65
        query = " ".join(filters[name] for name in ("q", "specialty", "skill", "city", "kind"))
        offer_id, reachable = "", False
        try:
            known = self._known()
            for source in self._selected(filters["country"]):
                remaining = budget - time.monotonic()
                if remaining <= 0:
                    break
                lock = self.source_locks[source.name]
                if not lock.acquire(timeout=min(8, remaining)):
                    continue
                try:
                    fetch = self.factory(source)
                    links = candidates(source, parse(fetch.get(source.index)), query)
                    reachable = True
                    unknown = [(url, title, meta) for url, title, meta in links
                               if url not in known and (not meta.get("deadline") or meta["deadline"] >= date.today().isoformat())]
                    for url, title, meta in unknown[:10]:
                        if time.monotonic() >= budget:
                            break
                        try:
                            result = source_post(source, url, title, meta, parse(fetch.get(url)))
                            if result:
                                offer_id, _ = self._index(*result, catalog=catalog, filters=filters)
                            if offer_id:
                                break
                        except (OSError, ValueError, RecursionError):
                            continue
                except (OSError, ValueError, RecursionError):
                    continue
                finally:
                    lock.release()
                if offer_id:
                    break
        except Exception:
            logging.exception("Échec de la recherche manuelle d'une offre")
        finally:
            with self.lock:
                self.manual.update(phase="added" if offer_id else "empty" if reachable else "error",
                                   offerId=offer_id)
                self.lock.notify_all()

    def _collect_source(self, source, query):
        checked = indexed = added = errors = 0
        budget = time.monotonic() + 30
        try:
            fetch = self.factory(source)
            listing = parse(fetch.get(source.index))
            known = self._known()
            with db.connect(self.path) as conn:
                repair = {row[0] for row in conn.execute(
                    "SELECT url FROM postings WHERE source = ? AND title = 'Société Française de Bioinformatique'",
                    (source.name,))}
            links = sorted(candidates(source, listing, query),
                           key=lambda item: (item[0] not in repair, item[0] in known))[:8]
            for url, title, meta in links:
                if time.monotonic() >= budget:
                    break
                if meta.get("deadline") and meta["deadline"] < date.today().isoformat():
                    continue
                try:
                    doc = parse(fetch.get(url))
                    checked += 1
                    result = source_post(source, url, title, meta, doc)
                    if result:
                        _, is_new = self._index(*result)
                        added += int(is_new)
                        indexed += 1
                except (HTTPError, URLError, OSError, ValueError, RecursionError):
                    errors += 1
                self._update(source, checked=checked, indexed=indexed, added=added, errors=errors)
            phase = "error" if errors and not checked else "done"
            reason = "Pages de détail indisponibles" if phase == "error" else (
                "Aucun lien d’offre reconnu" if not links else "")
        except (HTTPError, URLError, OSError, ValueError, RecursionError) as error:
            phase, reason = "error", error_label(error)
        except Exception:
            logging.exception("Échec de l’indexation de %s", source.name)
            phase, reason = "error", "Indexation indisponible"
        self._update(source, phase=phase, reason=reason, checkedAt=datetime.now(timezone.utc).isoformat())
