from pathlib import Path
import tempfile
import unittest

from tools.research_validation.runner import run_manifest, write_run


class DashboardTests(unittest.TestCase):
    def test_dry_run_and_escaped_fields(self):
        example = Path(__file__).resolve().parents[1] / "examples" / "manifest.json"
        run = run_manifest(example, dry_run=True)
        run["experiment_id"] = "</title><script>alert(1)</script>"
        with tempfile.TemporaryDirectory() as folder:
            write_run(Path(folder), run)
            page = (Path(folder) / "dashboard.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)
        for value in ("NOT_ASSESSED", "NOT_RUN", "HYPOTHESIS", run["overall_status"]):
            self.assertIn(value, page)
