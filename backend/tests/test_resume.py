"""Verify the CV path without sending any document to an external provider."""
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from catalog_web import RESUME_PDF, RESUME_PROFILE, dispatch
from finder.catalog import Catalog
from finder.rag import conditions
from finder.resume import MAX_PDF_BYTES


TEXT = "Biomedical engineering student. Medical imaging project using Python, IRM and OpenCV."


class SnapshotDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 7)


def sample_pdf(text):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 15 200 Td ({text}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


class ResumeTests(unittest.TestCase):
    def setUp(self):
        clock = patch("finder.catalog.date", SnapshotDate)
        clock.start()
        self.addCleanup(clock.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.catalog = Catalog(Path(folder.name) / "cv.db")
        self.catalog.seed()

    @unittest.skipUnless(find_spec("pypdf"), "Le lecteur PDF optionnel est absent")
    def test_extracts_real_pdf_and_explains_image_only_document(self):
        response, status = dispatch(self.catalog, "POST", RESUME_PDF, body=sample_pdf(TEXT))
        self.assertEqual(status, 200)
        self.assertEqual(response["text"], TEXT)
        response, status = dispatch(self.catalog, "POST", RESUME_PDF, body=sample_pdf(""))
        self.assertEqual(status, 400)
        self.assertIn("scanné", response["error"])

    def test_rejects_invalid_and_oversized_upload(self):
        self.assertEqual(dispatch(self.catalog, "POST", RESUME_PDF, body=b"fake")[1], 400)
        self.assertEqual(dispatch(self.catalog, "POST", RESUME_PDF, body=b"x" * (MAX_PDF_BYTES + 1))[1], 413)

    @patch("finder.resume.gemini_config", return_value=("test-key", "gemini-test"))
    @patch("finder.rag.gemini_request")
    def test_proposal_sent_to_gemini_matches_catalogue_and_only_saves_filters(self, request, _config):
        request.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps({
            "specialty": "Imagerie médicale", "skills": ["Python"],
        })}]}}]}
        profile = {"country": "FR"}
        response, status = dispatch(self.catalog, "POST", RESUME_PROFILE, body={
            "text": TEXT + " student@example.com +33 6 01 02 03 04", "preferences": profile,
        })
        self.assertEqual((status, response["mode"]), (200, "gemini"))
        self.assertEqual(response["specialty"], "Imagerie médicale")
        context = request.call_args.args[2]["contents"][0]["parts"][0]["text"]
        self.assertNotIn("student@example.com", context)
        self.assertNotIn("01 02 03 04", context)
        self.assertIn(TEXT, context)
        self.assertNotIn(TEXT, json.dumps(response))
        self.assertGreater(response["skills"][0]["count"], 0)
        skill = response["skills"][0]["label"]
        _, count = self.catalog.page({"country": "FR", "specialty": response["specialty"], "skill": skill}, 1, 24)
        self.assertEqual(count, response["skills"][0]["count"])
        selected, _ = conditions(self.catalog, "Quels projets me recommandes-tu ?", {}, preferences={
            **profile, "specialty": response["specialty"], "skill": skill,
        })
        self.assertEqual(selected["preferred_skill"], skill)
        first = self.catalog.list_offers(selected, retrieve=True, limit=1)[0]
        self.assertIn(skill, first["skills"])

    @patch("finder.resume.gemini_config", return_value=("test-key", "gemini-test"))
    @patch("finder.resume.gemini_json", return_value={"specialty": "Inventé", "skills": ["Introuvable"]})
    def test_invalid_model_output_falls_back_to_catalogue(self, _generate, _config):
        response, status = dispatch(self.catalog, "POST", RESUME_PROFILE, body={
            "text": TEXT, "preferences": {"country": "FR", "specialty": "Imagerie médicale"},
        })
        self.assertEqual((status, response["mode"]), (200, "local"))
        self.assertEqual(response["specialty"], "Imagerie médicale")
        self.assertIn("IRM", [item["label"] for item in response["skills"]])

    @patch("finder.resume.gemini_config", return_value=("test-key", "gemini-test"))
    @patch("finder.resume.gemini_json", return_value={
        "cv_specialty": "Instrumentation biomédicale", "specialty": "Dispositifs médicaux",
        "skills": ["STM32", "C++"],
    })
    def test_distinguishes_the_cv_domain_from_a_matching_available_filter(self, _generate, _config):
        response, status = dispatch(self.catalog, "POST", RESUME_PROFILE, body={
            "text": "Projet de capteurs ECG, traitement des signaux et instrumentation biomédicale avec STM32 et Arduino.",
            "preferences": {"country": "TN", "kind": "pfe", "specialty": "Imagerie médicale"},
        })
        self.assertEqual((status, response["mode"]), (200, "gemini"))
        self.assertEqual(response["cv_specialty"], "Instrumentation biomédicale")
        self.assertEqual(response["filters"], {"country": "TN", "kind": "pfe",
                                                "specialty": "Dispositifs médicaux", "skill": "STM32"})
        self.assertEqual(response["skills"], [{"label": "STM32", "count": 1}])
        _, count = self.catalog.page(response["filters"], 1, 24)
        self.assertEqual(count, 1)
