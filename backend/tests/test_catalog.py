"""Pilot regression tests. Run with unittest without installing third-party packages."""
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import date
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from catalog_web import dispatch, serve_local
from finder import db
from finder.catalog import DATA, Catalog
from finder.classifier import classify
from finder.documents import read_sources
from finder.rag import answer, assistant_status, gemini_json
from finder.source_rules import canonical_url, deadline_from_text, location_country
from live_catalog import LiveCatalog, PublicFetcher, SameOriginRedirect, Source, candidates, parse


class SnapshotDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 7)


class Wire:
    """Exercise the actual request handler with an in-memory HTTP transport."""

    def __init__(self, request):
        self.input = io.BytesIO(request)
        self.output = bytearray()

    def makefile(self, mode, *args):
        if mode != "rb":
            raise ValueError(mode)
        return self.input

    def sendall(self, content):
        self.output.extend(content)


class ReadableResponse:
    def __init__(self, wire):
        self.wire = wire

    def makefile(self, *args):
        return io.BytesIO(self.wire.output)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        clock = patch("finder.catalog.date", SnapshotDate)
        clock.start()
        self.addCleanup(clock.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = str(Path(temp.name) / "stagelink.db")
        self.catalog = Catalog(self.path)
        self.catalog.seed()
        env = patch.dict(os.environ, {"GEMINI_API_KEY": "", "STAGELINK_LIVE": "0",
                                     "STAGELINK_KEY_FILE": str(Path(temp.name) / "unused.dpapi")})
        env.start()
        self.addCleanup(env.stop)

    def collected(self, title="Stage PFE instrumentation et MATLAB"):
        item = {
            "url": "https://example.tn/programme", "title": title, "organization": "Lab école",
            "emails": [], "phones": [], "location": "Sfax", "source": "Catalogue historique",
            "description": title + ". Validation sur banc.", "posted_at": "", "deadline": "",
        }
        db.upsert(self.path, item, classify(title, item["description"], item["url"], [], "tunisia"))

    def test_existing_collector_rows_and_updates_are_searchable(self):
        self.collected()
        self.assertEqual(db.stats(self.path)["total"], 1)
        legacy = db.search(self.path, region="tunisia")
        self.assertEqual(len(legacy), 1)
        found = self.catalog.list_offers({"q": "MATLAB", "city": "Sfax"})
        self.assertEqual(found[0]["id"], str(legacy[0]["id"]))
        self.assertEqual(found[0]["source_url"], "https://example.tn/programme")
        self.assertEqual(found[0]["skills"], ["MATLAB / Simulink"])
        self.assertEqual(self.catalog.list_offers({"skill": "MATLAB / Simulink"})[0]["id"], found[0]["id"])
        self.collected("Stage PFE microfluidique")
        self.assertEqual(self.catalog.list_offers({"q": "microfluidique"})[0]["id"], found[0]["id"])
        self.assertFalse(self.catalog.list_offers({"q": "instrumentation", "city": "Sfax"}))

    def test_preexisting_database_is_backfilled(self):
        path = str(Path(self.path).with_name("old.db"))
        db.init(path)
        offer = {
            "url": "https://example.tn/ancienne", "title": "Stage PFE en imagerie médicale",
            "organization": "Lab école", "emails": [], "phones": [], "location": "Sfax",
            "source": "Archive", "description": "Stage en imagerie biomédicale.", "posted_at": "", "deadline": "",
        }
        db.upsert(path, offer, classify(offer["title"], offer["description"], offer["url"], [], "tunisia"))
        new = Catalog(path)
        self.assertEqual(new.list_offers({"q": "imagerie medicale"})[0]["source_title"], "Archive")

    def test_seed_source_links_and_demo_separation(self):
        reference = read_sources([DATA / "offres-verifiees.json"])
        self.catalog.seed()
        copy = reference[0] | {"id": "old-demo", "demo": True, "application_url": ""}
        self.catalog.import_offers([copy])
        real = self.catalog.list_offers({})
        self.assertEqual(len(real), len(reference))
        self.assertFalse(any(item["demo"] for item in real))
        self.assertEqual(len(self.catalog.list_offers({"country": "TN"})), 12)
        self.assertEqual(len(self.catalog.list_offers({"country": "FR"})), 38)
        self.assertTrue(all(offer["source_url"] for offer in real))
        self.assertEqual(self.catalog.reviews(), [])
        self.assertEqual(db.search(self.path), [])

    def test_document_updates_preserve_ids_and_atomically_refresh_index(self):
        source = read_sources([DATA / "offres-verifiees.json"])[0]
        original = self.catalog.list_offers({"skill": "TensorFlow", "country": "TN"})[0]
        updated = source | {"skills": ["C++", "C#"]}
        self.assertEqual(self.catalog.import_offers([updated]), 1)
        self.assertIn(original["id"], {row["id"] for row in self.catalog.list_offers({"q": "C++"})})
        self.assertEqual(self.catalog.list_offers({"q": "C#"})[0]["id"], original["id"])
        self.assertFalse(self.catalog.list_offers({"skill": "TensorFlow", "country": "TN"}))
        broken = source | {"id": "bad-test", "source_url": "javascript:alert(1)"}
        with self.assertRaises(ValueError):
            self.catalog.import_offers([source | {"id": "new-test"}, broken])
        self.assertEqual(len(self.catalog.list_offers({})), 50)

    def test_markdown_preserves_reference(self):
        self.catalog.import_offers(read_sources([DATA / "modele-import.md"]))
        result = self.catalog.list_offers({"q": "banc pedagogique"})
        self.assertEqual(len(result), 1)
        self.assertIn("modele-import.md", result[0]["source_locator"])

    def test_reviews_hidden_until_approved(self):
        offer = self.catalog.list_offers({"q": "STM32"})[0]
        form = {"offer_id": offer["id"], "author": "Étudiant Test", "year": 2025,
                "missions": "Mesures", "tools": "Banc", "supervision": "Suivi", "advice": "Schéma"}
        result, status = dispatch(self.catalog, "POST", "/api/reviews", body=form)
        self.assertEqual(status, 201)
        self.assertTrue(all(review["author"] != "Étudiant Test" for review in self.catalog.reviews()))
        self.assertTrue(self.catalog.moderate(result["id"], "approved"))
        self.assertEqual(self.catalog.reviews(offer_id=offer["id"])[0]["author"], "Étudiant Test")
        self.assertFalse(self.catalog.moderate(result["id"], "rejected"))

    def test_rag_scope_sources_and_no_match(self):
        result = answer(self.catalog, "Quels PFE en data puis-je trouver à france ?", {})
        self.assertEqual(result["mode"], "synthese")
        self.assertTrue(result["sources"])
        self.assertEqual({source["country"] for source in result["sources"]}, {"France"})
        following = answer(self.catalog, "Et pour les dates ?", {}, result["context"])
        self.assertEqual(following["context"]["country"], "FR")
        target = self.catalog.list_offers({"q": "STM32", "country": "TN"})[0]
        focused = answer(self.catalog, "Combien de mois ?", {"offer_id": target["id"]})
        self.assertIn("6 mois", focused["paragraphs"][0]["text"])
        self.assertEqual(focused["sources"][0]["offerId"], target["id"])
        self.assertEqual(answer(self.catalog, "PFE en astrophysique ?", {})["mode"], "aucune")
        nowhere = answer(self.catalog, "PFE en data au Canada ?", {})
        self.assertEqual(nowhere["sources"], [])
        self.assertIn("Canada", nowhere["paragraphs"][0]["text"])

    def test_orientation_defaults_to_the_selected_domain_and_goal(self):
        profile = {"specialty": "Imagerie médicale", "country": "FR", "kind": "pfe", "priority": "supervision"}
        result, status = dispatch(self.catalog, "POST", "/api/ask", body={
            "question": "Quels projets me recommandes-tu ?", "preferences": profile,
        })
        self.assertEqual(status, 200)
        self.assertEqual(result["context"]["country"], "FR")
        self.assertEqual(result["context"]["kind"], "pfe")
        offers = [self.catalog.get_offer(source["offerId"]) for source in result["sources"]]
        self.assertTrue(offers)
        self.assertEqual({offer["specialty"] for offer in offers}, {"Imagerie médicale"})
        self.assertIn("Encadrement", result["paragraphs"][0]["text"])
        explicit = answer(self.catalog, "Quels PFE en instrumentation biomédicale en Tunisie ?", {},
                          preferences=profile)
        self.assertEqual({source["country"] for source in explicit["sources"]}, {"Tunisie"})
        local = answer(self.catalog, "Des offres en imagerie à Orsay ?", {},
                       preferences={**profile, "country": "TN"})
        self.assertEqual({source["city"] for source in local["sources"]}, {"Orsay"})

    def test_gemini_receives_only_supported_orientation_context(self):
        returned = io.BytesIO(json.dumps({
            "candidates": [{"content": {"parts": [{"text": json.dumps({
                "paragraphs": [{"text": "Une offre sourcée correspond.", "sources": ["S1"]}],
            })}]}}],
        }).encode())
        profile = {"specialty": "Imagerie médicale", "country": "TN", "kind": "pfe",
                   "priority": "learning", "identity": "test-only-field"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fixture-secret"}), patch(
            "finder.rag.urlopen", return_value=returned
        ) as provider:
            result = answer(self.catalog, "Quels PFE en imagerie en France ?", {}, preferences=profile)
        self.assertEqual(result["mode"], "rag")
        request = json.loads(provider.call_args.args[0].data)
        context = json.loads(request["contents"][0]["parts"][0]["text"])
        self.assertEqual(context["preferences"], {
            "domaine": "Imagerie médicale", "priorité": "Compétences et outils", "pays": "France", "type": "PFE",
        })
        self.assertNotIn("test-only-field", json.dumps(context))

    def test_expired_sources_stay_in_catalog_and_leave_general_rag(self):
        source = read_sources([DATA / "offres-verifiees.json"])[0]
        self.catalog.import_offers([source | {"id": "banc-archive", "title": "Banc archiveunique",
                                              "published": "2020-01-01", "deadline": "2020-01-31"}])
        self.assertFalse(self.catalog.list_offers({"q": "archiveunique"}))
        self.assertTrue(self.catalog.list_offers({"q": "archiveunique", "availability": "all"})[0]["expired"])
        self.assertEqual(answer(self.catalog, "archiveunique", {})["mode"], "aucune")

    def test_gemini_contract_and_invalid_citation_fallback(self):
        def payload(citation):
            return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{
                "text": json.dumps({"paragraphs": [{"text": "Le sujet utilise STM32.", "sources": [citation]}]}),
            }]}}]}).encode())
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fixture-secret", "STAGELINK_GEMINI_MODEL": "gemini-test"}):
            with patch("finder.rag.urlopen", return_value=payload("S1")) as provider:
                result = answer(self.catalog, "Quel PFE utilise STM32 ?", {})
                self.assertEqual(result["mode"], "rag")
                request = provider.call_args.args[0]
                request_body = json.loads(request.data)
                self.assertEqual(request.full_url,
                                 "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent")
                self.assertEqual({key.lower(): value for key, value in request.header_items()}["x-goog-api-key"],
                                 "fixture-secret")
                self.assertNotIn("fixture-secret", request.full_url)
                self.assertNotIn("fixture-secret", json.dumps(result))
                self.assertEqual(request_body["generationConfig"]["responseMimeType"], "application/json")
            with patch("finder.rag.urlopen", return_value=payload("S99")), self.assertLogs(level="WARNING"):
                self.assertEqual(answer(self.catalog, "Quel PFE utilise STM32 ?", {})["mode"], "synthese")
            err = HTTPError("https://generativelanguage.googleapis.com", 429, "quota", {}, None)
            with patch("finder.rag.urlopen", side_effect=err), self.assertLogs(level="WARNING"):
                failed = answer(self.catalog, "Quel PFE utilise STM32 ?", {})
                self.assertEqual((failed["mode"], failed["fallback"]), ("synthese", "quota"))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fixture-secret"}):
            tags = io.BytesIO(b'{"supportedGenerationMethods":["generateContent"]}')
            with patch("finder.rag.urlopen", return_value=tags):
                self.assertEqual(assistant_status(check=True)["state"], "ready")
            self.assertEqual(assistant_status()["state"], "configured")

    def test_gemini_retries_one_transient_transport_failure(self):
        response = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"ok": true}'}]}}]}
        with patch("finder.rag.gemini_request", side_effect=[TimeoutError(), response]) as request:
            self.assertEqual(gemini_json("fixture", "gemini-test", "system", {}, {}, max_tokens=100), {"ok": True})
            self.assertEqual(request.call_count, 2)

    def test_live_search_ingests_new_source_and_reuses_cooldown(self):
        source = Source("SFBI", "FR", "https://repo.example/emplois/offres-en-cours",
                        r"/emplois/offre/[^/]+$", internships=True)
        detail = "https://repo.example/emplois/offre/stage-unique"
        listing = """<table><tr>
          <td><a href="/emplois/offre/stage-unique?utm_source=mail">Stage PFE en optique biomédicale</a></td>
          <td>Bac+5</td><td>Stage M2</td><td>Stage</td><td>6 mois</td><td>Institut Test</td>
          <td>Orsay, France</td><td>4 janvier 2027</td><td>15 janvier 2099</td><td>7 décembre 2026</td>
        </tr><tr>
          <td><a href="/emplois/offre/cdi-biomedical">Ingénieur biomédical</a></td>
          <td>Bac+5</td><td>Ingénieur</td><td>CDI</td><td></td><td>Institut Test</td>
          <td>Paris</td><td></td><td></td><td>7 décembre 2026</td>
        </tr></table>"""
        self.assertEqual([value[0] for value in candidates(source, parse(listing), "optique")], [detail])
        gate, reads = threading.Event(), []
        poster = """<main><h1>Stage PFE en optique biomédicale</h1><p>
            Étudier l’optique biomédicale et la mesure de signaux. Le travail porte sur la
            calibration d’un instrument et un jeu de données test pour la validation.
            </p></main>"""

        class FixtureFetcher:
            def __init__(self, _):
                pass

            def get(self, url):
                reads.append(url)
                if url == source.index:
                    return listing
                if url == detail and gate.wait(2):
                    return poster
                raise OSError("Une source inattendue a été sollicitée.")

        live = LiveCatalog(self.path, sources=[source], factory=FixtureFetcher)
        self.addCleanup(live.pool.shutdown)
        self.addCleanup(gate.set)
        first, status = dispatch(self.catalog, "GET", "/api/catalog",
                                 query={"country": "FR", "q": "optique", "live": "1"}, live=live)
        self.assertEqual(status, 200)
        self.assertTrue(first["live"]["running"])
        gate.set()
        live.wait_for_index("FR", seconds=2)
        recent, _ = dispatch(self.catalog, "GET", "/api/catalog",
                             query={"country": "FR", "q": "optique", "live": "1"}, live=live)
        self.assertEqual(recent["live"]["added"], 1)
        row = next(offer for offer in recent["offers"] if offer["source_url"] == detail)
        self.assertEqual(row["organization"], "Institut Test")
        self.assertEqual(row["deadline"], "2099-01-15")
        result, _ = dispatch(self.catalog, "POST", "/api/ask",
                             body={"question": "PFE optique biomédicale à Orsay ?", "live": True}, live=live)
        self.assertIn(detail, {value["url"] for value in result["sources"]})
        self.assertEqual(reads, [source.index, detail])

    def test_live_transport_obeys_robots_and_refuses_external_redirects(self):
        source = Source("Test", "FR", "https://repo.example/stage", r"/stage")

        def fetch(request, timeout):
            body = "User-agent: *\nDisallow: /private/\n" if request.full_url.endswith("robots.txt") else "stage"
            response = io.BytesIO(body.encode())
            response.headers = Message()
            response.headers["Content-Type"] = "text/plain; charset=utf-8"
            return response

        with patch("live_catalog.build_opener") as opener, patch("live_catalog.time.sleep"):
            opener.return_value.open.side_effect = fetch
            transport = PublicFetcher(source)
            self.assertEqual(transport.get(source.index), "stage")
            with self.assertRaises(PermissionError):
                transport.get("https://repo.example/private/details")
            self.assertEqual(opener.return_value.open.call_count, 2)
        with self.assertRaises(URLError):
            SameOriginRedirect().redirect_request(Request(source.index), None, 302, "", {},
                                                  "https://different.example/stage")

    def test_manual_refresh_indexes_exactly_one_new_matching_offer_per_click(self):
        source = Source("Test", "FR", "https://repo.example/stages", r"/stage/[a-z]+$", internships=True)
        pages = {source.index: "".join(f'<a href="/stage/{name}">Stage en imagerie médicale</a>'
                                      for name in ("a", "b", "c"))}
        for name, tool in (("a", "MATLAB"), ("b", "Python"), ("c", "Python")):
            pages[f"https://repo.example/stage/{name}"] = (
                "<h1>Stage en imagerie médicale</h1><p>Analyse de signaux et d'images médicales, "
                f"programmation {tool}, application aux mesures expérimentales et validation.</p>"
            )

        class Fetcher:
            def __init__(self, _):
                pass

            def get(self, url):
                return pages[url]

        live = LiveCatalog(self.path, sources=[source], factory=Fetcher)
        self.addCleanup(live.pool.shutdown)
        for total, identifier in enumerate(("b", "c", ""), 1):
            _, status = dispatch(self.catalog, "POST", "/api/live/refresh",
                                 body={"country": "FR", "skill": "Python"}, live=live)
            self.assertEqual(status, 202)
            with live.lock:
                self.assertTrue(live.lock.wait_for(lambda: live.manual["phase"] != "running", timeout=2))
            self.assertEqual(live.manual["phase"], "added" if identifier else "empty")
            if identifier:
                offer = self.catalog.get_offer(live.manual["offerId"])
                self.assertEqual(offer["source_url"], f"https://repo.example/stage/{identifier}")
                self.assertIn("Python", offer["skills"])
            self.assertEqual(db.stats(self.path)["total"], min(total, 2))

    def test_periodic_crawl_runs_without_catalogue_requests(self):
        source = Source("Timer", "FR", "https://repo.example/stages", r"/stage/")
        seen, second = [], threading.Event()

        class Fetcher:
            def __init__(self, _):
                pass

            def get(self, url):
                seen.append(url)
                if len(seen) == 2:
                    second.set()
                return ""

        live = LiveCatalog(self.path, sources=[source], factory=Fetcher, cooldown=0)
        self.addCleanup(live.pool.shutdown)
        self.addCleanup(live.close)
        live.start_periodic(interval=.05)
        self.assertTrue(second.wait(2))
        self.assertTrue(live.status()["nextRunAt"])
        self.assertEqual(seen[:2], [source.index, source.index])

    def test_crawler_dedup_dates_and_foreign_country(self):
        self.assertEqual(canonical_url("https://example.fr/post?id=42&utm_campaign=mail#x"),
                         "https://example.fr/post?id=42")
        self.assertEqual(deadline_from_text("Date limite pour postuler : 17 décembre 2026"), "2026-12-17")
        self.assertEqual(deadline_from_text("Apply by 21 December 2026"), "2026-12-21")
        self.assertEqual(location_country("Lausanne (Suisse)"), "CH")
        self.assertEqual(location_country("Tunis, Tunisia"), "TN")

    def test_pagination_counts_all_matches(self):
        first, total = self.catalog.page({"country": "FR"}, 1, 24)
        second, same_total = self.catalog.page({"country": "FR"}, 2, 24)
        self.assertEqual((len(first), len(second), total, same_total), (24, 14, 38, 38))
        self.assertFalse({row["id"] for row in first} & {row["id"] for row in second})

    def test_http_handler_static_and_catalog_routes(self):
        with patch("catalog_web.ThreadingHTTPServer") as server, patch("builtins.print"):
            serve_local(self.catalog, 8000)
        handler = server.call_args.args[1]

        def request(path, method="GET", payload=b"", origin=""):
            headers = ("Host: 127.0.0.1:8000\r\nConnection: close\r\n" +
                       f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n")
            if origin:
                headers += f"Origin: {origin}\r\n"
            message = f"{method} {path} HTTP/1.1\r\n{headers}\r\n".encode() + payload
            wire = Wire(message)
            with patch("catalog_web.BaseHTTPRequestHandler.log_message"):
                handler(wire, ("127.0.0.1", 55555), None)
            response = http.client.HTTPResponse(ReadableResponse(wire))
            response.begin()
            return response.status, response.read(), response.headers

        for path in ("/pilote/", "/static/pilot.css", "/static/pilot.js", "/static/orientation.js",
                     "/assets/stagelink-emblem-128.png", "/config.js"):
            status, content, headers = request(path)
            self.assertEqual(status, 200)
            self.assertTrue(content)
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        status, content, _ = request("/api/catalog?country=TN&skill=STM32&kind=pfe")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(content)["total"], 1)
        status, _, _ = request("/api/ask", "POST", b'{"question":"PFE avec STM32 ?"}')
        self.assertEqual(status, 200)
        status, _, _ = request("/api/ask", "POST", b'{"question":"PFE ?"}', "https://other.example")
        self.assertEqual(status, 403)
