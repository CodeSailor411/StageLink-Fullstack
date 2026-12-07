"""Rules shared by public-list crawling and offer export."""
import re
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .textutil import normalize


MONTHS = dict(zip(
    ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre",
     "octobre", "novembre", "decembre"), range(1, 13),
))
MONTHS.update(dict(zip(
    ("january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"), range(1, 13),
)))
TRACKING = {"ref", "source", "tracking", "fbclid", "gclid"}
INTERNSHIP_LABEL = re.compile(r"\b(stage|stages|stagiaire|internship|intern|pfe)\b", re.I)
LOCATION_COUNTRIES = {
    "tunisia": "TN", "tunisie": "TN", "france": "FR", "belgique": "BE", "belgium": "BE",
    "suisse": "CH", "switzerland": "CH", "canada": "CA", "allemagne": "DE", "germany": "DE",
    "maroc": "MA", "morocco": "MA", "royaume uni": "GB", "united kingdom": "GB", "uk": "GB",
    "espagne": "OTHER", "spain": "OTHER", "suede": "OTHER", "italie": "OTHER",
}


def location_country(location):
    text = normalize(location or "")
    return next((country for name, country in LOCATION_COUNTRIES.items()
                 if re.search(r"\b" + re.escape(name) + r"\b", text)), "")


def canonical_url(url):
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
             if key.lower() not in TRACKING and not key.lower().startswith("utm_")]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, urlencode(sorted(query)), ""))


def readable_date(value):
    raw = str(value or "").strip()
    for candidate in (raw[:10], raw):
        try:
            return date.fromisoformat(candidate).isoformat()
        except ValueError:
            pass
    text = normalize(raw)
    match = re.search(r"\b(\d{1,2})[ /.-]+([a-z]+|\d{1,2})[ /.-]+(20\d{2})\b", text)
    if match:
        day, month, year = match.groups()
        try:
            return date(int(year), int(month) if month.isdigit() else MONTHS[month], int(day)).isoformat()
        except (ValueError, KeyError):
            return ""
    return ""


def deadline_from_text(value):
    dates = []
    for line in str(value or "").splitlines():
        match = re.search(r"date limite(?: pour postuler)?\s*:?|candidatures? jusqu(?:’|')au|"
                          r"apply by|application deadline\s*:?", normalize(line))
        if match:
            result = readable_date(normalize(line)[match.end():])
            if result:
                dates.append(result)
    return min(dates, default="")
