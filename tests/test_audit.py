"""Synthetic EKZ series and Recorder rows, with no customer data."""

import unittest
from datetime import date
from types import SimpleNamespace

from custom_components.ekz_audit.audit import HOUR, QUARTER, compare, slots

DAY = date(2025, 1, 14)


def reply(level, series=None, ht=None, nt=None):
    return SimpleNamespace(level=level, series_total=series, series_ht=ht, series_nt=nt)


def series(stamps, value, status="VALID", inactive=()):
    return SimpleNamespace(
        values=[
            SimpleNamespace(timestamp=stamp.strftime("%Y%m%d%H%M%S"), value=value, status=status)
            for stamp in stamps
        ],
        inactive_timestamps={stamp.strftime("%Y%m%d%H%M%S") for stamp in inactive},
    )


def recorder_rows(day, changes):
    hours = slots(day, HOUR)
    running_sum = 123.0
    result = []
    for stamp, change in zip([hours[0] - HOUR, *hours], [0, *changes], strict=True):
        running_sum += change
        result.append(
            {"start": stamp.isoformat(), "end": (stamp + HOUR).isoformat(), "sum": running_sum}
        )
    return result


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.grid = slots(DAY, QUARTER)
        self.meter = reply("DAY", series(self.grid[:1], 24))
        self.profile = reply("QUARTER_HOUR", series(self.grid, 0.25))
        self.rows = recorder_rows(DAY, [1] * 24)

    def test_cross_source_agreement(self):
        result = compare(DAY, self.meter, self.profile, self.rows)
        self.assertEqual(result["audit_status"], "match")
        self.assertEqual(result["statistics_status"], "match")
        self.assertEqual(result["mismatched_hours"], 0)
        self.assertEqual(result["daily_meter"], 24)
        self.assertEqual(result["recorded_energy"], 24)

    def test_meter_and_recorder_differences(self):
        meter = reply("DAY", series(self.grid[:1], 27))
        rows = recorder_rows(DAY, [2, 0, *([1] * 22)])
        result = compare(DAY, meter, self.profile, rows)
        self.assertEqual(result["audit_status"], "mismatch")
        self.assertEqual(result["meter_difference"], 3)
        self.assertEqual(result["statistics_status"], "mismatch")
        self.assertEqual(result["statistics_difference"], 0)
        self.assertEqual(result["mismatched_hours"], 2)

    def test_dst_days(self):
        for day, count in [(date(2025, 3, 30), 92), (date(2025, 10, 26), 100)]:
            with self.subTest(day=day):
                grid = slots(day, QUARTER)
                meter = reply("DAY", series(grid[:1], count * 0.25))
                profile = reply("QUARTER_HOUR", series(grid, 0.25))
                rows = recorder_rows(day, [1] * (count // 4))
                result = compare(day, meter, profile, rows)
                self.assertEqual(result["expected_intervals"], count)
                self.assertEqual(result["audit_status"], "match")
                self.assertEqual(result["statistics_status"], "match")

    def test_partial_profile_allows_daily_only_recorder_check(self):
        partial = reply("QUARTER_HOUR", series(self.grid[:-1], 0.25))
        result = compare(DAY, self.meter, partial, self.rows)
        self.assertEqual(result["missing_intervals"], 1)
        self.assertEqual(result["audit_status"], "incomplete")
        self.assertIsNone(result["load_profile"])
        self.assertEqual(result["statistics_status"], "daily_total_match")
        self.assertIsNone(result["mismatched_hours"])

    def test_split_tariffs_require_complete_nonduplicated_coverage(self):
        profile = reply(
            "QUARTER_HOUR",
            ht=series(self.grid[:40], 0.25, inactive=self.grid[40:]),
            nt=series(self.grid[40:], 0.25, inactive=self.grid[:40]),
        )
        self.assertEqual(compare(DAY, self.meter, profile)["audit_status"], "match")
        profile.series_nt.inactive_timestamps.clear()
        self.assertEqual(compare(DAY, self.meter, profile)["missing_intervals"], 40)

    def test_invalid_duplicate_and_nonfinite_meter(self):
        for meter in [
            reply("DAY", series(self.grid[:1] * 2, 24)),
            reply("DAY", series(self.grid[:1], float("nan"))),
            reply("DAY", series(self.grid[:1], 24, status="ESTIMATED")),
            reply("QUARTER_HOUR", series(self.grid[:1], 24)),
        ]:
            with self.subTest(meter=meter):
                self.assertEqual(compare(DAY, meter, self.profile)["audit_status"], "incomplete")

    def test_recorder_checks_require_baseline_and_contiguous_sums(self):
        variants = [
            self.rows[1:],
            self.rows[:7] + self.rows[8:],
            self.rows + self.rows[-1:],
            recorder_rows(DAY, [-1, *([1] * 23)]),
        ]
        for rows in variants:
            with self.subTest(count=len(rows)):
                result = compare(DAY, self.meter, self.profile, rows)
                self.assertEqual(result["statistics_status"], "incomplete")
                self.assertIsNone(result["recorded_energy"])
