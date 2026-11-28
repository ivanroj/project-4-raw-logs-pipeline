"""Offline tests of the dashboard builder.

    python -m unittest discover -s tests
"""

import hashlib
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import decode
import report


class HelpersTest(unittest.TestCase):
    def test_axis_limit_and_step(self):
        cases = {1: (1, 1), 5: (5, 1), 17: (20, 5), 100: (100, 20), 261: (300, 100), 1000: (1000, 200)}
        for value, expected in cases.items():
            self.assertEqual(report.nice_top(value), expected)

    def test_thousands_are_separated_by_a_no_break_space(self):
        self.assertEqual(report.spaced(3588), "3\u00a0588")
        self.assertEqual(report.spaced(12), "12")

    def test_render_fills_every_placeholder(self):
        self.assertEqual(report.render("a {{one}} b {{two}}", {"one": "1", "two": "2"}), "a 1 b 2")
        with self.assertRaisesRegex(ValueError, "without a value"):
            report.render("{{one}} {{other}}", {"one": "1"})
        with self.assertRaisesRegex(ValueError, "is not in"):
            report.render("{{one}}", {"one": "1", "two": "2"})

    def test_template_has_exactly_the_placeholders_the_builder_fills(self):
        template = (report.DASHBOARD / "page.html").read_text(encoding="utf-8")
        names = {"chart_events", "chart_hours", "chart_top_addresses", "chart_flows", "dataset", "data_json"}
        names.update(report.PARTS)
        report.render(template, {name: "" for name in names})


class VerificationFreshnessTest(unittest.TestCase):
    """The dashboard shows the checks only if they were run against the table that is in the folder now."""

    def test_stale_results_are_not_shown(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "decoded.csv").write_bytes(b"the table that was verified")
            self.assertIsNone(report.load_verification(folder))
            digest = hashlib.sha256((folder / "decoded.csv").read_bytes()).hexdigest()
            results = json.dumps({"decoded_csv_sha256": digest, "ok": True})
            (folder / "verify.json").write_text(results, encoding="utf-8")
            self.assertEqual(report.load_verification(folder)["ok"], True)
            (folder / "decoded.csv").write_bytes(b"the table after another run")
            self.assertIsNone(report.load_verification(folder))


class PublishRuleTest(unittest.TestCase):
    """An experiment must not overwrite the published dashboard of another dataset."""

    def folders(self, root, page=None):
        published, data = Path(root) / "docs", Path(root) / "data"
        published.mkdir()
        data.mkdir()
        if page is not None:
            (published / "index.html").write_text(page, encoding="utf-8")
        return published, data

    def test_first_dashboard_goes_to_the_published_folder(self):
        with tempfile.TemporaryDirectory() as root:
            published, data = self.folders(root)
            self.assertEqual(report.choose_folder(published, data, "1 0xA 1-2", False), published)

    def test_same_dataset_is_updated_in_place(self):
        with tempfile.TemporaryDirectory() as root:
            published, data = self.folders(root, "<!DOCTYPE html>\n<!-- dataset: 1 0xA 1-2 -->\n")
            self.assertEqual(report.choose_folder(published, data, "1 0xA 1-2", False), published)

    def test_another_dataset_goes_next_to_its_data(self):
        with tempfile.TemporaryDirectory() as root:
            published, data = self.folders(root, "<!DOCTYPE html>\n<!-- dataset: 1 0xA 1-2 -->\n")
            self.assertEqual(report.choose_folder(published, data, "1 0xB 1-2", False), data)
            self.assertEqual(report.choose_folder(published, data, "1 0xB 1-2", True), published)

    def test_a_foreign_page_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as root:
            published, data = self.folders(root, "<html>somebody's page</html>")
            self.assertEqual(report.choose_folder(published, data, "1 0xA 1-2", False), data)


class CommittedReportTest(unittest.TestCase):
    """The dashboard and the charts in the repository are what the code makes of the data folder."""

    def setUp(self):
        self.config = decode.load_config(environ={})
        data_dir = ROOT / self.config["DATA_DIR"]
        self.published = ROOT / self.config["REPORT_DIR"]
        if not ((data_dir / "summary.json").exists() and (self.published / "index.html").exists()):
            self.skipTest("the data or the dashboard is not there")
        self.files, self.summary, self.verification = report.build(self.config)
        page = (self.published / "index.html").read_text(encoding="utf-8")
        if f"<!-- dataset: {report.dataset_id(self.summary)} -->" not in page[:2000]:
            self.skipTest("the published dashboard shows another dataset")

    def test_files_are_up_to_date(self):
        for name, content in self.files.items():
            stored = (self.published / name).read_bytes()
            self.assertTrue(content.encode("utf-8") == stored, f"{name} is stale: run python scripts/report.py")

    def test_charts_are_well_formed(self):
        for name, content in self.files.items():
            if name.endswith(".svg"):
                root = xml.etree.ElementTree.fromstring(content)
                self.assertTrue(root.tag.endswith("svg"), name)

    def test_page_embeds_the_whole_table(self):
        page = self.files["index.html"]
        opening = '<script type="application/json" id="data">'
        start = page.index(opening) + len(opening)
        data = json.loads(page[start:page.index("</script>", start)])
        self.assertEqual(len(data["rows"]), self.summary["totals"]["logs"])
        self.assertEqual(len(data["addresses"]), self.summary["totals"]["unique_addresses"])
        self.assertEqual(len(data["transactions"]), self.summary["totals"]["transactions"])
        self.assertEqual(data["summary"], self.summary)
        self.assertIsNotNone(data["verification"], "the dashboard was built without the verification results")
        self.assertNotIn("{{", page[:start])


if __name__ == "__main__":
    unittest.main()
