"""Pilot API shared by the Flask project and a dependency-free local launcher."""
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from finder.catalog import COUNTRIES, FOCUSES, Catalog, clean_text
from finder.rag import answer, assistant_status, clean_preferences, conditions
from finder.resume import MAX_PDF_BYTES, ResumeError, extract_text, recommend
from live_catalog import LiveCatalog


FILTERS = ("q", "kind", "specialty", "city", "skill", "country", "focus", "availability", "sort", "offer_id")
OFFER_PATH = re.compile(r"/api/offers/([1-9][0-9]{0,17})$")
RESUME_PDF = "/api/resume/extract"
RESUME_PROFILE = "/api/resume/recommend"
CATALOG_PATHS = ("/api/catalog", "/api/offers/<int:posting_id>", "/api/ask", "/api/reviews",
                 "/api/assistant/status", "/api/live", "/api/live/refresh", RESUME_PDF, RESUME_PROFILE)
FRONT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "frontend" / "src"
ASSETS = {
    "/config.js": (None, "text/javascript; charset=utf-8"),
    "/": ("pages/pilot.html", "text/html; charset=utf-8"),
    "/pilote/": ("pages/pilot.html", "text/html; charset=utf-8"),
    "/static/pilot.css": ("static/pilot.css", "text/css; charset=utf-8"),
    "/static/pilot.js": ("static/pilot.js", "text/javascript; charset=utf-8"),
    "/static/orientation.js": ("static/orientation.js", "text/javascript; charset=utf-8"),
    "/static/resume.js": ("static/resume.js", "text/javascript; charset=utf-8"),
    "/assets/stagelink-emblem-128.png": ("assets/stagelink-emblem-128.png", "image/png"),
}


def filters(raw):
    if not isinstance(raw, dict):
        raise ValueError("Les filtres doivent former un objet.")
    selected = {key: clean_text(raw, key, limit=180, optional=True) for key in FILTERS}
    if selected["kind"] not in ("", "pfe", "stage") or selected["country"] not in ("", *COUNTRIES):
        raise ValueError("Type d’offre ou pays invalide.")
    if selected["focus"] not in ("", *FOCUSES) or selected["availability"] not in ("", "all"):
        raise ValueError("Domaine ou disponibilité invalide.")
    if selected["sort"] not in ("", "recent", "relevance"):
        raise ValueError("Tri invalide.")
    if selected["offer_id"] and not re.fullmatch(r"[1-9][0-9]{0,17}", selected["offer_id"]):
        raise ValueError("Identifiant d’offre invalide.")
    return selected


def new_live(catalog):
    if os.environ.get("STAGELINK_LIVE", "1") == "0":
        return None
    live = LiveCatalog(catalog.path)
    live.start_periodic()
    return live


def live_status(live, country=""):
    return live.status(country) if live else {"running": False, "sources": [], "indexed": 0, "added": 0}


def post_limit(path):
    if path == RESUME_PDF:
        return MAX_PDF_BYTES
    return 64_000 if path == RESUME_PROFILE else 12_000


