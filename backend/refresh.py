"""Crawl all enabled sources once and store the results, then say what happened (and why, if nothing).

    python refresh.py

Uses DB_PATH and sources.yaml exactly like the API does. Run it from cron / a scheduled job.
"""
import logging
import os
from pathlib import Path

import yaml

from finder import db, pipeline

BASE = Path(__file__).parent

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    db_path = os.environ.get("DB_PATH") or str(BASE / "data" / "internships.db")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    cfg = yaml.safe_load((BASE / "sources.yaml").read_text(encoding="utf-8")) or {}
    result = pipeline.run(cfg, db_path, progress=lambda m: None)
    print("\n=== Crawl report ===")
    for name, s in result.items():
        print(f"\n{name}\n  kept {s['kept']} of {s['pages']} posting pages   (details: "
              + ", ".join(f"{k}={v}" for k, v in s.items() if k not in ("kept", "pages", "sample_errors")) + ")")
        for line in pipeline.explain(s):
            print("  ->", line)
    total = db.stats(db_path)
    print(f"\nDatabase now holds {total['total']} internships "
          f"({total['tunisia']} Tunisia, {total['international']} international, {total['core']} with explicit biomedical keywords).")
    print(f"Database file: {db_path}")
