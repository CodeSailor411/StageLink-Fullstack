"""Offline end-to-end tests: fake fetcher serves fixture pages -> pipeline -> DB -> filters.

Run:  python tests/test_offline.py   (or pytest)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests  # noqa: E402

from finder import db, pipeline  # noqa: E402
from finder.extract import extract_emails, extract_phones  # noqa: E402
from finder.fetch import Fetcher, check_public_url  # noqa: E402

TN_LIST = """<html><body>
<nav><a href="/stages">Offres de stage</a></nav>
<ul>
 <li><a href="/offre/1">Stage PFE Génie Biomédical – maintenance des équipements médicaux</a></li>
 <li><a href="/offre/2">Stage d'été imagerie médicale (IRM) – Licence</a></li>
 <li><a href="/offre/3">Ingénieur développement senior CDI</a></li>
 <li><a href="/offre/4">Stage PFE systèmes embarqués STM32 – Sfax</a></li>
 <li><a href="/offre/5">Stage PFE marketing digital – Tunis</a></li>
 <li><a href="/offre/6">Technicien biomédical CDI – maintenance</a></li>
</ul></body></html>"""

TN_1 = """<html><head><title>x</title>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting",
"title":"Stage PFE Génie Biomédical","hiringOrganization":{"@type":"Organization","name":"MediTech Tunisie (exemple)"},
"jobLocation":{"address":{"addressLocality":"Sfax","addressCountry":"TN"}},
"datePosted":"2026-11-10","validThrough":"2027-01-15",
"description":"<p>Stage PFE master génie biomédical : instrumentation biomédicale, maintenance des dispositifs médicaux. Stage de 6 mois.</p>"}
</script></head><body><main><h1>Stage PFE Génie Biomédical</h1>
<p>Contact : rh [at] meditech-exemple [dot] tn — Tél : +216 71 123 456</p></main></body></html>"""

TN_2 = """<html><body><main><h1>Stage d'été imagerie médicale (IRM) – Licence</h1>
<p>Entreprise : ImagiMed Sousse</p>
<p>Stage d'été pour étudiants en licence, imagerie médicale, IRM et scanner. Ce stage dure 1 mois.</p>
<p>Envoyez votre CV : <a href="mailto:stages@imagimed-exemple.tn">stages@imagimed-exemple.tn</a> ou appelez le 73 456 789.</p>
</main><footer>contact@jobboard-exemple.tn</footer></body></html>"""

TN_3 = """<html><body><main><h1>Ingénieur développement senior CDI</h1><p>Développeur web, 5 ans d'expérience.</p></main></body></html>"""

TN_4 = """<html><body><main><h1>Stage PFE systèmes embarqués STM32 – Sfax</h1>
<p>Entreprise : EmbeddedTN</p>
<p>Stage PFE : développement firmware sur microcontrôleur STM32, FPGA et VHDL. Candidatures : jobs@embeddedtn-exemple.tn</p>
</main></body></html>"""

TN_5 = """<html><body><main><h1>Stage PFE marketing digital – Tunis</h1>
<p>Entreprise : AgenceX</p><p>Stage PFE : community management et réseaux sociaux.</p></main></body></html>"""

TN_6 = """<html><body><main><h1>Technicien biomédical CDI – maintenance</h1>
<p>Entreprise : ClinicCare</p><p>Poste en CDI : maintenance des dispositifs médicaux.</p></main></body></html>"""

PAT_LIST = """<html><body><a href="/offres/77/stage-ete-genie-biomedical/?source=search">Voir</a><a href="/about">About</a></body></html>"""
PAT_77 = """<html><body><main><h1>Stage d'été génie biomédical</h1><p>Entreprise : BioPat</p>
<p>Stage d'été en licence génie biomédical. Contact : contact@biopat-exemple.tn</p></main></body></html>"""

INTL_LIST = """<html><body><a href="https://intl.example.org/jobs/9">Biomedical Engineering Internship – Summer 2027</a></body></html>"""
INTL_9 = """<html><head><script type="application/ld+json">{"@type":"JobPosting","title":"Biomedical Engineering Internship – Summer 2027",
"hiringOrganization":{"name":"Example Medical GmbH"},"jobLocation":{"address":{"addressLocality":"Berlin","addressCountry":"DE"}},
"description":"Summer internship for master students in medical imaging and biomedical signal processing (EEG). Intern will support our research lab. Internship duration 3 months."}</script></head>
<body><main><h1>Biomedical Engineering Internship – Summer 2027</h1>
<p>Apply: <a href="mailto:careers@example-medical.de">careers@example-medical.de</a> / +49 30 1234 5678</p></main></body></html>"""

