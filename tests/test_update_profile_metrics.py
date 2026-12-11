import unittest
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

from scripts.update_profile_metrics import (
    replace_marked_block,
    render_metrics,
    summarize_pypi,
    update_svg,
)


class PyPIStatsTests(unittest.TestCase):
    def test_summarize_includes_mirrors_and_uses_rolling_30_days(self):
        result = summarize_pypi(
            {
                "data": [
                    {"category": "with_mirrors", "date": "2025-12-01", "downloads": 1000},
                    {"category": "without_mirrors", "date": "2025-12-01", "downloads": 400},
                    {"category": "with_mirrors", "date": "2026-01-01", "downloads": 100},
                    {"category": "without_mirrors", "date": "2026-01-01", "downloads": 30},
                    {"category": "with_mirrors", "date": "2026-01-02", "downloads": 30},
                    {"category": "without_mirrors", "date": "2026-01-02", "downloads": 5},
                ]
            }
        )

        self.assertEqual(result["start"], date(2025, 12, 1))
        self.assertEqual(result["end"], date(2026, 1, 2))
        self.assertEqual(result["with_mirrors"], 1130)
        self.assertEqual(result["without_mirrors"], 435)
        self.assertEqual(result["last_30_with_mirrors"], 130)
        self.assertEqual(result["last_30_without_mirrors"], 35)

    def test_metrics_report_labels_mirror_order_explicitly(self):
        report = {
            "snapshot_date": date(2026, 12, 11),
            "release_tag": "v12.4.4",
            "release_date": date(2026, 12, 5),
            "forks": 6,
            "release_downloads": 73,
            "pypi": {
                "start": date(2026, 10, 8),
                "end": date(2026, 12, 10),
                "with_mirrors": 30722,
                "without_mirrors": 9714,
                "last_30_with_mirrors": 16233,
                "last_30_without_mirrors": 5314,
            },
            "npm_downloads": 6011,
            "npm_start": date(2026, 11, 11),
            "npm_end": date(2026, 12, 10),
        }

        output = render_metrics(report)

        self.assertIn("16,233 including / 5,314 excluding mirrors", output)


class MarkerTests(unittest.TestCase):
    def test_replace_marked_block_preserves_markers(self):
        text = "before<!-- START -->old<!-- END -->after"

        self.assertEqual(
            replace_marked_block(text, "<!-- START -->", "<!-- END -->", "new"),
            "before<!-- START -->\nnew\n<!-- END -->after",
        )

    def test_replace_marked_block_preserves_marker_indentation(self):
        text = "before\n  <!-- START -->\nold\n  <!-- END -->\nafter"

        self.assertEqual(
            replace_marked_block(text, "<!-- START -->", "<!-- END -->", "new"),
            "before\n  <!-- START -->\nnew\n  <!-- END -->\nafter",
        )

    def test_replace_marked_block_fails_when_markers_are_missing(self):
        with self.assertRaises(ValueError):
            replace_marked_block("no markers", "<!-- START -->", "<!-- END -->", "new")


class SVGTests(unittest.TestCase):
    def test_svg_refresh_updates_counts_and_escapes_commit_titles(self):
        svg_path = Path(__file__).resolve().parents[1] / "profile-showcase.svg"
        svg = svg_path.read_text(encoding="utf-8")
        report = {
            "snapshot_date": date(2026, 12, 11),
            "release_tag": "v12.4.4",
            "public_commits": 1200,
            "project_commits": 550,
            "public_repositories": 61,
            "recent_commits": [
                {"title": "Fix <tests> & cleanup", "sha": "abc1234", "date": date(2026, 12, 11)},
                {"title": "Update benchmark", "sha": "def5678", "date": date(2026, 12, 10)},
                {"title": "Improve CLI output", "sha": "ghi9012", "date": date(2026, 12, 9)},
            ],
        }

        updated = update_svg(svg, report)
        ET.fromstring(updated)

        self.assertIn(">1,200</text>", updated)
        self.assertIn(">550</text>", updated)
        self.assertIn(">LIVE</text>", updated)
        self.assertIn("Public commits in 2026", updated)
        self.assertIn("Fix &lt;tests&gt; &amp; cleanup", updated)
        self.assertIn("Dec 11, 2026", updated)


if __name__ == "__main__":
    unittest.main()
