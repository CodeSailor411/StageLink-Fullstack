"""Build the static site:  python build.py   ->  dist/  (upload this folder to any static host)

Reads site.json (company details, API URL, domain) and renders src/*.html templates with Jinja2.
Needs only:  pip install jinja2
"""
import datetime
import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).parent
SRC, DIST = ROOT / "src", Path(os.environ.get("STAGELINK_DIST") or ROOT / "dist")

site = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
site["year"] = datetime.date.today().year
site["api_base"] = os.environ.get("STAGELINK_API_BASE", site["api_base"]).rstrip("/")
site["domain"] = site["domain"].rstrip("/")

# (template, output folder, title, description, nav key)
PAGES = [
    ("index.html", "", None, "Find biomedical engineering, biotechnology and audiology internships in Tunisia and abroad.", "home"),
    ("pilot.html", "pilote", "Stages et PFE en Tunisie", "Catalogue documentaire et assistant StageLink.", "pilote"),
    ("tunisia.html", "tunisia", "Internships in Tunisia", "Biomedical internships in Tunisia, filtered by your study programme.", "tunisia"),
    ("international.html", "international", "Internships abroad", "Biomedical internships outside Tunisia, filtered by your study programme.", "international"),
    ("terms.html", "terms", "Terms of use", "Terms of use of the StageLink internship finder.", ""),
    ("privacy.html", "privacy", "Privacy policy", "How StageLink handles personal data.", ""),
    ("legal.html", "legal", "Legal notice", "Publisher, hosting, copyright and credits.", ""),
]

env = Environment(loader=FileSystemLoader(SRC / "pages"), autoescape=select_autoescape(["html"]),
                  trim_blocks=True, lstrip_blocks=True)


def _placeholder(value):
    """Highlight unfilled site.json values on the public pages so they cannot be missed."""
    from markupsafe import Markup, escape
    v = str(value)
    return Markup(f'<span class="placeholder">{escape(v)}</span>') if ("[" in v or "YOUR-DOMAIN" in v) else escape(v)


env.filters["ph"] = _placeholder


def write(rel: str, text: str):
    p = DIST / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def main():
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()

    for tpl, folder, title, desc, nav in PAGES:
        path = f"/{folder}/" if folder else "/"
        html = env.get_template(tpl).render(site=site, title=title, description=desc, nav=nav, path=path)
        write(f"{folder}/index.html" if folder else "index.html", html)
    write("404.html", env.get_template("404.html").render(
        site=site, title="Page not found", description="Page not found.", nav="", path="/404.html"))

    shutil.copytree(SRC / "static", DIST / "static")
    shutil.copytree(SRC / "assets", DIST / "assets")
    shutil.copy(SRC / "assets" / "favicon.ico", DIST / "favicon.ico")

    write("config.js", f"window.STAGELINK_API = {json.dumps(site['api_base'])};\n")
    write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {site['domain']}/sitemap.xml\n")
    urls = "".join(f"<url><loc>{site['domain']}{'/' + f + '/' if f else '/'}</loc></url>" for _, f, *_ in PAGES)
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>'
          f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')

    api = site["api_base"]
    # Security headers for Netlify / Cloudflare Pages (other hosts: copy these into their config).
    write("_headers", f"""/*
  Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' {api}; base-uri 'none'; form-action 'none'; object-src 'none'; frame-ancestors 'none'
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=()
/static/*
  Cache-Control: public, max-age=3600
/assets/*
  Cache-Control: public, max-age=86400
""")

    print(f"built {len(PAGES) + 1} pages into {DIST}")
    todo = [k for k, v in site.items() if isinstance(v, str) and ("[" in v or "YOUR-DOMAIN" in v)]
    if todo:
        print("\nWARNING: still placeholders in site.json (shown on the public legal pages):", ", ".join(todo))
    if urlparse(api).hostname in ("127.0.0.1", "localhost"):
        print("NOTE: api_base points to localhost. Set it to your deployed API URL before publishing.")


if __name__ == "__main__":
    sys.exit(main())
