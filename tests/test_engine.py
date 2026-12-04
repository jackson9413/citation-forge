"""Engine tests for citation-forge."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine  # noqa: E402

SAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")


def sample(name):
    with open(os.path.join(SAMPLES, name + ".md"), "r", encoding="utf-8") as handle:
        return handle.read()


APA_ARTICLE = (
    "Alvarez, M. (2023). Remote work and city planning: Evidence from twelve metros. "
    "Journal of Urban Affairs, 45(2), 118-137. https://doi.org/10.1234/jua.2023.0145"
)

IEEE_ARTICLE = (
    '[2] R. Cole and S. Patel, "Bus rapid transit and job access," Journal of Transport '
    'Geography, vol. 70, no. 3, pp. 1-12, Jun. 2019.'
)

MLA_ARTICLE = (
    'Bennett, Zoe. "Reading the River." Victorian Studies, vol. 64, no. 2, 2022, pp. 40-58.'
)

HARVARD_ARTICLE = (
    "Bennett, T. and Okafor, N. (2021) 'Housing supply and rents', Urban Studies, "
    "58(4), pp. 610-625. doi: 10.1234/us.2021.610."
)

CHICAGO_ARTICLE = (
    'Bennett, Thomas. 2021. "Housing Supply and Rents." Urban Studies 58 (4): 610-25. '
    "Retrieved from https://doi.org/10.1234/us.2021.610."
)


class ParsingTests(unittest.TestCase):
    def test_parse_apa_article(self):
        ref = engine.parse_reference(APA_ARTICLE, "apa7")
        self.assertEqual(ref.year, "2023")
        self.assertEqual(ref.authors[0]["surname"], "Alvarez")
        self.assertEqual(ref.title, "Remote work and city planning: Evidence from twelve metros")
        self.assertEqual(ref.container, "Journal of Urban Affairs")
        self.assertEqual(ref.volume, "45")
        self.assertEqual(ref.issue, "2")
        self.assertEqual(ref.pages, "118-137")
        self.assertEqual(ref.doi, "10.1234/jua.2023.0145")
        self.assertEqual(ref.type, "article")

    def test_parse_apa_multiple_authors(self):
        ref = engine.parse_reference(
            "Delgado, R., Weber, K., & Novak, P. (2024). Telemedicine uptake. "
            "Health Services Research, 59(1), 12-29.", "apa7")
        self.assertEqual(len(ref.authors), 3)
        self.assertEqual([a["surname"] for a in ref.authors], ["Delgado", "Weber", "Novak"])

    def test_parse_ieee_article(self):
        ref = engine.parse_reference(IEEE_ARTICLE, "ieee")
        self.assertEqual(ref.index, 2)
        self.assertEqual(ref.volume, "70")
        self.assertEqual(ref.issue, "3")
        self.assertEqual(ref.pages, "1-12")
        self.assertEqual(ref.month, "jun")
        self.assertEqual(ref.title, "Bus rapid transit and job access")
        self.assertEqual(ref.authors[0]["surname"], "Cole")

    def test_parse_mla_article(self):
        ref = engine.parse_reference(MLA_ARTICLE, "mla9")
        self.assertEqual(ref.authors[0]["surname"], "Bennett")
        self.assertEqual(ref.authors[0]["given"], "Zoe")
        self.assertEqual(ref.title, "Reading the River")
        self.assertEqual(ref.volume, "64")
        self.assertEqual(ref.issue, "2")
        self.assertEqual(ref.pages, "40-58")

    def test_parse_harvard_article(self):
        ref = engine.parse_reference(HARVARD_ARTICLE, "harvard")
        self.assertEqual(ref.year, "2021")
        self.assertEqual(ref.title, "Housing supply and rents")
        self.assertEqual(ref.container, "Urban Studies")
        self.assertEqual(ref.volume, "58")
        self.assertEqual(ref.doi, "10.1234/us.2021.610")

    def test_parse_chicago_article(self):
        ref = engine.parse_reference(CHICAGO_ARTICLE, "chicago17")
        self.assertEqual(ref.year, "2021")
        self.assertEqual(ref.authors[0]["surname"], "Bennett")
        self.assertEqual(ref.container, "Urban Studies")
        self.assertEqual(ref.volume, "58")
        self.assertEqual(ref.issue, "4")

    def test_doi_forms(self):
        doi, as_url, prefixed = engine.find_doi("see https://doi.org/10.1234/abc")
        self.assertEqual(doi, "10.1234/abc")
        self.assertTrue(as_url)
        self.assertFalse(prefixed)
        doi, as_url, prefixed = engine.find_doi("see doi: 10.1234/abc")
        self.assertEqual(doi, "10.1234/abc")
        self.assertFalse(as_url)
        self.assertTrue(prefixed)

    def test_url_detection(self):
        self.assertEqual(
            engine.find_url("read https://example.org/page today"),
            "https://example.org/page",
        )

    def test_month_detection(self):
        self.assertEqual(engine.parse_month("published Jun. 2019"), "jun")
        self.assertEqual(engine.parse_month("published June 2019"), "june")

    def test_split_sentences_keeps_abbreviations(self):
        parts = engine.split_sentences("Smith, J. (2020). Title here. Vol. 3, no. 2.")
        self.assertEqual(len(parts), 3)
        self.assertTrue(parts[-1].startswith("Vol. 3, no. 2."))

    def test_norm_strips_accents(self):
        self.assertEqual(engine.norm("Novák"), "novak")

    def test_parse_brief_blocks(self):
        brief = "[Meta]\nStyle: apa7\n\n[In-text]\n(Smith, 2020)\n\n[References]\nSmith, J. (2020). Title. Journal, 1(1), 1-2."
        meta, in_text, refs = engine.parse_brief(brief)
        self.assertEqual(meta["style"], "apa7")
        self.assertIn("(Smith, 2020)", in_text)
        self.assertIn("Smith, J. (2020)", refs)
        self.assertNotIn("Style", refs)

    def test_resolve_style_aliases(self):
        self.assertEqual(engine.resolve_style("APA 7"), "apa7")
        self.assertEqual(engine.resolve_style("mla"), "mla9")
        self.assertEqual(engine.resolve_style("chicago 17"), "chicago17")
        self.assertEqual(engine.resolve_style("ieee"), "ieee")
        self.assertEqual(engine.resolve_style("harvard"), "harvard")
        self.assertEqual(engine.resolve_style(""), "apa7")

    def test_parse_intext_parenthetical(self):
        items = engine.parse_intext("(Smith & Jones, 2020, p. 45)", "apa7")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].surnames, ["Smith", "Jones"])
        self.assertEqual(items[0].year, "2020")
        self.assertEqual(items[0].page, "45")

    def test_parse_intext_et_al(self):
        items = engine.parse_intext("(Delgado et al., 2024)", "apa7")
        self.assertEqual(items[0].surnames, ["Delgado"])
        self.assertEqual(items[0].year, "2024")

    def test_parse_intext_narrative(self):
        items = engine.parse_intext("Smith (2020) found that", "apa7")
        self.assertTrue(any(i.kind == "narrative" and i.year == "2020" for i in items))

    def test_parse_intext_ieee_numbers(self):
        items = engine.parse_intext("[1], [2], [5]", "ieee")
        self.assertEqual([i.number for i in items], [1, 2, 5])

    def test_parse_intext_ieee_range(self):
        items = engine.parse_intext("[1-3]", "ieee")
        self.assertEqual([i.number for i in items], [1, 2, 3])

    def test_title_is_quoted(self):
        self.assertTrue(engine.title_is_quoted('A "Title." Journal, 1.', "Title"))
        self.assertFalse(engine.title_is_quoted("A Title. Journal, 1.", "Title"))


class ReviewTests(unittest.TestCase):
    def test_clean_sample_scores_100(self):
        review = engine.review_brief(sample("apa_clean"))
        self.assertEqual(review["score"], 100.0)
        self.assertEqual(review["findings"], [])
        self.assertEqual(review["verdict"], "citation_ready")

    def test_messy_sample_finds_orphan_citation(self):
        review = engine.review_brief(sample("apa_messy"))
        codes = [f["code"] for f in review["findings"]]
        self.assertIn("I01", codes)
        self.assertIn("S11", codes)
        self.assertIn("S03", codes)
        self.assertLess(review["score"], 60)

    def test_messy_sample_flags_duplicate(self):
        review = engine.review_brief(sample("apa_messy"))
        dupes = [f for f in review["findings"] if f["code"] == "S11"]
        self.assertTrue(dupes)
        self.assertEqual(dupes[0]["severity"], "critical")

    def test_empty_list_scores_zero(self):
        review = engine.review_brief("[References]\n")
        self.assertEqual(review["score"], 0.0)
        self.assertEqual(review["stats"]["reference_count"], 0)

    def test_missing_reference_caps_integrity(self):
        brief = (
            "[In-text]\n(Smith, 2020)\n\n[References]\n"
            "Jones, A. (2019). A different work. Journal of Testing, 4(2), 10-20."
        )
        review = engine.review_brief(brief)
        self.assertLessEqual(review["axes"]["integrity"]["score"], 40)
        self.assertLessEqual(review["score"], 55)
        self.assertTrue(review["caps"])

    def test_uncited_reference_detected(self):
        brief = (
            "[In-text]\n(Smith, 2020)\n\n[References]\n"
            "Smith, J. (2020). Used work. Journal of Testing, 4(2), 10-20.\n"
            "Jones, A. (2019). Unused work. Journal of Testing, 4(2), 30-40."
        )
        review = engine.review_brief(brief)
        codes = [f["code"] for f in review["findings"]]
        self.assertIn("I02", codes)

    def test_year_mismatch_detected(self):
        brief = (
            "[In-text]\n(Smith, 2021)\n\n[References]\n"
            "Smith, J. (2020). Work. Journal of Testing, 4(2), 10-20."
        )
        review = engine.review_brief(brief)
        codes = [f["code"] for f in review["findings"]]
        self.assertIn("I03", codes)

    def test_et_al_in_reference_list(self):
        brief = (
            "[References]\n"
            "Smith, J., Jones, A., & Lee, C. (2020). Work et al. Journal of Testing, 4(2), 10-20."
        )
        review = engine.review_brief(brief)
        codes = [f["code"] for f in review["findings"]]
        self.assertIn("T03", codes)

    def test_and_instead_of_ampersand(self):
        brief = "[References]\nSmith, J. and Jones, A. (2020). Work. Journal of Testing, 4(2), 10-20."
        review = engine.review_brief(brief)
        codes = [f["code"] for f in review["findings"]]
        self.assertIn("T02", codes)

    def test_ieee_number_gap(self):
        review = engine.review_brief(sample("ieee_engineering"))
        codes = [f["code"] for f in review["findings"]]
        self.assertIn("S08", codes)
        self.assertIn("I01", codes)

    def test_article_without_volume_flagged(self):
        brief = (
            "[References]\n"
            "Smith, J. (2020). Work without a volume. Journal of Testing, 10-20."
        )
        review = engine.review_brief(brief)
        codes = [f["code"] for f in review["findings"]]
        self.assertIn("P05", codes)

    def test_wikipedia_flagged(self):
        brief = (
            "[References]\n"
            "Smith, J. (2020). Work. Journal of Testing, 4(2), 10-20. "
            "https://en.wikipedia.org/wiki/Testing"
        )
        review = engine.review_brief(brief)
        codes = [f["code"] for f in review["findings"]]
        self.assertIn("Q04", codes)

    def test_profile_changes_weights(self):
        brief = sample("apa_messy")
        general = engine.review_brief(brief, profile="general")
        humanities = engine.review_brief(brief, profile="humanities")
        self.assertNotEqual(
            general["axes"]["style"]["weight"],
            humanities["axes"]["style"]["weight"],
        )

    def test_every_sample_runs(self):
        for name, _label in engine.samples_list():
            review = engine.review_brief(sample(name))
            self.assertGreaterEqual(review["score"], 0)
            self.assertLessEqual(review["score"], 100)
            self.assertTrue(review["references"])

    def test_sample_scores_are_sane(self):
        scores = {}
        for name, _label in engine.samples_list():
            scores[name] = engine.review_brief(sample(name))["score"]
        self.assertEqual(scores["apa_clean"], 100.0)
        self.assertLess(scores["apa_messy"], 60)
        self.assertLess(scores["mla_humanities"], 90)
        self.assertLess(scores["ieee_engineering"], 90)

    def test_findings_carry_why_and_fix(self):
        review = engine.review_brief(sample("apa_messy"))
        for finding in review["findings"]:
            self.assertTrue(finding["why"])
            self.assertTrue(finding["fix"])
            self.assertIn(finding["axis"], [a[0] for a in engine.AXIS_DEFS])
            self.assertIn(finding["severity"], ["critical", "high", "medium", "low"])

    def test_fix_plan_is_ordered_and_scored(self):
        review = engine.review_brief(sample("apa_messy"))
        self.assertTrue(review["fix_plan"])
        for step in review["fix_plan"]:
            self.assertGreater(step["gain"], 0)
        severities = [engine.SEVERITY_ORDER[s["severity"]] for s in review["fix_plan"]]
        self.assertEqual(severities, sorted(severities))

    def test_caps_carry_reasons(self):
        review = engine.review_brief(sample("apa_messy"))
        for cap in review["caps"]:
            self.assertTrue(cap["reason"])
            self.assertIsInstance(cap["ceiling"], (int, float))

    def test_no_network_or_llm_imports(self):
        with open(
            os.path.join(os.path.dirname(SAMPLES), "engine.py"), "r", encoding="utf-8"
        ) as handle:
            source = handle.read()
        for banned in ("import requests", "import urllib.request", "openai", "anthropic", "http.client"):
            self.assertNotIn(banned, source)


class FormattingTests(unittest.TestCase):
    def test_format_apa(self):
        ref = engine.parse_reference(APA_ARTICLE, "apa7")
        out = engine.format_reference(ref, "apa7")
        self.assertIn("Alvarez, M. (2023).", out)
        self.assertIn("45(2)", out)
        self.assertIn("https://doi.org/10.1234/jua.2023.0145", out)

    def test_format_ieee(self):
        ref = engine.parse_reference(IEEE_ARTICLE, "ieee")
        out = engine.format_reference(ref, "ieee")
        self.assertIn("R. Cole", out)
        self.assertIn("vol. 70", out)

    def test_format_mla_quotes_title(self):
        ref = engine.parse_reference(MLA_ARTICLE, "mla9")
        out = engine.format_reference(ref, "mla9")
        self.assertIn('"Reading the River."', out)
        self.assertIn("vol. 64", out)

    def test_format_chicago(self):
        ref = engine.parse_reference(CHICAGO_ARTICLE, "chicago17")
        out = engine.format_reference(ref, "chicago17")
        self.assertIn("2021", out)
        self.assertIn("Urban Studies", out)

    def test_bibliography_numbers_ieee(self):
        refs = [engine.parse_reference(IEEE_ARTICLE, "ieee")]
        out = engine.format_bibliography(refs, "ieee")
        self.assertTrue(out.startswith("[1]"))

    def test_export_bibtex(self):
        review = engine.review_brief(sample("apa_clean"))
        out = engine.export_bibtex_review(review)
        self.assertIn("@article{", out)
        self.assertIn("doi = {10.1234/jua.2023.0145}", out)

    def test_export_ris(self):
        review = engine.review_brief(sample("apa_clean"))
        out = engine.export_ris_review(review)
        self.assertIn("TY  - JOUR", out)
        self.assertIn("ER  - ", out)

    def test_export_markdown(self):
        review = engine.review_brief(sample("apa_messy"))
        out = engine.export_markdown(review)
        self.assertIn("# Citation review", out)
        self.assertIn(str(review["score"]), out)
        self.assertIn("## Fix plan", out)

    def test_export_csv(self):
        review = engine.review_brief(sample("apa_messy"))
        out = engine.export_checklist_csv(review["findings"])
        self.assertTrue(out.startswith("axis,severity,code"))
        self.assertGreaterEqual(len(out.strip().splitlines()), 2)

    def test_export_json_round_trips(self):
        import json

        review = engine.review_brief(sample("apa_clean"))
        data = json.loads(engine.export_json(review))
        self.assertEqual(data["score"], review["score"])


if __name__ == "__main__":
    unittest.main()

