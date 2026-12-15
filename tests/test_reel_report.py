import unittest
from copy import deepcopy

from reel_report import format_report


class ReelReportTests(unittest.TestCase):
    def test_metrics_and_distinct_groups(self):
        reel = {
            "clip": "party_a", "song_mood": "unknown", "caption_hook": "Dad\n::warning::Hi",
            "duration_s": 60, "video_duration_s": 10,
            "snapshot_24h": {
                "age_hours": 23, "views": 30, "reach": 20, "likes": 2, "comments": 1,
                "shares": 1, "saved": 0, "ig_reels_avg_watch_time": 12500,
            },
            "snapshot_72h": {"age_hours": 78, "views": 50},
        }
        before = deepcopy(reel)
        report = format_report([reel])
        self.assertEqual(before, reel)
        for label in ("party_a", "unknown", "Dad ::warning::Hi"):
            self.assertIn(f"{label} | 1 | 30.0 | 20.0 | 2.0 | 1.0 | 1.0 | 0.0 | 20.0 | 12.5 | 125.0", report)
            self.assertIn(f"{label} | 1 | 50.0 | -", report)
        self.assertNotIn("\n::", report)

    def test_mixed_coverage_and_zero_reach(self):
        reels = [
            {"clip": "a", "duration_s": 5, "snapshot_24h": {
                "age_hours": 30, "views": 0, "reach": 0, "likes": 0, "comments": 0,
                "shares": 0, "saved": 0, "ig_reels_avg_watch_time": 1000,
            }},
            {"clip": "a", "snapshot_24h": {"age_hours": 24, "views": 10, "reach": 4}},
        ]
        self.assertIn("a | 2 | 5.0 | 2.0 | 0.0 (1) | 0.0 (1) | 0.0 (1) | 0.0 (1) | - | 1.0 (1) | -", format_report(reels))

    def test_historical_ages_and_snapshot_exclusions(self):
        rows = [
            {"published_at": "2026-01-01T08:00:00+05:30",
             "snapshot_24h": {"fetched_at": "2026-01-02T02:30:00Z", "views": 1}},
            {"published_at": "2026-01-01T00:00:00Z",
             "snapshot_24h": {"fetched_at": "2026-01-04T00:00:00Z", "views": 999}},
            {"snapshot_24h": {"age_hours": 22.9}, "snapshot_72h": {"age_hours": 71, "views": 4}},
            {"snapshot_24h": {"age_hours": 30.01}, "snapshot_72h": {"age_hours": 78.1}},
            {"snapshot_24h": {"age_hours": 24, "delayed": True}},
            {"snapshot_24h": {"fetched_at": "bad"}},
            {"snapshot_24h": {"age_hours": 24, "views": -1}},
            {},
        ]
        report = format_report(rows)
        self.assertIn("24h | 1 comparable, 3 late, 1 missing, 3 invalid or early", report)
        self.assertIn("72h | 1 comparable, 1 late, 6 missing", report)
        self.assertNotIn("999", report)

    def test_empty_report(self):
        self.assertEqual(format_report([]).count("0 comparable"), 2)