def dispatch(catalog, method, path, *, query=None, body=None, live=None):
    try:
        if method == "GET":
            if path == "/api/health":
                return {"ok": True}, 200
            if path == "/api/catalog":
                query = query or {}
                selected = filters(query)
                page = max(1, min(1000, int(query.get("page", 1))))
                size = max(1, min(100, int(query.get("size", 24))))
                country = selected["country"]
                if live and query.get("live") == "1":
                    live.start(country, selected["q"])
                offers, total = catalog.page(selected, page, size)
                return {"offers": offers, "total": total, "facets": catalog.facets(),
                        "page": page, "pages": max(1, (total + size - 1) // size),
                        "live": live_status(live, country)}, 200
            if path == "/api/live":
                return live_status(live, filters(query or {})["country"]), 200
            if path == "/api/assistant/status":
                return {**assistant_status(check=(query or {}).get("check") == "1"),
                        "desktop": bool(getattr(sys, "frozen", False))}, 200
            if path == "/api/reviews":
                return {"reviews": catalog.reviews()}, 200
            matched = OFFER_PATH.fullmatch(path)
            if matched:
                offer_id = matched[1]
                offer = catalog.get_offer(offer_id)
                if offer:
                    return {"offer": offer, "reviews": catalog.reviews(offer_id=offer_id)}, 200
        if method == "POST" and path == RESUME_PDF:
            return {"text": extract_text(body)}, 200
        if method == "POST" and path == RESUME_PROFILE:
            return recommend(catalog, body), 200
        if method == "POST" and path in ("/api/ask", "/api/reviews", "/api/live/refresh"):
            if not isinstance(body, dict):
                return {"error": "Le corps doit contenir un objet JSON."}, 400
            if path == "/api/ask":
                question = clean_text(body, "question", limit=450)
                selected = filters(body.get("filters", {}))
                previous = filters(body["context"]) if isinstance(body.get("context"), dict) else None
                profile = clean_preferences(body.get("preferences"))
                resolved, _ = conditions(catalog, question, selected, previous, profile)
                country = resolved.get("country", "")
                if live and body.get("live") is True and not selected["offer_id"]:
                    live.start(country, resolved["q"])
                    live.wait_for_index(country)
                result = answer(catalog, question, selected, previous, profile)
                result["live"] = live_status(live, country)
                return result, 200
            if path == "/api/live/refresh":
                selected = filters(body)
                if not live:
                    return {"error": "La collecte Web est désactivée."}, 503
                return live.start_one(catalog, selected), 202
            review_id = catalog.add_review(body)
            return {"id": review_id, "status": "pending"}, 201
    except ResumeError as error:
        return {"error": str(error)}, error.status
    except ValueError as error:
        return {"error": str(error)}, 400
    return {"error": "Page ou offre introuvable."}, 404


def register(app, catalog, allowed):
    from flask import jsonify, request

    live = new_live(catalog)

    def view(**_):
        body = None
        if request.method == "POST":
            origin = (request.headers.get("Origin") or "").rstrip("/")
            if origin and origin != request.host_url.rstrip("/") and origin not in allowed and "*" not in allowed:
                return jsonify(error="Origine de requête refusée."), 403
            if request.content_length is None or not 0 < request.content_length <= post_limit(request.path):
                return jsonify(error="Le corps de la requête est vide ou trop volumineux."), 413
            if request.path == RESUME_PDF:
                if request.mimetype != "application/pdf":
                    return jsonify(error="Choisis un fichier PDF."), 415
                body = request.get_data(cache=False)
            else:
                body = request.get_json(silent=True)
        response, code = dispatch(catalog, request.method, request.path,
                                  query=request.args.to_dict(), body=body, live=live)
        resp = jsonify(response)
        resp.headers["Cache-Control"] = "no-store"
        return resp, code

    for path in CATALOG_PATHS:
        methods = (("GET", "POST") if path.endswith("/reviews")
                   else ("POST",) if path.endswith(("/ask", "/refresh")) or path in (RESUME_PDF, RESUME_PROFILE)
                   else ("GET",))
        app.add_url_rule(path, path, view, methods=methods)


def serve_local(catalog, port, *, on_ready=None):
    live = new_live(catalog)

    class Handler(BaseHTTPRequestHandler):
        def send_content(self, status, content, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(content)

        def send_json(self, value, status=200):
            self.send_content(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            target = urlsplit(self.path)
            if target.path in ASSETS:
                asset, content_type = ASSETS[target.path]
                content = (FRONT / asset).read_bytes() if asset else b"window.STAGELINK_API = '';"
                self.send_content(200, content, content_type)
                return
            try:
                query = {key: values[0] for key, values in parse_qs(target.query, max_num_fields=20).items()}
            except ValueError:
                self.send_json({"error": "Nombre de filtres invalide."}, 400)
                return
            self.send_json(*dispatch(catalog, "GET", target.path, query=query, live=live))

        def do_POST(self):
            path = urlsplit(self.path).path
            origin = self.headers.get("Origin")
            if self.headers.get("Sec-Fetch-Site") == "cross-site" or (
                origin and urlsplit(origin).netloc != self.headers.get("Host")
            ):
                self.send_json({"error": "Origine de requête refusée."}, 403)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= post_limit(path):
                    self.send_json({"error": "Le corps de la requête est vide ou trop volumineux."}, 413)
                    return
                expected = "application/pdf" if path == RESUME_PDF else "application/json"
                if self.headers.get_content_type() != expected:
                    self.send_json({"error": "Format de fichier ou de requête invalide."}, 415)
                    return
                raw = self.rfile.read(size)
                body = raw if path == RESUME_PDF else json.loads(raw)
            except (ValueError, RecursionError):
                self.send_json({"error": "Corps JSON invalide ou trop volumineux."}, 400)
                return
            self.send_json(*dispatch(catalog, "POST", path, body=body, live=live))

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        page = f"http://127.0.0.1:{server.server_port}/pilote/"
        print(f"StageLink · {page}", flush=True)
        try:
            if on_ready:
                on_ready(page)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if live:
                live.close()
