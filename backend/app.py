"""StageLink internship finder - JSON API (no HTML is served from here).

Public:  GET /api/health  /api/stats  /api/taxonomy  /api/postings  /api/export.csv
Private: POST /api/admin/refresh, POST /api/admin/add, GET /api/admin/status   (Authorization: Bearer <ADMIN_TOKEN>)

Config (environment variables, see .env.example):
  DB_PATH          SQLite file (default backend/data/internships.db)
  ALLOWED_ORIGINS  comma-separated frontend origins allowed by CORS, e.g. https://stagelink.example
  ADMIN_TOKEN      long random string; admin endpoints are disabled while it is empty
  CRAWL_ON_EMPTY   "1" (default): start one background crawl at startup when the database is empty
  TRUST_PROXY      "1" when behind one reverse proxy (Render, Fly, nginx...) so client IPs are read correctly
  RATE_LIMIT       requests per minute per IP (default 120)
"""
import csv
import hmac
import io
import logging
import os
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

import yaml
from flask import Flask, Response, jsonify, request
from werkzeug.middleware.proxy_fix import ProxyFix

from catalog_web import register as register_catalog
from finder import db, pipeline
from finder.catalog import Catalog
from finder.taxonomy import LEVELS, PROGRAMS, SEARCH_TERMS, SKILLS

BASE = Path(__file__).parent
REGIONS = {"tunisia", "international"}
MAX_LIMIT = 200


