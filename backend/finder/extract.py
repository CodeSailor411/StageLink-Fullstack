"""Turn one posting page (HTML) into a dict: title, organisation, contacts, location, dates, text."""
import copy
import json
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from .classifier import tunisian_place

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
_BAD_TLDS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "css", "js"}
_OBFUSCATED = [(re.compile(r"\s*[\[\(]\s*at\s*[\]\)]\s*", re.I), "@"),
               (re.compile(r"\s*[\[\(]\s*(?:dot|point)\s*[\]\)]\s*", re.I), ".")]

_SEP = r"[\s.\-]"
PHONE_RES = [
    # international, with + or 00 prefix (+216 71 123 456, +49 30 1234 5678)
    re.compile(r"(?<![\d+])(?:\+|00)\d{1,3}" + _SEP + r"?(?:\(0\)" + _SEP + r"?)?\d{1,4}(?:" + _SEP +
               r"?\d{2,4}){2,4}(?![\s.\-]?\d)"),
    # Tunisian 8-digit numbers written 71 123 456 / 71.123.456
    re.compile(r"(?<![\d+])(?<!\d[\s.\-])\d{2}[\s.\-]\d{3}[\s.\-]\d{3}(?![\s.\-]?\d)"),
    # ... or 71 12 34 56 (the extra lookbehind stops it matching the tail of longer 10-digit numbers)
    re.compile(r"(?<![\d+])(?<!\d[\s.\-])\d{2}[\s.\-]\d{2}[\s.\-]\d{2}[\s.\-]\d{2}(?![\s.\-]?\d)"),
]

ORG_LABEL_RE = re.compile(
    r"(?:Entreprise|Soci[eé]t[eé]|Company|Employeur|Employer|Organisation|Organization|Recruteur|Raison sociale)"
    r"\s*[:\-–]\s*([^\n|]{2,80})", re.I)

_DROP_ALWAYS = ["script", "style", "noscript", "svg", "nav", "footer"]


def _clean(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _html_to_text(html: str) -> str:
    return BeautifulSoup(html or "", "lxml").get_text("\n", strip=True)


def _jobpostings(soup):
    """Yield schema.org JobPosting objects from JSON-LD blocks (many job sites provide them)."""
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except Exception:
            continue
        stack = [data]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack.extend(x)
            elif isinstance(x, dict):
                graph = x.get("@graph")
                if graph:
                    stack.extend(graph if isinstance(graph, list) else [graph])
                t = x.get("@type")
                if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
                    yield x


def _org_name(o) -> str:
    if isinstance(o, dict):
        return _clean(o.get("name"))
    return _clean(o) if isinstance(o, str) else ""


def _location(loc) -> str:
    if isinstance(loc, list):
        loc = loc[0] if loc else None
    if not isinstance(loc, dict):
        return _clean(loc)
    addr = loc.get("address", loc)
    if isinstance(addr, str):
        return _clean(addr)
    country = addr.get("addressCountry")
    if isinstance(country, dict):
        country = country.get("name")
    return _clean(", ".join(p for p in (addr.get("addressLocality"), addr.get("addressRegion"), country) if p))


def _meta(soup, prop):
    m = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
    return _clean(m.get("content")) if m else ""


def _valid_email(e: str) -> bool:
    return e.rsplit(".", 1)[-1].lower() not in _BAD_TLDS


def extract_emails(text: str, mailto=()) -> list:
    for pat, rep in _OBFUSCATED:
        text = pat.sub(rep, text)
    found = list(mailto) + EMAIL_RE.findall(text)
    out, seen = [], set()
    for e in found:
        e = e.strip().strip(".,;:").lower()
        if e and _valid_email(e) and e not in seen and EMAIL_RE.fullmatch(e):
            seen.add(e)
            out.append(e)
    return out


def extract_phones(text: str, tel_links=()) -> list:
    found = list(tel_links)
    for rx in PHONE_RES:
        found.extend(m.group(0) for m in rx.finditer(text))
    cands = []
    for p in found:
        p = _clean(p)
        digits = re.sub(r"\D", "", p)
        if 8 <= len(digits) <= 15:
            cands.append((p, digits))
    out, seen = [], []
    for p, digits in cands:
        # skip duplicates and local forms already covered by an international form (71 123 456 inside +216 71 123 456)
        if any(digits in other for other in seen) or any(digits in o for _, o in cands if o != digits):
            continue
        seen.append(digits)
        out.append(p)
    return out


def _main_root(soup, css=None):
    root = soup.select_one(css) if css else None
    fell_back = False
    if root is None:
        root = soup.find("article") or soup.find("main")
    if root is None:
        root, fell_back = (soup.body or soup), True
    clone = copy.copy(root)
    for t in clone(_DROP_ALWAYS + (["header"] if fell_back else [])):
        t.decompose()
    return clone


def parse_posting(html, url: str, src: dict | None = None) -> dict:
    src = src or {}
    sel = src.get("selectors") or {}
    soup = BeautifulSoup(html, "lxml")
    host = urlparse(url).hostname or ""

    title = org = location = description = posted = deadline = ""
    ld = next(iter(_jobpostings(soup)), None)
    if ld:
        title = _clean(ld.get("title") or ld.get("name"))
        org = _org_name(ld.get("hiringOrganization"))
        location = _location(ld.get("jobLocation"))
        description = _html_to_text(ld.get("description") or "")
        posted, deadline = _clean(ld.get("datePosted")), _clean(ld.get("validThrough"))

    def pick(css):
        el = soup.select_one(css) if css else None
        return _clean(el.get_text(" ")) if el else ""

    h1 = soup.find("h1")
    title = (pick(sel.get("title")) or title or (_clean(h1.get_text(" ")) if h1 else "")
             or _meta(soup, "og:title") or (_clean(soup.title.get_text()) if soup.title else ""))
    org = pick(sel.get("organization")) or org
    location = pick(sel.get("location")) or location

    root = _main_root(soup, sel.get("description"))
    text = root.get_text("\n", strip=True)
    mailto = [a["href"][7:].split("?")[0] for a in root.select("a[href^='mailto:']")]
    tels = [a["href"][4:].split("?")[0] for a in root.select("a[href^='tel:']")]

    if not org:
        m = ORG_LABEL_RE.search(text)
        org = _clean(m.group(1)) if m else ""
    if not org and not src.get("aggregator"):
        org = _meta(soup, "og:site_name") or host  # a company's own careers page: the site *is* the giver

    emails = extract_emails(text, mailto)
    if src.get("aggregator"):  # drop the job board's own support/contact addresses
        emails = [e for e in emails if not host.endswith(e.split("@", 1)[1]) and
                  not e.split("@", 1)[1].endswith(host.removeprefix("www."))]
    phones = extract_phones(text, tels)

    body = description if len(description) > 200 else (description + "\n" + text).strip()
    return {
        "url": url,
        "source": src.get("name") or host,
        "title": title,
        "organization": org,
        "emails": emails,
        "phones": phones,
        "location": location or tunisian_place(f"{title} {body[:1500]}"),
        "description": body[:6000],
        "posted_at": posted,
        "deadline": deadline,
    }
