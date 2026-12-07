"""Text normalisation and keyword matching (accent-insensitive, French/English/Arabic)."""
import re
import unicodedata
from functools import lru_cache

# keep latin letters, digits and the Arabic block; everything else becomes a space
_NON_WORD = re.compile(r"[^a-z0-9؀-ۿ]+")


def normalize(text: str) -> str:
    """Lowercase, strip accents, replace punctuation (hyphens, apostrophes...) by spaces."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return _NON_WORD.sub(" ", text).strip()


@lru_cache(maxsize=None)
def kw_regex(keyword: str):
    """Compile a keyword. A trailing '*' means prefix match (biomedic* -> biomedical, biomedicale...)."""
    prefix = keyword.endswith("*")
    core = normalize(keyword.rstrip("*"))
    return re.compile(r"\b" + core + (r"\w*" if prefix else r"\b"))


def find_matches(norm_text: str, keywords) -> list:
    return [k for k in keywords if kw_regex(k).search(norm_text)]


def count_matches(norm_text: str, keywords) -> int:
    return sum(len(kw_regex(k).findall(norm_text)) for k in keywords)
