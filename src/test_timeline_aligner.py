"""Tests for timeline_aligner module."""

import pytest
from datetime import datetime, timedelta

from src.models import ContractVersion, FieldSnapshot, FieldType
from src.timeline_aligner import TimelineAligner, WindowSize, TimeWindow


def make_version(
    hash_val: str,
    start: datetime,
    end: datetime,
    fields: list[FieldSnapshot],
    sample_count: int = 1,
) -> ContractVersion:
    """Helper to create a ContractVersion."""
    return ContractVersion(
        hash=hash_val,
        timestamp_start=start,
        timestamp_end=end,
        fields=fields,
        sample_count=sample_count,
        confidence=0.9,
        parent_hashes=[],
        children_hashes=[],
    )


def make_field(path: str, ftype: FieldType = FieldType.STRING) -> FieldSnapshot:
    """Helper to create a FieldSnapshot."""
    return FieldSnapshot(
        path=path,
        field_type=ftype,
        optional=False,
        frequency=1.0,
        sample_values=[],
        nested_fields=[],
    )


class TestWindowSize:
    """Tests for WindowSize enum."""

    def test_window_size_values(self):
        """WindowSize should have day, week, month values."""
        assert WindowSize.DAY.value == "day"
        assert WindowSize.WEEK.value == "week"
        assert WindowSize.MONTH.value == "month"


class TestTimeWindow:
    """Tests for TimeWindow dataclass."""

    def test_time_window_creation(self):
        """TimeWindow should store all fields correctly."""
        window = TimeWindow(
            window_id="20260101_day",
            start=datetime(2026, 1, 1),
            end=datetime(2026, 1, 2),
            window_size=WindowSize.DAY,
            version_counts={"abc123": 10, "def456": 3},
            total_entries=13,
            major_version_hash="abc123",
            minor_version_hashes=["def456"],
        )

        assert window.window_id == "20260101_day"
        assert window.major_version_hash == "abc123"
        assert len(window.minor_version_hashes) == 1
        assert window.total_entries == 13


