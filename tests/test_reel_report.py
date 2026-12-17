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


class V2ReadinessTests(unittest.TestCase):
    @staticmethod
    def reel(index, **metrics):
        return {
            "reel_id": str(index),
            "duration_s": 90,
            "video_duration_s": 12,
            "caption_hook": "Unrelated caption",
            "v2_story": {
                "story_id": "unknown/last_percent/0-0", "mood": "unknown",
                "premise": "last_percent",
                "lines": ["one percent", "one last song", "why so slow", "battery saver mode"],
                "moves": ["listen|clutch", "think|tap", "robot|glance", "freeze|laugh"],
                "location": "bedroom", "palette": "jade", "shot": "duo", "lighting": "pulse",
            },
            "snapshot_24h": {"age_hours": 24, "views": index, **metrics},
        }

    def test_only_comparable_v2_reels_count_per_window(self):
        legacy = self.reel(1000)
        del legacy["v2_story"]
        first = self.reel(1, age_hours=23)
        first["snapshot_72h"] = {"age_hours": 78.1, "views": 400}
        second = self.reel(2, age_hours=30)
        second["snapshot_72h"] = {"age_hours": 71, "views": 80}
        rows = [legacy, first, second, self.reel(3, delayed=True), self.reel(4, age_hours=30.1),
                self.reel(5, age_hours=22.9), self.reel(6, views=-1)]
        before = deepcopy(rows)
        report = format_report(rows)
        self.assertEqual(rows, before)
        self.assertIn("V2 readiness 24h | N=2 | Collect data", report)
        self.assertIn("V2 readiness 72h | N=1 | Collect data", report)
        self.assertIn("last_percent | 2 | 1.5 (n=2) | - | - | -", report)
        self.assertIn("last_percent | 1 | 80.0 (n=1) | - | - | -", report)

    def test_dimension_medians_and_per_metric_coverage(self):
        rows = [
            self.reel(1, reach=10, shares=0, ig_reels_avg_watch_time=6000),
            self.reel(2, reach=100, shares=4, ig_reels_avg_watch_time=15000),
            self.reel(99, reach=0, shares=1, ig_reels_avg_watch_time=3000),
        ]
        del rows[2]["video_duration_s"]  # The catalog song duration cannot substitute.
        report = format_report(rows)
        for heading in ("Premise", "Opening hook", "Opening moves", "Location",
                        "Shot", "Lighting", "Palette"):
            self.assertIn(heading, report)
        for name in ("last_percent", "one percent", "listen|clutch", "bedroom", "duo", "pulse", "jade"):
            with self.subTest(name=name):
                self.assertIn(f"{name} | 3 | 2.0 (n=3) | 10.0 (n=3) | 87.5 (n=2) | 2.0 (n=2)", report)

    def test_extended_moves_count_once_per_reel(self):
        first, second = self.reel(1), self.reel(9)
        first["v2_story"]["extended_moves"] = ["nod|sway", "nod|sway"]
        second["v2_story"]["extended_moves"] = ["nod|sway", "wink|laugh"]
        report = format_report([first, second, self.reel(100)])
        self.assertIn("Extended moves", report)
        self.assertIn("nod|sway | 2 | 5.0 (n=2)", report)
        self.assertIn("wink|laugh | 1 | 9.0 (n=1)", report)

    def test_unique_ai_ids_and_repeated_dialogue_moves(self):
        reel = self.reel(1)
        reel["v2_story"].update(premise="ai_0123456789abcdef", lines=["Dad's  HERE?!"],
                                moves=["tap|laugh", "nod|sway", "nod|sway", None])
        report = format_report([reel])
        self.assertNotIn("ai_0123456789abcdef", report)
        self.assertIn("dads here | 1", report)
        self.assertIn("Later dialogue moves", report)
        self.assertIn("nod|sway | 1", report)

    def test_readiness_stages_are_independent_by_window(self):
        for n, stage in ((0, "Collect data"), (9, "Collect data"), (10, "Preliminary"),
                         (19, "Preliminary"), (20, "Compare groups"), (29, "Compare groups"),
                         (30, "Review evidence")):
            with self.subTest(n=n):
                report = format_report([self.reel(i) for i in range(n)])
                self.assertIn(f"V2 readiness 24h | N={n} | {stage}", report)
                self.assertIn("V2 readiness 72h | N=0 | Collect data", report)

    def test_location_comparison_requires_two_groups_with_five_metric_values(self):
        rows = [self.reel(i) for i in range(20)]
        for row in rows[:4]:
            row["v2_story"]["location"] = "rooftop"
        result = "Location comparison metrics: Views"
        self.assertNotIn(result, format_report(rows))
        rows[4]["v2_story"]["location"] = "rooftop"
        self.assertNotIn(result, format_report(rows[:19]))
        self.assertIn(result, format_report(rows))
