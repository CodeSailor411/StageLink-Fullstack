"""Start StageLink on your own computer with ONE command:   python run.py

It installs what is missing, builds the website, starts the server, and opens your browser.
Press Ctrl+C (or close the window) to stop.   Add --crawl to look for new internships right now.

The same file is the entry point of the packaged app (StageLink.exe, see build_exe.py): there everything is already
inside the program, and your data (database + sources.yaml) lives in %LOCALAPPDATA%\\StageLink (Windows) or ~/.stagelink.
"""
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import traceback
import uuid
import webbrowser
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)           # True inside the packaged app
ROOT = Path(__file__).resolve().parent
RES = Path(getattr(sys, "_MEIPASS", ROOT))       # where the packaged app keeps its bundled files
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
DIST = RES / "frontend" / "dist-local" if FROZEN else FRONTEND / "dist-local"


def ensure_packages():
    if FROZEN:
        return
    try:
        import bs4, flask, jinja2, lxml, requests, waitress, yaml  # noqa: F401
    except ImportError:
        print("Installing the needed Python packages (one time, about a minute)...")
        cmd = [sys.executable, "-m", "pip", "install", "-q", "-r", str(BACKEND / "requirements.txt"), "jinja2"]
        if subprocess.call(cmd) != 0:
            sys.exit("Could not install packages. Check your internet connection, then run again.")


def build_site():
    if FROZEN:
        return                                   # already built into the app
    env = dict(os.environ, STAGELINK_API_BASE="", STAGELINK_DIST=str(DIST))  # same address for site and data
    subprocess.run([sys.executable, str(FRONTEND / "build.py")], cwd=FRONTEND, env=env,
                   stdout=subprocess.DEVNULL, check=True)


def data_locations():
    """(database path, sources.yaml path). The packaged app keeps both in a user folder you can edit."""
    if not FROZEN:
        return os.environ.get("DB_PATH") or str(BACKEND / "data" / "internships.db"), BACKEND / "sources.yaml"
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".stagelink-data")
    folder = Path(base) / "StageLink" if os.environ.get("LOCALAPPDATA") else Path.home() / ".stagelink"
    old = folder.parent / "Achilles" if os.environ.get("LOCALAPPDATA") else Path.home() / ".achilles"   # name before the rebrand
    if old.exists() and not folder.exists():
        old.rename(folder)  # keep the internships already collected
    folder.mkdir(parents=True, exist_ok=True)
    sources = folder / "sources.yaml"
    def version(path):
        m = re.search(r"sources-version:\s*(\d+)", path.read_text(encoding="utf-8", errors="ignore")[:300]) if path.exists() else None
        return int(m.group(1)) if m else 0
    if version(sources) < version(RES / "sources.yaml") or not sources.exists():
        if sources.exists():  # a newer StageLink ships better sources: keep your old file next to it
            shutil.copy(sources, folder / "sources.previous.yaml")
        shutil.copy(RES / "sources.yaml", sources)
    print(f"Your data folder: {folder}   (edit sources.yaml there to change where StageLink looks)")
    return str(os.environ.get("DB_PATH") or folder / "internships.db"), sources


def free_port(start=8000):
    for port in range(start, start + 20):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    sys.exit("No free port found between 8000 and 8019.")


def selftest():
    """`StageLink --selftest`: checks that the page parser, classifier and settings file work inside this program."""
    import yaml
    from finder.classifier import classify
    from finder.extract import parse_posting
    html = ('<html><body><main><h1>Stage PFE genie biomedical</h1><p>Entreprise : DemoMed</p>'
            '<p>Stage PFE instrumentation biomedicale. Contact: rh [at] demomed [dot] tn, +216 71 123 456</p></main></body></html>')
    post = parse_posting(html, "https://demo.example.tn/stage/1", {"name": "demo"})
    cls = classify(post["title"], post["description"], post["url"], post["emails"], "auto")
    cfg = yaml.safe_load(Path(data_locations()[1]).read_text(encoding="utf-8"))
    ok = (post["organization"] == "DemoMed" and post["emails"] == ["rh@demomed.tn"] and cls.is_internship
          and cls.biomedical_score >= 1 and cls.region == "tunisia" and len(cfg["sources"]) >= 1)
    print("SELFTEST", "OK" if ok else "FAILED", "|", post["organization"], post["emails"], post["phones"], cls.region, cls.programs)
    sys.exit(0 if ok else 1)