def create_app(db_path=None, admin_token=None, origins=None, rate_limit=None, sources_path=None, crawl_on_empty=None):
    app = Flask(__name__, static_folder=None)  # the API serves no files itself
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

    db_path = db_path or os.environ.get("DB_PATH") or str(BASE / "data" / "internships.db")
    admin_token = os.environ.get("ADMIN_TOKEN", "") if admin_token is None else admin_token
    if origins is None:
        origins = os.environ.get("ALLOWED_ORIGINS", "")
    allowed = {o.strip().rstrip("/") for o in origins.split(",") if o.strip()}
    rate_limit = int(rate_limit or os.environ.get("RATE_LIMIT", 120))
    sources_path = Path(sources_path or BASE / "sources.yaml")
    if crawl_on_empty is None:
        crawl_on_empty = os.environ.get("CRAWL_ON_EMPTY", "1") == "1"

    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    register_catalog(app, Catalog(db_path), allowed)
    if os.environ.get("TRUST_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    state = {"running": False, "message": "idle", "stats": {}, "explain": {}}
    lock = threading.Lock()
    hits = defaultdict(deque)

    # ---------------------------------------------------------------- middleware
    @app.before_request
    def throttle():
        if request.method == "OPTIONS":
            return None
        now, q = time.monotonic(), hits[request.remote_addr]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= rate_limit:
            return jsonify(error="rate limit exceeded, retry in a minute"), 429
        q.append(now)
        return None

    @app.after_request
    def headers(resp):
        origin = (request.headers.get("Origin") or "").rstrip("/")
        if origin and ("*" in allowed or origin in allowed):
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            resp.headers["Access-Control-Max-Age"] = "600"
        resp.headers["Vary"] = "Origin"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    def need_admin():
        if not admin_token:
            return jsonify(error="admin endpoints are disabled (ADMIN_TOKEN not set)"), 503
        sent = request.headers.get("Authorization", "")
        if not hmac.compare_digest(sent, f"Bearer {admin_token}"):
            return jsonify(error="unauthorized"), 401
        return None

    # ---------------------------------------------------------------- helpers
    def filters():
        a = request.args
        region = a.get("region")
        if region and region not in REGIONS:
            raise ValueError("region must be 'tunisia' or 'international'")
        try:
            limit = max(1, min(int(a.get("limit", 100)), MAX_LIMIT))
            offset = max(0, int(a.get("offset", 0)))
        except ValueError:
            raise ValueError("limit and offset must be integers")
        skill_ids = {s["id"] for s in SKILLS}
        skills = [s for s in (a.get("skills") or "").split(",") if s in skill_ids][:10]
        return dict(
            skills=skills or None, region=region or None, level=a.get("level") or None, program=a.get("program") or None,
            track=a.get("track") or None, q=(a.get("q") or "").strip()[:100] or None,
            has_contact=a.get("has_contact") == "1", strict_level=a.get("strict_level") == "1",
            core_only=a.get("core_only") == "1", limit=limit, offset=offset)

    @app.errorhandler(ValueError)
    def bad_request(e):
        return jsonify(error=str(e)), 400

    def csv_safe(v):
        v = "" if v is None else str(v)
        return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v  # neutralise spreadsheet formulas

    def load_cfg():
        return yaml.safe_load(sources_path.read_text(encoding="utf-8")) or {}

    # ---------------------------------------------------------------- crawling
    def worker():
        try:
            result = pipeline.run(load_cfg(), db_path, progress=lambda m: state.update(message=m))
            state["stats"] = result
            state["explain"] = {name: pipeline.explain(s) for name, s in result.items()}
            state["message"] = "done"
        except Exception as e:
            logging.exception("refresh failed")
            state["message"] = f"error: {e}"
        finally:
            state["running"] = False

    def start_crawl() -> bool:
        with lock:
            if state["running"]:
                return False
            state.update(running=True, message="starting", stats={}, explain={})
        threading.Thread(target=worker, daemon=True).start()
        return True

    # ---------------------------------------------------------------- public API
    @app.get("/api/health")
    def health():
        return jsonify(ok=True)

    @app.get("/api/stats")
    def stats():
        out = db.stats(db_path)
        out["crawling"] = state["running"]
        resp = jsonify(out)
        resp.headers["Cache-Control"] = "public, max-age=30"
        return resp

    @app.get("/api/taxonomy")
    def taxonomy():
        programs = [{"id": p["id"], "level": p["level"], "label": p["label"],
                     "tracks": [{"id": t["id"], "label": t["label"]} for t in p["tracks"]]} for p in PROGRAMS]
        resp = jsonify(levels=LEVELS, programs=programs, search_terms=SEARCH_TERMS,
                       skills=[{"id": s["id"], "label": s["label"], "group": s["group"]} for s in SKILLS])
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.get("/api/postings")
    def postings():
        resp = jsonify(db.search(db_path, **filters()))
        resp.headers["Cache-Control"] = "public, max-age=60"
        return resp

    @app.get("/api/export.csv")
    def export_csv():
        f = filters()
        f["limit"] = 5000
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["subject", "organization", "emails", "phones", "location", "region", "skills", "source", "deadline", "url"])
        for r in db.search(db_path, **f):
            w.writerow([csv_safe(x) for x in (r["title"], r["organization"], "; ".join(r["emails"]),
                                              "; ".join(r["phones"]), r["location"], r["region"], "; ".join(r["skills"]), r["source"],
                                              r["deadline"], r["url"])])
        return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=stagelink-internships.csv"})

    # ---------------------------------------------------------------- admin API
    @app.post("/api/admin/refresh")
    def refresh():
        denied = need_admin()
        if denied:
            return denied
        if not start_crawl():
            return jsonify(started=False, message="already running"), 409
        return jsonify(started=True), 202

    @app.post("/api/admin/add")
    def add():
        """Add one posting by URL (for offers found on sites the crawler cannot read). Body: {"url": ..., "region": ...}"""
        denied = need_admin()
        if denied:
            return denied
        body = request.get_json(silent=True) or {}
        url = str(body.get("url", "")).strip()
        region = body.get("region", "auto")
        if not url or len(url) > 2000:
            return jsonify(error="a 'url' is required"), 400
        if region not in ("auto", "tunisia", "international"):
            return jsonify(error="region must be auto, tunisia or international"), 400
        try:
            added = pipeline.ingest_url(url, db_path, load_cfg().get("settings"), region)
        except ValueError as e:
            return jsonify(error=str(e)), 422
        return jsonify(added), 201

    @app.get("/api/admin/status")
    def status():
        denied = need_admin()
        return denied or jsonify(state)

    if crawl_on_empty and db.stats(db_path)["total"] == 0 and sources_path.exists():
        logging.info("database is empty: starting the first crawl in the background")
        start_crawl()

    return app
