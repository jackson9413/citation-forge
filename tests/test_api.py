"""API and frontend contract tests for citation-forge."""

import json
import os
import sys
import tempfile
import unittest

TMP = tempfile.mkdtemp(prefix="citation-forge-tests-")
os.environ["CITATION_FORGE_DB"] = os.path.join(TMP, "runs.db")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app as app_module  # noqa: E402

SAMPLES = os.path.join(ROOT, "samples")


def sample_text(name):
    with open(os.path.join(SAMPLES, name + ".md"), "r", encoding="utf-8") as handle:
        return handle.read()


class ApiTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        self.brief = sample_text("apa_clean")

    def test_index_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("citation-forge", body)
        self.assertIn("/static/app.js", body)

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_meta_lists_options(self):
        data = self.client.get("/api/meta").get_json()
        self.assertEqual(len(data["styles"]), 5)
        self.assertEqual(len(data["profiles"]), 5)
        self.assertTrue(data["doc_types"])
        self.assertEqual(len(data["samples"]), 6)

    def test_sample_endpoint(self):
        data = self.client.get("/api/sample/apa_clean").get_json()
        self.assertIn("[References]", data["brief"])

    def test_sample_missing(self):
        response = self.client.get("/api/sample/does-not-exist")
        self.assertEqual(response.status_code, 404)

    def test_review_returns_score(self):
        response = self.client.post("/api/review", json={"brief": self.brief})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["score"], 100.0)
        self.assertEqual(data["style"], "apa7")
        self.assertEqual(len(data["axes"]), 5)

    def test_review_with_style_override(self):
        response = self.client.post(
            "/api/review",
            json={"brief": self.brief, "style": "mla9"},
        )
        self.assertEqual(response.get_json()["style"], "mla9")

    def test_review_messy_sample_has_findings(self):
        data = self.client.post(
            "/api/review", json={"brief": sample_text("apa_messy")}
        ).get_json()
        self.assertTrue(data["findings"])
        self.assertLess(data["score"], 60)

    def test_export_markdown(self):
        response = self.client.post(
            "/api/export", json={"brief": self.brief, "format": "markdown"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("# Citation review", response.get_data(as_text=True))

    def test_export_json(self):
        response = self.client.post(
            "/api/export", json={"brief": self.brief, "format": "json"}
        )
        data = json.loads(response.get_data(as_text=True))
        self.assertEqual(data["score"], 100.0)

    def test_export_bibtex(self):
        response = self.client.post(
            "/api/export", json={"brief": self.brief, "format": "bibtex"}
        )
        self.assertIn("@article{", response.get_data(as_text=True))

    def test_export_ris(self):
        response = self.client.post(
            "/api/export", json={"brief": self.brief, "format": "ris"}
        )
        self.assertIn("TY  - JOUR", response.get_data(as_text=True))

    def test_export_checklist_csv(self):
        response = self.client.post(
            "/api/export",
            json={"brief": sample_text("apa_messy"), "format": "checklist"},
        )
        self.assertTrue(response.get_data(as_text=True).startswith("axis,severity,code"))

    def test_export_unknown_format(self):
        response = self.client.post(
            "/api/export", json={"brief": self.brief, "format": "nonsense"}
        )
        self.assertEqual(response.status_code, 400)

    def test_run_lifecycle(self):
        review = self.client.post("/api/review", json={"brief": self.brief}).get_json()
        created = self.client.post(
            "/api/runs", json={"brief": self.brief, "review": review}
        ).get_json()
        run_id = created["id"]
        self.assertTrue(any(r["id"] == run_id for r in created["runs"]))

        listed = self.client.get("/api/runs").get_json()["runs"]
        self.assertTrue(any(r["id"] == run_id for r in listed))

        rated = self.client.post(
            "/api/runs/%d/rating" % run_id, json={"rating": 4, "notes": "solid"}
        ).get_json()
        self.assertEqual(rated["run"]["rating"], 4)

        removed = self.client.delete("/api/runs/%d" % run_id).get_json()
        self.assertFalse(any(r["id"] == run_id for r in removed["runs"]))

    def test_frontend_contract(self):
        data = self.client.get("/api/meta").get_json()
        with open(os.path.join(ROOT, "static", "app.js"), "r", encoding="utf-8") as handle:
            js = handle.read()
        for key in ("styles", "profiles", "doc_types", "samples"):
            self.assertIn(key, js)
        for element in ("style", "profile", "docType", "sampleButtons", "brief",
                        "results", "runList", "reviewBtn", "saveBtn"):
            self.assertIn(element, js)
        for endpoint in ("/api/meta", "/api/review", "/api/export", "/api/runs", "/api/sample/"):
            self.assertIn(endpoint, js)
        self.assertEqual(len(data["styles"]), 5)


if __name__ == "__main__":
    unittest.main()

