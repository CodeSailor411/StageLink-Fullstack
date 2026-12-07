import json
import re
from pathlib import Path


METADATA = {"id", "organization", "kind", "specialty", "city", "duration", "skills", "country", "focus",
            "source_url", "application_url", "published", "deadline", "starts_at", "verified_at"}
SECTIONS = {"résumé": "summary", "missions": "missions", "apprentissages": "learning",
            "encadrement": "supervision"}


def read_markdown(path):
    text = path.read_text(encoding="utf-8-sig").strip()
    parts = re.split(r"^## (.+?)\s*$", text, flags=re.MULTILINE)
    header = re.match(r"^# (.+)$", parts[0].splitlines()[0]) if parts[0] else None
    if not header or len(parts) < 3:
        raise ValueError("Le document doit contenir un titre # et au moins une offre ##.")
    offers = []
    for title, body in zip(parts[1::2], parts[2::2]):
        components = re.split(r"^### (.+?)\s*$", body, flags=re.MULTILINE)
        entry = {"title": title, "source_title": header[1], "source_locator": f"{path.name} · {title}"}
        for line in components[0].strip().splitlines():
            if not line.strip():
                continue
            name, separator, value = line.removeprefix("- ").partition(":")
            if not separator or name not in METADATA or name in entry:
                raise ValueError(f"Métadonnée inconnue ou répétée dans « {title} » : {line}")
            entry[name] = [item.strip() for item in value.split(",")] if name == "skills" else value.strip()
        for heading, content in zip(components[1::2], components[2::2]):
            field = SECTIONS.get(heading.strip().casefold())
            if not field or field in entry:
                raise ValueError(f"Section inconnue ou répétée dans « {title} » : {heading}")
            entry[field] = content.strip()
        offers.append(entry)
    return offers


def read_sources(paths):
    offers = []
    for filename in paths:
        path = Path(filename)
        if path.suffix.lower() == ".md":
            offers.extend(read_markdown(path))
        elif path.suffix.lower() == ".json":
            records = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(records, list):
                raise ValueError(f"{path.name} doit contenir un tableau d’offres.")
            offers.extend(records)
        else:
            raise ValueError(f"Format non pris en charge : {path.suffix}. Utiliser Markdown ou JSON.")
    return offers
