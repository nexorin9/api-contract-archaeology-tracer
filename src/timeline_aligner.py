"""Timeline aligner - splits version tree into time windows and detects dominant versions."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional

from rich.console import Console
from rich.text import Text

from src.models import ContractVersion, ParsedLogEntry


class WindowSize(Enum):
    """Time window granularity."""

    DAY = "day"
    WEEK = "week"
    MONTH = "month"


@dataclass
class TimeWindow:
    """A time window containing version statistics."""

    window_id: str
    start: datetime
    end: datetime
    window_size: WindowSize
    version_counts: dict[str, int]  # hash -> count
    total_entries: int
    major_version_hash: Optional[str]
    minor_version_hashes: list[str]


class TimelineAligner:
    """Splits version tree into time windows and detects dominant versions."""

    def __init__(self, window_size: WindowSize = WindowSize.DAY):
        self.window_size = window_size
        self.windows: list[TimeWindow] = []
        self._version_switch_points: list[tuple[datetime, str, str]] = []

    def split_into_windows(
        self,
        versions: list[ContractVersion],
        entries: Optional[list[ParsedLogEntry]] = None,
    ) -> list[TimeWindow]:
        """Split versions into time windows based on configured granularity."""
        self.windows = []

        if not versions:
            return self.windows

        # Collect all timestamps
        all_timestamps: list[datetime] = []
        for v in versions:
            if v.timestamp_start:
                all_timestamps.append(v.timestamp_start)
            if v.timestamp_end:
                all_timestamps.append(v.timestamp_end)

        if not all_timestamps:
            return self.windows

        # Determine global time range
        min_ts = min(all_timestamps)
        max_ts = max(all_timestamps)

        # Generate window boundaries
        window_boundaries = self._generate_boundaries(min_ts, max_ts)

        # Assign versions to windows
        for i, (win_start, win_end) in enumerate(window_boundaries):
            window_id = f"{win_start.strftime('%Y%m%d')}_{self.window_size.value}"

            # Count versions in this window
            version_counts: dict[str, int] = defaultdict(int)
            window_entries = 0

            for v in versions:
                if self._version_in_window(v, win_start, win_end):
                    version_counts[v.hash] += v.sample_count
                    window_entries += v.sample_count

            if version_counts:
                # Determine major and minor versions
                major_hash, minor_hashes = self._detect_major_minor(version_counts)

                window = TimeWindow(
                    window_id=window_id,
                    start=win_start,
                    end=win_end,
                    window_size=self.window_size,
                    version_counts=dict(version_counts),
                    total_entries=window_entries,
                    major_version_hash=major_hash,
                    minor_version_hashes=minor_hashes,
                )
                self.windows.append(window)

        # Detect version switch points
        self._detect_switch_points()

        return self.windows

    def _generate_boundaries(
        self, start: datetime, end: datetime
    ) -> list[tuple[datetime, datetime]]:
        """Generate time window boundaries based on granularity."""
        boundaries: list[tuple[datetime, datetime]] = []
        current = self._align_to_window_start(start)

        while current < end:
            next_current = self._next_window_start(current)
            boundaries.append((current, next_current))
            current = next_current

        return boundaries

    def _align_to_window_start(self, dt: datetime) -> datetime:
        """Align datetime to the start of a time window."""
        if self.window_size == WindowSize.DAY:
            return dt.replace(hour=0, minute=0, second=0, microsecond=0)
        elif self.window_size == WindowSize.WEEK:
            # Align to Monday
            days_to_monday = dt.weekday()
            monday = dt - timedelta(days=days_to_monday)
            return monday.replace(hour=0, minute=0, second=0, microsecond=0)
        else:  # MONTH
            return dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def _next_window_start(self, current: datetime) -> datetime:
        """Get the start of the next time window."""
        if self.window_size == WindowSize.DAY:
            return current + timedelta(days=1)
        elif self.window_size == WindowSize.WEEK:
            return current + timedelta(weeks=1)
        else:  # MONTH
            # Simple month increment
            month = current.month + 1
            year = current.year
            if month > 12:
                month = 1
                year += 1
            try:
                return current.replace(year=year, month=month, day=1, hour=0, minute=0, second=0, microsecond=0)
            except ValueError:
                # Handle edge case like Feb 30 -> Mar 1
                return datetime(year=year, month=month, day=1, hour=0, minute=0, second=0, microsecond=0)

    def _version_in_window(
        self, version: ContractVersion, win_start: datetime, win_end: datetime
    ) -> bool:
        """Check if a version falls within a time window."""
        if not version.timestamp_start:
            return False
        return win_start <= version.timestamp_start < win_end

    def _detect_major_minor(
        self, version_counts: dict[str, int]
    ) -> tuple[Optional[str], list[str]]:
        """Detect major version (>80% of entries) and minor versions."""
        if not version_counts:
            return None, []

        total = sum(version_counts.values())
        if total == 0:
            return None, []

        # Sort by count descending
        sorted_versions = sorted(
            version_counts.items(), key=lambda x: x[1], reverse=True
        )

        major_hash = None
        minor_hashes = []

        for hash_val, count in sorted_versions:
            ratio = count / total
            if ratio > 0.8 and major_hash is None:
                major_hash = hash_val
            else:
                minor_hashes.append(hash_val)

        return major_hash, minor_hashes

    def _detect_switch_points(self) -> None:
        """Detect major version switch points across windows."""
        self._version_switch_points = []

        if len(self.windows) < 2:
            return

        for i in range(1, len(self.windows)):
            prev_window = self.windows[i - 1]
            curr_window = self.windows[i]

            if (
                prev_window.major_version_hash
                and curr_window.major_version_hash
                and prev_window.major_version_hash != curr_window.major_version_hash
            ):
                self._version_switch_points.append(
                    (
                        curr_window.start,
                        prev_window.major_version_hash,
                        curr_window.major_version_hash,
                    )
                )

    def get_switch_points(self) -> list[tuple[datetime, str, str]]:
        """Get detected version switch points (time, from_hash, to_hash)."""
        return self._version_switch_points

    def get_window_summary(self) -> list[dict]:
        """Get a summary of each window for CLI output."""
        summaries = []
        for w in self.windows:
            major_count = (
                w.version_counts.get(w.major_version_hash, 0)
                if w.major_version_hash
                else 0
            )
            summaries.append(
                {
                    "window_id": w.window_id,
                    "start": w.start.isoformat(),
                    "end": w.end.isoformat(),
                    "major_hash": w.major_version_hash,
                    "major_count": major_count,
                    "total_entries": w.total_entries,
                    "minor_count": len(w.minor_version_hashes),
                }
            )
        return summaries

    def generate_ascii_timeline(
        self,
        versions: list[ContractVersion],
        use_color: bool = True,
        show_minor: bool = False,
    ) -> str:
        """Generate ASCII timeline graph similar to git log --graph.

        Args:
            versions: List of contract versions to display
            use_color: Whether to use Rich colored output
            show_minor: Whether to show minor versions

        Returns:
            ASCII representation of the version timeline
        """
        if not versions:
            return "[No versions to display]"

        # Sort versions by start timestamp
        sorted_versions = sorted(versions, key=lambda v: v.timestamp_start)

        # Build timeline rows
        lines: list[str] = []
        console = Console(force_terminal=False)

        for i, version in enumerate(sorted_versions):
            # Check if this is a switch point
            is_switch = any(
                sp[0] == version.timestamp_start
                for sp in self._version_switch_points
            )

            # Format time window
            time_str = version.timestamp_start.strftime("%Y-%m-%d %H:%M")
            hash_short = version.hash[:6] if version.hash else "??????"
            field_count = version.field_count()
            sample_count = version.sample_count

            # Build the version line
            if use_color:
                # Use Rich for colored output
                if is_switch:
                    line = f"[*] {time_str}  {hash_short}  ({field_count} fields, {sample_count} samples) [SWITCH]"
                else:
                    line = f"├── {time_str}  {hash_short}  ({field_count} fields, {sample_count} samples)"
            else:
                if is_switch:
                    line = f"*  {time_str}  {hash_short}  ({field_count} fields, {sample_count} samples) [SWITCH]"
                else:
                    line = f"|  {time_str}  {hash_short}  ({field_count} fields, {sample_count} samples)"

            lines.append(line)

            # Add minor versions for this window if requested
            if show_minor:
                for w in self.windows:
                    if w.start <= version.timestamp_start < w.end:
                        for minor_hash in w.minor_version_hashes:
                            minor_count = w.version_counts.get(minor_hash, 0)
                            lines.append(f"│   └── {minor_hash[:6]}  ({minor_count} samples)")
                        break

        return "\n".join(lines)

    def generate_rich_timeline(self, versions: list[ContractVersion]) -> Text:
        """Generate a Rich-formatted text for colored CLI timeline.

        Args:
            versions: List of contract versions to display

        Returns:
            Rich Text object with styling
        """
        from rich.console import Console
        from rich.text import Text

        if not versions:
            return Text("[No versions to display]", style="dim")

        sorted_versions = sorted(versions, key=lambda v: v.timestamp_start)
        text = Text()

        switch_hashes = {sp[1] for sp in self._version_switch_points}
        switch_hashes.update({sp[2] for sp in self._version_switch_points})

        for i, version in enumerate(sorted_versions):
            is_switch = version.hash in switch_hashes
            time_str = version.timestamp_start.strftime("%Y-%m-%d %H:%M")
            hash_short = version.hash[:6] if version.hash else "??????"
            field_count = version.field_count()
            sample_count = version.sample_count

            # Prefix based on position
            if i == 0:
                prefix = Text("● ", style="bold green")
            else:
                prefix = Text("├─ ", style="dim")

            # Version info
            if is_switch:
                version_text = Text(
                    f"{time_str}  {hash_short}  ({field_count}f, {sample_count}s)",
                    style="bold yellow",
                )
                switch_marker = Text(" ◀ SWITCH", style="bold red")
                text.append(prefix)
                text.append(version_text)
                text.append(switch_marker)
                text.append("\n")
            else:
                version_text = Text(
                    f"{time_str}  {hash_short}  ({field_count}f, {sample_count}s)\n",
                    style="cyan",
                )
                text.append(prefix)
                text.append(version_text)

        return text
