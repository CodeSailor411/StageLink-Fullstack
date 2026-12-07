"""Add internship postings by link (for offers from sites the crawler cannot read, e.g. found on LinkedIn or a hospital page).

    python add_url.py https://example.com/stage-genie-biomedical [more links...] [--region tunisia|international]

The page is fetched politely (robots.txt respected), parsed (subject, organisation, e-mails, phones) and stored,
without the keyword filters: if you add it, it is kept.
"""
import argparse
import os
from pathlib import Path

import yaml

from finder import pipeline

BASE = Path(__file__).parent

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--region", choices=["auto", "tunisia", "international"], default="auto")
    args = ap.parse_args()
    db_path = os.environ.get("DB_PATH") or str(BASE / "data" / "internships.db")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    settings = (yaml.safe_load((BASE / "sources.yaml").read_text(encoding="utf-8")) or {}).get("settings")
    for url in args.urls:
        try:
            r = pipeline.ingest_url(url, db_path, settings, args.region)
            print(f"added: {r['title']!r} | {r['organization'] or 'organisation not found'} | {r['region']} | "
                  f"contacts: {', '.join(r['emails'] + r['phones']) or 'none found'}")
        except ValueError as e:
            print(f"NOT added ({url}): {e}")