class TestTimelineAligner:
    """Tests for TimelineAligner class."""

    def test_align_to_window_start_day(self):
        """Day window should align to midnight."""
        aligner = TimelineAligner(WindowSize.DAY)
        dt = datetime(2026, 3, 15, 14, 30, 45)
        aligned = aligner._align_to_window_start(dt)
        assert aligned == datetime(2026, 3, 15, 0, 0, 0)

    def test_align_to_window_start_week(self):
        """Week window should align to Monday midnight."""
        aligner = TimelineAligner(WindowSize.WEEK)
        # Wednesday March 18, 2026
        dt = datetime(2026, 3, 18, 14, 30, 45)
        aligned = aligner._align_to_window_start(dt)
        # Should be Monday March 16, 2026
        assert aligned == datetime(2026, 3, 16, 0, 0, 0)

    def test_align_to_window_start_month(self):
        """Month window should align to 1st of month."""
        aligner = TimelineAligner(WindowSize.MONTH)
        dt = datetime(2026, 3, 15, 14, 30, 45)
        aligned = aligner._align_to_window_start(dt)
        assert aligned == datetime(2026, 3, 1, 0, 0, 0)

    def test_split_into_windows_empty(self):
        """Split with no versions returns empty list."""
        aligner = TimelineAligner(WindowSize.DAY)
        windows = aligner.split_into_windows([])
        assert windows == []

    def test_split_into_windows_single_version(self):
        """Single version should create one window."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields = [make_field("user_id")]
        version = make_version(
            "hash1",
            datetime(2026, 1, 15, 10, 0),
            datetime(2026, 1, 15, 12, 0),
            fields,
            sample_count=5,
        )
        windows = aligner.split_into_windows([version])
        assert len(windows) == 1
        assert windows[0].major_version_hash == "hash1"
        assert windows[0].total_entries == 5

    def test_split_into_windows_multiple_versions_same_day(self):
        """Multiple versions on same day should be grouped."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields1 = [make_field("user_id")]
        fields2 = [make_field("user_name")]

        v1 = make_version(
            "hash1",
            datetime(2026, 1, 15, 10, 0),
            datetime(2026, 1, 15, 11, 0),
            fields1,
            sample_count=9,
        )
        v2 = make_version(
            "hash2",
            datetime(2026, 1, 15, 14, 0),
            datetime(2026, 1, 15, 15, 0),
            fields2,
            sample_count=1,
        )

        windows = aligner.split_into_windows([v1, v2])

        # Both should be in the same day window
        assert len(windows) >= 1
        # hash1 has 9 samples > 80% of 10 total -> major
        window = windows[0]
        assert window.major_version_hash == "hash1"

    def test_split_into_windows_different_days(self):
        """Versions on different days should create separate windows."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields1 = [make_field("user_id")]
        fields2 = [make_field("user_name")]

        v1 = make_version(
            "hash1",
            datetime(2026, 1, 15, 10, 0),
            datetime(2026, 1, 15, 12, 0),
            fields1,
            sample_count=5,
        )
        v2 = make_version(
            "hash2",
            datetime(2026, 1, 16, 10, 0),
            datetime(2026, 1, 16, 12, 0),
            fields2,
            sample_count=5,
        )

        windows = aligner.split_into_windows([v1, v2])
        assert len(windows) == 2

    def test_major_version_detection(self):
        """Major version should be detected at >80% threshold."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields = [make_field("field1")]

        v1 = make_version("hash1", datetime(2026, 1, 15, 10, 0), datetime(2026, 1, 15, 11, 0), fields, sample_count=9)
        v2 = make_version("hash2", datetime(2026, 1, 15, 14, 0), datetime(2026, 1, 15, 15, 0), fields, sample_count=1)

        windows = aligner.split_into_windows([v1, v2])
        assert len(windows) == 1
        assert windows[0].major_version_hash == "hash1"
        assert "hash2" in windows[0].minor_version_hashes

    def test_switch_point_detection(self):
        """Version switch should be detected when major changes."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields1 = [make_field("user_id")]
        fields2 = [make_field("user_name")]

        v1 = make_version(
            "hash1",
            datetime(2026, 1, 15, 10, 0),
            datetime(2026, 1, 15, 18, 0),
            fields1,
            sample_count=10,
        )
        v2 = make_version(
            "hash2",
            datetime(2026, 1, 16, 10, 0),
            datetime(2026, 1, 16, 18, 0),
            fields2,
            sample_count=10,
        )

        aligner.split_into_windows([v1, v2])
        switch_points = aligner.get_switch_points()

        assert len(switch_points) == 1
        ts, from_hash, to_hash = switch_points[0]
        assert from_hash == "hash1"
        assert to_hash == "hash2"

    def test_no_switch_point_when_same_major(self):
        """No switch point when major version stays the same."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields = [make_field("user_id")]

        # Same hash but different time windows
        v1 = make_version(
            "hash1",
            datetime(2026, 1, 15, 10, 0),
            datetime(2026, 1, 15, 18, 0),
            fields,
            sample_count=10,
        )
        v2 = make_version(
            "hash1",
            datetime(2026, 1, 16, 10, 0),
            datetime(2026, 1, 16, 18, 0),
            fields,
            sample_count=10,
        )

        aligner.split_into_windows([v1, v2])
        switch_points = aligner.get_switch_points()

        assert len(switch_points) == 0

    def test_get_window_summary(self):
        """Window summary should contain key info."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields = [make_field("user_id")]

        version = make_version(
            "hash123456",
            datetime(2026, 1, 15, 10, 0),
            datetime(2026, 1, 15, 18, 0),
            fields,
            sample_count=10,
        )

        aligner.split_into_windows([version])
        summary = aligner.get_window_summary()

        assert len(summary) == 1
        assert summary[0]["major_hash"] == "hash123456"
        assert summary[0]["major_count"] == 10
        assert summary[0]["total_entries"] == 10

    def test_generate_ascii_timeline_empty(self):
        """ASCII timeline with no versions returns placeholder."""
        aligner = TimelineAligner(WindowSize.DAY)
        result = aligner.generate_ascii_timeline([])
        assert "[No versions to display]" in result

    def test_generate_ascii_timeline_single_version(self):
        """ASCII timeline with single version."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields = [make_field("user_id")]

        version = make_version(
            "abc123def456",
            datetime(2026, 1, 15, 10, 0),
            datetime(2026, 1, 15, 18, 0),
            fields,
            sample_count=10,
        )

        result = aligner.generate_ascii_timeline([version], use_color=False)
        assert "abc123" in result
        assert "2026-01-15 10:00" in result

    def test_generate_ascii_timeline_with_switch_point(self):
        """ASCII timeline marks switch points."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields1 = [make_field("user_id")]
        fields2 = [make_field("user_name")]

        v1 = make_version(
            "hash111",
            datetime(2026, 1, 15, 10, 0),
            datetime(2026, 1, 15, 18, 0),
            fields1,
            sample_count=10,
        )
        v2 = make_version(
            "hash222",
            datetime(2026, 1, 16, 10, 0),
            datetime(2026, 1, 16, 18, 0),
            fields2,
            sample_count=10,
        )

        aligner.split_into_windows([v1, v2])
        # Verify switch point was detected
        switch_points = aligner.get_switch_points()
        assert len(switch_points) == 1

        result = aligner.generate_ascii_timeline([v1, v2], use_color=False)
        # Both versions should be in output
        assert "hash111" in result or "hash11" in result
        assert "hash222" in result or "hash22" in result

    def test_generate_rich_timeline_empty(self):
        """Rich timeline with no versions returns dim placeholder."""
        aligner = TimelineAligner(WindowSize.DAY)
        result = aligner.generate_rich_timeline([])
        assert "[No versions to display]" in str(result)

    def test_generate_rich_timeline_single_version(self):
        """Rich timeline generates Text object."""
        aligner = TimelineAligner(WindowSize.DAY)
        fields = [make_field("user_id")]

        version = make_version(
            "abc123def456",
            datetime(2026, 1, 15, 10, 0),
            datetime(2026, 1, 15, 18, 0),
            fields,
            sample_count=10,
        )

        result = aligner.generate_rich_timeline([version])
        # Rich Text object, check it has content
        assert result is not None
        assert len(result) > 0
