"""API tests (offline). Run:  python tests/test_api.py   (or pytest)"""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import test_offline as T  # noqa: E402
from app import create_app  # noqa: E402
from finder import db  # noqa: E402

FRONT = "https://stagelink.example"


def make_client(token="s3cret", rate_limit=1000):
    path, _ = T.build_db()
    app = create_app(db_path=path, admin_token=token, origins=FRONT, rate_limit=rate_limit, crawl_on_empty=False)
    return app.test_client(), path


def test_public_endpoints_and_cors():
    c, _ = make_client()
    assert c.get("/api/health").get_json() == {"ok": True}
    tax = c.get("/api/taxonomy").get_json()
    assert {l["id"] for l in tax["levels"]} == {"licence", "prep", "master"}

    r = c.get("/api/postings?region=tunisia", headers={"Origin": FRONT})
    assert r.status_code == 200 and len(r.get_json()) == 4
    assert r.headers["Access-Control-Allow-Origin"] == FRONT
    r = c.get("/api/postings?region=tunisia", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in r.headers          # other sites cannot read it from a browser

    assert c.get("/api/postings?region=mars").status_code == 400
    assert c.get("/api/postings?limit=abc").status_code == 400
    assert len(c.get("/api/postings?limit=1").get_json()) == 1
    assert c.get("/api/postings?region=international&track=mr.biophysics").get_json()
    assert c.get("/").status_code == 404                            # API only: no HTML here


def test_admin_protected():
    c, _ = make_client()
    assert c.post("/api/admin/refresh").status_code == 401
    assert c.post("/api/admin/refresh", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/api/admin/status").status_code == 401
    ok = c.get("/api/admin/status", headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200 and ok.get_json()["running"] is False
    c2, _ = make_client(token="")                                   # no token configured -> disabled, not open
    assert c2.post("/api/admin/refresh").status_code == 503


def test_rate_limit():
    c, _ = make_client(rate_limit=3)
    codes = [c.get("/api/health").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_csv_formula_injection_neutralised():
    c, path = make_client()
    from finder.classifier import Classification
    db.upsert(path, {"url": "https://x.example/1", "title": "=HYPERLINK(\"http://evil\")", "organization": "+cmd",
                     "emails": [], "phones": [], "location": "", "source": "s", "description": "stage biomedical",
                     "posted_at": "", "deadline": ""}, Classification(True, 1, ["any"], [], [], "tunisia"))
    body = c.get("/api/export.csv?region=tunisia").get_data(as_text=True)
    assert "'=HYPERLINK" in body and "'+cmd" in body


def test_stats_core_only_and_manual_add():
    c, _ = make_client()
    s = c.get("/api/stats").get_json()
    assert (s["total"], s["tunisia"], s["international"], s["core"]) == (5, 4, 1, 4) and s["last_crawl_at"]
    assert len(c.get("/api/postings?region=tunisia&core_only=1").get_json()) == 3

    H = {"Authorization": "Bearer s3cret"}
    assert c.post("/api/admin/add", json={"url": "https://x.example/1"}).status_code == 401
    assert c.post("/api/admin/add", json={}, headers=H).status_code == 400
    assert c.post("/api/admin/add", json={"url": "https://x.example/1", "region": "mars"}, headers=H).status_code == 400
    r = c.post("/api/admin/add", json={"url": "http://127.0.0.1:1/x"}, headers=H)       # SSRF attempt
    assert r.status_code == 422 and "private or local" in r.get_json()["error"]
    r = c.post("/api/admin/add", json={"url": "http://169.254.169.254/latest/meta-data"}, headers=H)
    assert r.status_code == 422
    import finder.pipeline as P
    orig = P.ingest_url
    P.ingest_url = lambda *a, **k: {"title": "ok"}
    try:
        r = c.post("/api/admin/add", json={"url": "https://x.example/1"}, headers=H)
        assert r.status_code == 201 and r.get_json() == {"title": "ok"}
    finally:
        P.ingest_url = orig


def test_first_crawl_starts_when_database_is_empty():
    d = tempfile.mkdtemp()
    src = os.path.join(d, "s.yaml")
    open(src, "w").write("settings: {}\nsources: []\n")
    app = create_app(db_path=os.path.join(d, "e.db"), admin_token="t", origins=FRONT, sources_path=src,
                     crawl_on_empty=True)
    c = app.test_client()
    for _ in range(50):
        if not c.get("/api/admin/status", headers={"Authorization": "Bearer t"}).get_json()["running"]:
            break
        time.sleep(0.1)
    s = c.get("/api/stats").get_json()
    assert s["total"] == 0 and s["last_crawl_at"]          # the crawl ran by itself and recorded when


if __name__ == "__main__":
    test_public_endpoints_and_cors()
    test_admin_protected()
    test_rate_limit()
    test_csv_formula_injection_neutralised()
    test_stats_core_only_and_manual_add()
    test_first_crawl_starts_when_database_is_empty()
    print("all API tests passed")


def test_skills_in_taxonomy_and_filter(tmp_path):
    from finder.classifier import classify
    app = create_app(db_path=str(tmp_path / "k.db"), crawl_on_empty=False)
    c = app.test_client()
    ids = {s["id"] for s in c.get("/api/taxonomy").get_json()["skills"]}
    assert {"python", "matlab"} <= ids
    post = {"url": "https://x.example/1", "title": "Stage PFE biomédical", "organization": "MedCo", "emails": [], "phones": [],
            "location": "", "source": "t", "description": "MATLAB", "posted_at": "", "deadline": ""}
    db.upsert(str(tmp_path / "k.db"), post, classify(post["title"], post["description"], post["url"], [], "tunisia"))
    assert len(c.get("/api/postings?skills=matlab").get_json()) == 1
    assert c.get("/api/postings?skills=python").get_json() == []
    assert len(c.get("/api/postings?skills=bogus,matlab").get_json()) == 1   # unknown ids ignored
