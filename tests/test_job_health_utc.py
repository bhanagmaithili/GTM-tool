"""System health times say they are UTC, so a viewer in India doesn't see every job as last run about six hours ago."""
import unittest
from datetime import datetime, timedelta, timezone

from app.api.v1.endpoints.admin_health import utc_iso


class UtcIsoTests(unittest.TestCase):
    def test_a_naive_database_time_gets_a_utc_offset(self):
        self.assertEqual(utc_iso(datetime(2026, 11, 16, 6, 0, 0)), "2026-11-16T06:00:00+00:00")

    def test_an_aware_time_is_converted_to_utc(self):
        ist = timezone(timedelta(hours=5, minutes=30))
        self.assertEqual(utc_iso(datetime(2026, 11, 16, 11, 30, tzinfo=ist)), "2026-11-16T06:00:00+00:00")

    def test_nothing_stays_nothing(self):
        self.assertIsNone(utc_iso(None))

    def test_a_browser_reads_it_as_the_same_instant_in_any_zone(self):
        parsed = datetime.fromisoformat(utc_iso(datetime(2026, 11, 16, 6, 0, 0)))
        self.assertEqual(parsed.utcoffset(), timedelta(0))


if __name__ == "__main__":
    unittest.main()