PAGES = {
    "https://tn.example.org/list": TN_LIST,
    "https://tn.example.org/offre/1": TN_1,
    "https://tn.example.org/offre/2": TN_2,
    "https://tn.example.org/offre/3": TN_3,
    "https://tn.example.org/offre/4": TN_4,
    "https://tn.example.org/offre/5": TN_5,
    "https://tn.example.org/offre/6": TN_6,
    "https://pat.example.org/list": PAT_LIST,
    "https://pat.example.org/offres/77/stage-ete-genie-biomedical/": PAT_77,
    "https://intl.example.org/list": INTL_LIST,
    "https://intl.example.org/jobs/9": INTL_9,
}


class FakeFetcher:
    def get(self, url, render=False, **kw):
        return PAGES.get(url, "").encode("utf-8") or None

    def close(self):
        pass


CFG = {
    "settings": {},
    "sources": [
        {"name": "TN board", "region": "tunisia", "aggregator": True, "urls": ["https://tn.example.org/list"]},
        {"name": "Pattern board", "region": "tunisia", "aggregator": True, "urls": ["https://pat.example.org/list"],
         "link_pattern": r"/offres/\d+/"},
        {"name": "Intl board", "region": "international", "urls": ["https://intl.example.org/list"]},
    ],
}

ORG_MEDITECH, ORG_IMAGI, ORG_EMB, ORG_BIOPAT = "MediTech Tunisie (exemple)", "ImagiMed Sousse", "EmbeddedTN", "BioPat"


def build_db():
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    stats = pipeline.run(CFG, path, fetcher=FakeFetcher())
    return path, stats


def test_extractors():
    assert extract_emails("write to a [at] b [dot] tn or logo@2x.png") == ["a@b.tn"]
    assert extract_phones("Tel +216 71 123 456, mob 98 765 432, fax 12 34 56 78 90") == ["+216 71 123 456", "98 765 432"]


def test_pipeline_filters_and_diagnostics():
    path, stats = build_db()
    tn = stats["TN board"]
    assert tn["kept"] == 3 and tn["listing_pages"] == 1 and tn["links"] == 5, tn   # offre/3 is not a candidate link
    assert tn["skipped_not_relevant"] == 1          # marketing internship
    assert tn["skipped_not_internship"] == 1        # biomedical CDI job
    assert stats["Pattern board"]["kept"] == 1 and stats["Pattern board"]["links"] == 1   # link_pattern: short text, ?query dropped
    assert stats["Intl board"]["kept"] == 1

    tn_rows = db.search(path, region="tunisia")
    assert {p["organization"] for p in tn_rows} == {ORG_MEDITECH, ORG_IMAGI, ORG_EMB, ORG_BIOPAT}
    p1 = next(p for p in tn_rows if p["organization"] == ORG_MEDITECH)
    assert p1["emails"] == ["rh@meditech-exemple.tn"] and p1["phones"] == ["+216 71 123 456"]
    assert p1["location"] == "Sfax, TN"
    p2 = next(p for p in tn_rows if p["organization"] == ORG_IMAGI)
    assert p2["emails"] == ["stages@imagimed-exemple.tn"]       # footer address of the job board dropped
    assert "73 456 789" in p2["phones"]
    assert next(p for p in tn_rows if p["organization"] == ORG_BIOPAT)["url"].endswith("/stage-ete-genie-biomedical/")

    intl = db.search(path, region="international")
    assert len(intl) == 1 and intl[0]["organization"] == "Example Medical GmbH"
    assert intl[0]["emails"] == ["careers@example-medical.de"]


