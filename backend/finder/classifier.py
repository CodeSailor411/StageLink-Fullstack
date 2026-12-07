"""Rule-based classifier: is this an internship? is it biomedical? which level / programme / track? which region?

The interface (classify -> Classification) is deliberately small so you can later swap the keyword
rules for an embedding model or an LLM call without touching the crawler or the UI.
"""
from dataclasses import dataclass, field
from urllib.parse import urlparse

from .taxonomy import (BIOMED_CORE, INTERNSHIP_KEYWORDS, LEVEL_KEYWORDS, PROGRAMS, SKILLS, TUNISIA_PLACES)
from .textutil import count_matches, find_matches, normalize


@dataclass
class Classification:
    is_internship: bool
    biomedical_score: int
    levels: list = field(default_factory=list)    # ["licence", "master"] or ["any"] when unstated
    programs: list = field(default_factory=list)  # ["lic-gbm", "mp-gbm"]
    tracks: list = field(default_factory=list)    # ["lic-gbm.imaging"]
    region: str = "international"
    skills: list = field(default_factory=list)    # ["python", "matlab"]


def detect_region(source_region: str, norm_text: str, url: str, emails) -> str:
    if source_region in ("tunisia", "international"):
        return source_region
    host = urlparse(url).hostname or ""
    if host.endswith(".tn") or any(e.endswith(".tn") for e in emails):
        return "tunisia"
    return "tunisia" if find_matches(norm_text, TUNISIA_PLACES) else "international"


def detect_skills(text: str) -> list:
    n = normalize(text)
    return [s["id"] for s in SKILLS if find_matches(n, s["keywords"])]


def tunisian_place(text: str) -> str:
    hits = find_matches(normalize(text), TUNISIA_PLACES)
    return hits[0].title() if hits else ""


def classify(title: str, body: str, url: str, emails=(), source_region: str = "auto") -> Classification:
    t, b = normalize(title), normalize(body)
    u = normalize(urlparse(url).path)
    whole = f"{t} {b}"

    # internship: keyword in title/URL, or repeated in the body (single mentions are usually job-ad boilerplate)
    is_intern = bool(find_matches(f"{t} {u}", INTERNSHIP_KEYWORDS)) or count_matches(b, INTERNSHIP_KEYWORDS) >= 3
    score = len(find_matches(whole, BIOMED_CORE))

    levels = [lvl for lvl, kws in LEVEL_KEYWORDS.items() if find_matches(whole, kws)] or ["any"]

    programs, tracks = [], []
    for prog in PROGRAMS:
        if levels != ["any"] and prog["level"] not in levels:
            continue
        hit_tracks = [tr for tr in prog["tracks"] if find_matches(whole, tr["keywords"])]
        if hit_tracks or find_matches(whole, prog["keywords"]):
            programs.append(prog["id"])
            tracks.extend(f"{prog['id']}.{tr['id']}" for tr in hit_tracks)

    return Classification(is_intern, score, levels, programs, tracks,
                          detect_region(source_region, whole, url, emails), detect_skills(whole))
