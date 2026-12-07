"""SQLite storage + filtered search.

List columns are stored delimited (',a,b,' or '|p1|p2|') so LIKE '%,a,%' matches exact items only.
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS postings(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  url TEXT UNIQUE NOT NULL,
  title TEXT, organization TEXT, emails TEXT, phones TEXT, location TEXT,
  region TEXT, source TEXT, levels TEXT, programs TEXT, tracks TEXT,
  snippet TEXT, score INTEGER, posted_at TEXT, deadline TEXT, scraped_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_region ON postings(region);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


@contextmanager
def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init(path):
    with connect(path) as con:
        con.executescript(SCHEMA)
        con.execute("BEGIN IMMEDIATE")
        columns = {r["name"] for r in con.execute("PRAGMA table_info(postings)")}
        for name in ("country", "full_description"):
            if name not in columns:
                con.execute(f"ALTER TABLE postings ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        if "skills" not in columns:
            # database made by an older version: add the column and fill it from what is stored
            from .classifier import detect_skills
            con.execute("ALTER TABLE postings ADD COLUMN skills TEXT DEFAULT ''")
            for r in con.execute("SELECT id, title, organization, snippet FROM postings").fetchall():
                con.execute("UPDATE postings SET skills=? WHERE id=?",
                            (_pack(detect_skills(f"{r['title']} {r['snippet']}")), r["id"]))


def _pack(items, sep=",") -> str:
    return sep + sep.join(items) + sep if items else ""


def _unpack(s, sep=",") -> list:
    return [x for x in (s or "").split(sep) if x]


def write_posting(con, posting: dict, cls) -> int:
    row = {
        "url": posting["url"], "title": posting["title"], "organization": posting["organization"],
        "emails": _pack(posting["emails"]), "phones": _pack(posting["phones"], "|"),
        "location": posting["location"], "region": cls.region, "source": posting["source"],
        "skills": _pack(getattr(cls, "skills", [])), "levels": _pack(cls.levels), "programs": _pack(cls.programs), "tracks": _pack(cls.tracks),
        "snippet": " ".join(posting["description"].split())[:400], "score": cls.biomedical_score,
        "country": posting.get("country") or "",
        "full_description": posting["description"][:6000],
        "posted_at": posting["posted_at"], "deadline": posting["deadline"],
        "scraped_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    cols = ", ".join(row)
    marks = ", ".join(f":{k}" for k in row)
    updates = ", ".join(f"{k}=excluded.{k}" for k in row if k != "url")
    saved = con.execute(
        f"INSERT INTO postings({cols}) VALUES({marks}) ON CONFLICT(url) DO UPDATE SET {updates} RETURNING id",
        row,
    ).fetchone()
    return saved["id"]


def upsert(path, posting: dict, cls) -> None:
    with connect(path) as con:
        write_posting(con, posting, cls)


def set_meta(path, key, value) -> None:
    with connect(path) as con:
        con.execute("INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, str(value)))


def get_meta(path, key, default=None):
    with connect(path) as con:
        row = con.execute("SELECT v FROM meta WHERE k = ?", (key,)).fetchone()
    return row["v"] if row else default


def stats(path) -> dict:
    """Counts for the public site: lets the UI say *why* a list is empty."""
    with connect(path) as con:
        row = con.execute("SELECT COUNT(*) AS total, COALESCE(SUM(region = 'tunisia'), 0) AS tunisia, "
                          "COALESCE(SUM(region = 'international'), 0) AS international, "
                          "COALESCE(SUM(score >= 1), 0) AS core FROM postings "
                          "WHERE url NOT LIKE 'document:%'").fetchone()
    out = dict(row)
    out["last_crawl_at"] = get_meta(path, "last_crawl_at")
    return out


def search(path, region=None, level=None, program=None, track=None, q=None,
           has_contact=False, strict_level=False, core_only=False, skills=None, limit=200, offset=0) -> list:
    where, args = ["url NOT LIKE 'document:%'"], []
    if region:
        where.append("region = ?")
        args.append(region)
    if level:
        clause = "levels LIKE ?"
        args.append(f"%,{level},%")
        if not strict_level:  # postings that never state a level stay visible
            clause += " OR levels LIKE '%,any,%'"
        where.append(f"({clause})")
    if program:
        where.append("programs LIKE ?")
        args.append(f"%,{program},%")
    if track:
        where.append("tracks LIKE ?")
        args.append(f"%,{track},%")
    if skills:  # any of the chosen skills
        where.append("(" + " OR ".join(["skills LIKE ?"] * len(skills)) + ")")
        args += [f"%,{s},%" for s in skills]
    if q:
        where.append("(title LIKE ? OR organization LIKE ? OR snippet LIKE ?)")
        args += [f"%{q}%"] * 3
    if has_contact:
        where.append("(emails != '' OR phones != '')")
    if core_only:  # at least one explicit biomedical keyword (otherwise the posting is only a "related field")
        where.append("score >= 1")
    sql = "SELECT * FROM postings"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY score DESC, scraped_at DESC LIMIT ? OFFSET ?"
    with connect(path) as con:
        rows = con.execute(sql, [*args, int(limit), int(offset)]).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["emails"] = _unpack(d["emails"])
        d["phones"] = _unpack(d["phones"], "|")
        for c in ("levels", "programs", "tracks", "skills"):
            d[c] = _unpack(d[c])
        out.append(d)
    return out