def test_filters():
    path, _ = build_db()
    orgs = lambda **kw: {p["organization"] for p in db.search(path, **kw)}
    assert orgs(region="tunisia", level="master", strict_level=True) == {ORG_MEDITECH, ORG_EMB}
    assert orgs(region="tunisia", level="licence", track="lic-gbm.imaging") == {ORG_IMAGI}
    assert orgs(region="tunisia", track="lic-gbm.instrumentation") == {ORG_MEDITECH}
    assert orgs(region="tunisia", track="lic-gbm.embedded") == {ORG_EMB}      # related field, no biomedical keyword
    assert orgs(region="tunisia", core_only=True) == {ORG_MEDITECH, ORG_IMAGI, ORG_BIOPAT}
    assert db.search(path, region="international", track="mr.biophysics")     # EEG -> biophysics & signals
    assert db.search(path, region="international", track="mr.imaging")
    assert not db.search(path, region="tunisia", program="lic-audio")
    assert orgs(region="tunisia", q="imagerie") == {ORG_IMAGI}
    emb = db.search(path, region="tunisia", track="lic-gbm.embedded")[0]
    assert emb["score"] == 0 and emb["emails"] == ["jobs@embeddedtn-exemple.tn"]


def test_stats_and_meta():
    path, _ = build_db()
    s = db.stats(path)
    assert (s["total"], s["tunisia"], s["international"], s["core"]) == (5, 4, 1, 4) and s["last_crawl_at"]


def test_robots_handling():
    class Resp:
        def __init__(self, status=200, text=""):
            self.status_code, self.text = status, text

    class Session:
        headers = {"User-Agent": "t"}

        def __init__(self, resp):
            self.resp = resp

        def get(self, url, timeout=None, **kw):
            if isinstance(self.resp, Exception):
                raise self.resp
            return self.resp

    f = Fetcher(delay=0); f.session = Session(Resp(404))               # no robots.txt: allowed
    assert f.allowed("https://a.example/jobs/?x=1") and not f.stats["robots_blocked"]

    f = Fetcher(delay=0); f.session = Session(Resp(200, "User-agent: *\nDisallow: /jobs/?"))
    assert not f.allowed("https://a.example/jobs/?x=1") and f.allowed("https://a.example/categories/1/")
    assert f.stats["robots_blocked"] == 1 and f.blocked == ["https://a.example/jobs/?x=1"]

    f = Fetcher(delay=0); f.session = Session(requests.ConnectionError("down"))   # unreachable: skip, but say so
    assert not f.allowed("https://a.example/x") and f.stats["robots_unreachable"] == 1


def test_public_url_check():
    for bad in ("http://127.0.0.1/", "http://169.254.169.254/latest", "http://10.0.0.5/x", "http://[::1]/",
                "ftp://example.com/", "file:///etc/passwd"):
        try:
            check_public_url(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} should be refused")
    assert check_public_url("http://8.8.8.8/") is None


def test_ingest_url_and_explain():
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    r = pipeline.ingest_url("https://tn.example.org/offre/3", path, region="tunisia", fetcher=FakeFetcher(),
                            check_public=False)
    assert r["is_internship"] is False and r["region"] == "tunisia"
    assert db.search(path, region="tunisia", q="Ingénieur développement")      # stored although filters would drop it
    try:
        pipeline.ingest_url("https://tn.example.org/missing", path, fetcher=FakeFetcher(), check_public=False)
        raise AssertionError("should fail")
    except ValueError as e:
        assert "could not be fetched" in str(e)

    ex = pipeline.explain
    assert "robots.txt could not be downloaded" in ex({"fetch_robots_unreachable": 1})[0]
    assert "disallowed" in ex({"fetch_robots_blocked": 2})[0]
    assert "could not be loaded" in ex({})[0]
    assert "link_pattern" in ex({"listing_pages": 1})[0]
    assert "none was kept" in ex({"listing_pages": 1, "links": 5, "pages": 5, "kept": 0,
                                  "skipped_not_internship": 1, "skipped_not_relevant": 4})[0]
    assert ex({"listing_pages": 1, "links": 5, "pages": 5, "kept": 2}) == []


ALL = [test_extractors, test_pipeline_filters_and_diagnostics, test_filters, test_stats_and_meta,
       test_robots_handling, test_public_url_check, test_ingest_url_and_explain]

if __name__ == "__main__":
    for t in ALL:
        t()
    print("all offline tests passed")