def main():
    ensure_packages()
    if not FROZEN:
        sys.path.insert(0, str(BACKEND))
    if "--selftest" in sys.argv:
        selftest()
    if not FROZEN:
        print("Building the website...")
        build_site()
        os.chdir(BACKEND)
    from datetime import datetime, timedelta, timezone
    from flask import abort, jsonify, request, send_from_directory
    from app import create_app
    from finder import db
    from finder.catalog import Catalog
    from finder.classifier import classify

    pilot = "--pilot" in sys.argv
    db_path, sources = data_locations()
    if pilot:
        Catalog(db_path).seed()
    token = os.urandom(24).hex()
    app = create_app(db_path=db_path, admin_token=token, sources_path=sources,
                     crawl_on_empty=False if pilot else None)
    port = free_port()
    url = f"http://127.0.0.1:{port}"

    @app.get("/local/status")
    def local_status():  # lets the page know it runs as the local app (so it shows the search button)
        return jsonify(local=True)

    auth = {"Authorization": f"Bearer {token}"}

    def guard():
        # only this page may use these buttons: a web page on another site cannot forge these two checks
        origin = request.headers.get("Origin")
        if request.headers.get("X-StageLink") != "1" or (origin and origin != url):
            abort(403)

    @app.post("/local/refresh")
    def local_refresh():
        guard()
        r = app.test_client().post("/api/admin/refresh", headers=auth)
        return jsonify(started=r.status_code == 202), r.status_code

    @app.get("/local/progress")
    def local_progress():  # what the search is doing now, and (when finished) what each source gave and why
        return jsonify(app.test_client().get("/api/admin/status", headers=auth).get_json())

    @app.post("/local/parse")
    def local_parse():
        """Pre-fill the 'Add an internship' form from pasted text (e.g. a LinkedIn post). Nothing is fetched."""
        guard()
        from finder.extract import extract_emails, extract_phones
        from finder.classifier import tunisian_place
        text = str((request.get_json(silent=True) or {}).get("text") or "")[:20000]
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        link = re.search(r"https?://[^\s<>\"]+", text)
        org = re.search(r"(?:company|soci[ée]t[ée]|entreprise|chez|at)\s*[:\-]?\s*([^\n,.|]{2,60})", text, re.I)
        place = tunisian_place(text)
        return jsonify(title=(lines[0] if lines else "")[:200], notes=text[:3000], url=link.group(0) if link else "",
                       email=(extract_emails(text) or [""])[0], phone=(extract_phones(text) or [""])[0],
                       organization=org.group(1).strip() if org else "", location=place or "",
                       region="tunisia" if place else "international")

    @app.post("/local/add")
    def local_add():
        """Save an internship you found yourself (LinkedIn, a friend, a poster...)."""
        guard()
        b = request.get_json(silent=True) or {}
        text = lambda k, n: str(b.get(k) or "").strip()[:n]
        title, link, email = text("title", 200), text("url", 500), text("email", 200).lower()
        phone, region = re.sub(r"[^0-9+().\- ]", "", text("phone", 40)), b.get("region")
        if not title:
            return jsonify(error="Please enter the subject of the internship."), 400
        if link and not re.match(r"^https?://", link, re.I):
            return jsonify(error="The link must start with http:// or https://"), 400
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return jsonify(error="That e-mail address does not look right."), 400
        if region not in ("tunisia", "international"):
            return jsonify(error="Choose Tunisia or International."), 400
        notes = text("notes", 3000)
        post = {"url": link or f"manual:{uuid.uuid4().hex}", "title": title, "organization": text("organization", 200),
                "emails": [email] if email else [], "phones": [phone] if phone.strip() else [],
                "location": text("location", 100), "source": "Added by you", "description": notes,
                "posted_at": "", "deadline": ""}
        db.upsert(db_path, post, classify(title, notes, post["url"], post["emails"], region))
        return jsonify(saved=True), 201

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def site(path):  # the website, served next to the API (API routes under /api win)
        target = (DIST / path).resolve()
        if DIST.resolve() not in target.parents and target != DIST.resolve():
            abort(404)
        if target.is_dir():
            target = target / "index.html"
        if target.is_file():
            return send_from_directory(DIST, target.relative_to(DIST).as_posix())
        return send_from_directory(DIST, "404.html"), 404

    # An empty database is already crawled by create_app. Otherwise search again when asked or when data is over a day old.
    last = db.get_meta(db_path, "last_crawl_at")
    stale = True
    if last:
        stale = datetime.now(timezone.utc) - datetime.fromisoformat(last) > timedelta(hours=24)
    if not pilot and db.stats(db_path)["total"] > 0 and ("--crawl" in sys.argv or stale):
        app.test_client().post("/api/admin/refresh", headers=auth)
    page = f"{url}/pilote/" if pilot else url
    print(f"\nStageLink is running:  {page}\n(Close this window or press Ctrl+C to stop.)\n")
    if not os.environ.get("STAGELINK_NO_BROWSER"):
        threading.Timer(1.5, lambda: webbrowser.open(page)).start()
    try:
        from waitress import serve
        serve(app, host="127.0.0.1", port=port, threads=6)
    except ImportError:
        app.run(host="127.0.0.1", port=port, debug=False, threaded=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception:
        traceback.print_exc()
        input("\nSomething went wrong (see above). Press Enter to close...")
