from datetime import datetime, timedelta
import unittest
from unittest.mock import Mock, patch

import reelbuilder as rb


NOW = datetime(2026, 12, 15, 12)
AVG = "ig_reels_avg_watch_time"
TOTAL = "ig_reels_video_view_total_time"


def reel(age_hours):
    published = NOW - timedelta(hours=age_hours)
    return {"reel_id": "123", "published_at": published.isoformat() + "Z"}


def metrics_response(path, params):
    values = {"views": 12, "reach": 10, "likes": 0, AVG: 4250, TOTAL: 51000}
    return {"data": [
        {"name": name, "values": [{"value": values[name]}]}
        for name in params["metric"].split(",") if name in values
    ]}


class ReelInsightTests(unittest.TestCase):
    def setUp(self):
        self.history = {"reels": []}
        self.clock = Mock()
        self.clock.utcnow.return_value = NOW
        self.enterContext(patch.object(rb, "_utcnow", lambda: self.clock.utcnow()))
        self.enterContext(patch.object(rb, "load_history", return_value=self.history))
        self.save = self.enterContext(patch.object(rb, "save_history"))
        self.graph = self.enterContext(patch.object(rb, "graph_get", side_effect=metrics_response))

    def collect(self, record):
        self.history["reels"] = [record]
        rb.snapshot_mature_reels({})

    def test_first_snapshot_preserves_milliseconds_and_zero_counts(self):
        record = reel(24)
        self.collect(record)
        self.save.assert_called_with(self.history)
        snap = record["snapshot_24h"]
        self.assertEqual(snap["age_hours"], 24)
        self.assertFalse(snap["delayed"])
        self.assertEqual((snap[AVG], snap[TOTAL]), (4250, 51000))
        self.assertEqual((snap["views"], snap["plays"], snap["likes"]), (12, 12, 0))
        self.assertIsNone(record.get("snapshot_72h"))

    def test_second_snapshot_keeps_legacy_first_and_never_overwrites(self):
        record = reel(72)
        record["snapshot_24h"] = {"views": 5}
        self.collect(record)
        self.assertEqual(record["snapshot_24h"], {"views": 5})
        self.assertEqual(record["snapshot_72h"]["views"], 12)
        self.graph.reset_mock()
        self.collect(record)
        self.graph.assert_not_called()

    def test_strict_delay_threshold_and_no_backfill_of_missed_window(self):
        for age, target, delayed in [(23, 24, False), (30, 24, False), (30.5, 24, True),
                                     (71, 72, False), (78, 72, False), (79, 72, True)]:
            with self.subTest(age=age):
                record = reel(age)
                self.collect(record)
                snap = record[f"snapshot_{target}h"]
                self.assertEqual(snap["age_hours"], age)
                self.assertIs(snap["delayed"], delayed)
                if target == 72:
                    self.assertIsNone(record.get("snapshot_24h"))

    def test_ineligible_records_do_not_request_insights(self):
        invalid = {"reel_id": "123", "published_at": "invalid"}
        missing_id = reel(25)
        del missing_id["reel_id"]
        for record in [reel(22.99), reel(120), invalid, missing_id, {}]:
            self.collect(record)
        self.graph.assert_not_called()

    def test_request_crossing_71_hours_records_the_second_snapshot(self):
        record = reel(70.5)
        fetched = NOW + timedelta(minutes=30)
        self.clock.utcnow.side_effect = [NOW, fetched]

        self.collect(record)

        self.assertNotIn("snapshot_24h", record)
        snapshot = record["snapshot_72h"]
        self.assertEqual(snapshot["fetched_at"], fetched.isoformat() + "Z")
        self.assertEqual(snapshot["age_hours"], 71)
        self.assertFalse(snapshot["delayed"])
        self.save.assert_called_once_with(self.history)

    def test_request_reaching_120_hours_does_not_save_a_snapshot(self):
        record = reel(119.5)
        original = record.copy()
        self.clock.utcnow.side_effect = [NOW, NOW + timedelta(minutes=30)]

        self.collect(record)

        self.graph.assert_called()
        self.assertEqual(record, original)
        self.save.assert_not_called()

    def test_age_uses_utc_offset(self):
        record = {"reel_id": "123", "published_at": "2026-12-14T17:30:00+05:30"}
        self.collect(record)
        self.assertEqual(record["snapshot_24h"]["age_hours"], 24)

    def test_empty_metrics_do_not_freeze_a_snapshot(self):
        self.graph.side_effect = None
        self.graph.return_value = {"data": []}
        record = reel(25)
        self.collect(record)
        self.assertIsNone(record.get("snapshot_24h"))

    def test_failed_fetch_retries_and_succeeds(self):
        record = reel(25)
        with patch.object(rb, "_fetch_insights", side_effect=RuntimeError("offline")):
            self.collect(record)
        self.assertIsNone(record.get("snapshot_24h"))
        self.collect(record)
        self.assertEqual(record["snapshot_24h"]["views"], 12)

    def test_retries_are_bounded_per_window(self):
        record = reel(25)
        with patch.object(rb, "_fetch_insights", side_effect=RuntimeError("offline")) as fetch:
            for _ in range(4):
                self.collect(record)
            self.assertEqual(fetch.call_count, 3)
        record["published_at"] = reel(73)["published_at"]
        self.collect(record)
        self.assertEqual(record["snapshot_72h"]["views"], 12)

    def test_unsupported_watch_metric_keeps_core_and_supported_metric(self):
        def reject_total(path, params):
            if TOTAL in params["metric"]:
                raise RuntimeError("unsupported metric")
            return metrics_response(path, params)

        self.graph.side_effect = reject_total
        record = reel(26)
        self.collect(record)
        snap = record["snapshot_24h"]
        self.assertEqual((snap["views"], snap[AVG]), (12, 4250))
        self.assertIsNone(snap.get(TOTAL))