def test_failure_reason_is_reported(tmp_path):
    from finder.fetch import Fetcher
    f = Fetcher(user_agent="t", delay=0, timeout=2, respect_robots=True)
    cfg = {"settings": {"delay_seconds": 0}, "sources": [{"name": "Dead", "urls": ["http://127.0.0.1:9/jobs"], "region": "tunisia"}]}
    res = pipeline.run(cfg, str(tmp_path / "d.db"), fetcher=f)
    assert res["Dead"]["kept"] == 0 and res["Dead"]["sample_errors"]
    text = " ".join(pipeline.explain(res["Dead"]))
    assert "First problem seen" in text and "127.0.0.1" in text


def test_json_api_source(tmp_path):
    import json
    feed = {"data": [
        {"slug": "a", "company_name": "MedTech GmbH", "title": "Biomedical Engineering Internship", "remote": False,
         "url": "https://x.example/job/a", "tags": ["internship"], "location": "Berlin",
         "description": "<p>Internship in medical device software. Contact hr@medtech.de</p>", "created_at": 1700000000},
        {"slug": "b", "company_name": "Shop", "title": "Sales Intern", "url": "https://x.example/job/b",
         "description": "<p>sell shoes</p>", "location": "Bonn"}]}

    class F:
        stats = {}
        errors = []
        def get(self, url, render=False, **kw):
            return json.dumps(feed) if "page=1" in url else json.dumps({"data": []})
        def _err(self, t): self.errors.append(t)
        def close(self): pass
    cfg = {"settings": {}, "sources": [{"name": "Feed", "type": "json_api", "region": "international", "aggregator": True,
                                        "urls": ["https://x.example/api?page={page}"], "max_pages": 3}]}
    res = pipeline.run(cfg, str(tmp_path / "j.db"), fetcher=F())
    assert res["Feed"]["kept"] == 1 and res["Feed"]["pages"] == 2
    rows = db.search(str(tmp_path / "j.db"), region="international")
    assert rows[0]["organization"] == "MedTech GmbH" and rows[0]["emails"] == ["hr@medtech.de"]


def test_json_content_type_is_accepted_only_for_json_sources():
    class R:
        headers = {"Content-Type": "application/json"}
        content = b"{}"
        def raise_for_status(self): pass
    f = Fetcher(user_agent="t", delay=0, timeout=2, respect_robots=False)
    f._request = lambda url, public_only=False: R()
    assert f.get("https://x.example/api") is None
    assert f.get("https://x.example/api", accept_json=True) == b"{}"


def test_skills_detected_filtered_and_migrated(tmp_path):
    import sqlite3
    from finder.classifier import classify, detect_skills
    assert set(detect_skills("Stage PFE: développement Python, MATLAB et STM32; norme ISO 13485")) >= {
        "python", "matlab", "microcontrollers", "regulation"}
    assert detect_skills("Stage marketing digital") == []
    path = str(tmp_path / "s.db")
    db.init(path)
    post = {"url": "https://x.example/1", "title": "Stage PFE génie biomédical", "organization": "MedCo", "emails": [],
            "phones": [], "location": "Tunis", "source": "t", "description": "Traitement du signal ECG avec Python.",
            "posted_at": "", "deadline": ""}
    db.upsert(path, post, classify(post["title"], post["description"], post["url"], [], "tunisia"))
    assert [r["url"] for r in db.search(path, skills=["python"])] == [post["url"]]
    assert db.search(path, skills=["fpga"]) == []
    assert [r["url"] for r in db.search(path, skills=["fpga", "signal"])] == [post["url"]]
    assert db.search(path)[0]["skills"] == ["python", "signal"]
    # a database from before skills existed gets the column and is back-filled
    old = str(tmp_path / "old.db")
    con = sqlite3.connect(old)
    con.executescript("CREATE TABLE postings(id INTEGER PRIMARY KEY, url TEXT UNIQUE, title TEXT, organization TEXT, snippet TEXT, "
                      "emails TEXT, phones TEXT, region TEXT, levels TEXT, programs TEXT, tracks TEXT, score INTEGER, scraped_at TEXT, "
                      "location TEXT, source TEXT, posted_at TEXT, deadline TEXT);"
                      "INSERT INTO postings(url,title,snippet,region,levels,emails,phones,programs,tracks,score,scraped_at) "
                      "VALUES('u','Stage Python','Python et MATLAB','tunisia',',any,','','','','',1,'')")
    con.commit(); con.close()
    db.init(old)
    assert db.search(old, skills=["matlab"])[0]["url"] == "u"
