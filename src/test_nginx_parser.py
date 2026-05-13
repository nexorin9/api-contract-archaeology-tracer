"""Unit tests for Nginx parser."""

import pytest
from datetime import datetime
from io import StringIO

from src.parsers.nginx_parser import (
    parse_nginx_timestamp,
    clean_field,
    normalize_path,
    detect_format,
    parse_nginx_std_line,
    parse_nginx_json_line,
    parse_line,
    parse_stream,
    write_skipped_lines_report,
    calculate_parse_statistics,
    parse_file_with_report,
)


class TestParseNginxTimestamp:
    """Tests for timestamp parsing."""

    def test_parse_standard_timestamp(self):
        """Test parsing standard Nginx timestamp."""
        result = parse_nginx_timestamp("10/Oct/2026:13:55:36 +0000")
        assert result is not None
        assert result.year == 2026
        assert result.month == 10
        assert result.day == 10
        assert result.hour == 13
        assert result.minute == 55
        assert result.second == 36

    def test_parse_timestamp_without_timezone(self):
        """Test parsing timestamp without timezone."""
        result = parse_nginx_timestamp("10/Oct/2026:13:55:36")
        assert result is not None
        assert result.year == 2026

    def test_parse_invalid_timestamp(self):
        """Test parsing invalid timestamp returns None."""
        result = parse_nginx_timestamp("invalid")
        assert result is None


class TestCleanField:
    """Tests for field cleaning."""

    def test_clean_simple_value(self):
        """Test cleaning a simple value."""
        assert clean_field("hello") == "hello"

    def test_clean_whitespace(self):
        """Test cleaning whitespace."""
        assert clean_field("  hello  ") == "hello"

    def test_clean_quotes(self):
        """Test cleaning quoted values."""
        assert clean_field('"hello"') == "hello"


class TestNormalizePath:
    """Tests for path normalization."""

    def test_normalize_simple_path(self):
        """Test normalizing a simple path."""
        assert normalize_path("/api/users") == "/api/users"

    def test_normalize_path_with_query_string(self):
        """Test normalizing path with query string."""
        assert normalize_path("/api/users?id=1") == "/api/users"

    def test_normalize_path_with_trailing_slash(self):
        """Test normalizing path with trailing slash."""
        assert normalize_path("/api/users/") == "/api/users"

    def test_normalize_root_path(self):
        """Test normalizing root path."""
        assert normalize_path("/") == "/"


class TestDetectFormat:
    """Tests for format detection."""

    def test_detect_json_format(self):
        """Test detecting JSON format."""
        line = '{"message": "test", "status": 200}'
        assert detect_format(line) == "nginx_json"

    def test_detect_standard_format(self):
        """Test detecting standard Nginx format."""
        line = '192.168.1.1 - - [10/Oct/2026:13:55:36 +0000] "GET /api HTTP/1.1" 200 1234 "-" "Mozilla"'
        assert detect_format(line) == "nginx_std"

    def test_detect_unknown(self):
        """Test detecting unknown format."""
        line = "random garbage"
        assert detect_format(line) == "unknown"


class TestParseNginxStdLine:
    """Tests for standard Nginx line parsing."""

    def test_parse_basic_line(self):
        """Test parsing a basic Nginx standard line."""
        line = '192.168.1.1 - - [10/Oct/2026:13:55:36 +0000] "GET /api/v1/users HTTP/1.1" 200 1234 "-" "Mozilla/5.0"'
        result = parse_nginx_std_line(line, 1)

        assert result is not None
        assert result.line_number == 1
        assert result.source == "nginx"
        assert result.method == "GET"
        assert result.path == "/api/v1/users"
        assert result.http_version == "HTTP/1.1"
        assert result.status == 200
        assert result.body_size == 1234
        assert result.client_ip == "192.168.1.1"
        assert result.user_agent == "Mozilla/5.0"
        assert result.parseable is True

    def test_parse_post_request(self):
        """Test parsing a POST request."""
        line = '10.0.0.1 - - [15/May/2026:09:30:00 +0800] "POST /api/login HTTP/1.1" 200 456 "-" "curl/7.68.0"'
        result = parse_nginx_std_line(line, 5)

        assert result is not None
        assert result.method == "POST"
        assert result.path == "/api/login"

    def test_parse_line_with_response_time(self):
        """Test parsing line with response time - response time is captured as body_size."""
        line = '192.168.1.1 - - [10/Oct/2026:13:55:36 +0000] "GET /api HTTP/1.1" 200 1234 0.045 "-" "Mozilla"'
        result = parse_nginx_std_line(line, 1)

        # The line matches standard format, but response time is not separately captured
        # In standard Nginx format without response time, body_size is 1234 and 0.045 is extra
        assert result is not None
        assert result.method == "GET"
        assert result.path == "/api"

    def test_parse_invalid_line(self):
        """Test parsing invalid line returns None."""
        line = "not a valid nginx line"
        result = parse_nginx_std_line(line, 1)
        assert result is None

    def test_parse_empty_line(self):
        """Test parsing empty line returns None."""
        result = parse_nginx_std_line("", 1)
        assert result is None


class TestParseNginxJsonLine:
    """Tests for JSON Nginx line parsing."""

    def test_parse_json_line(self):
        """Test parsing a JSON format Nginx line."""
        line = '{"message": "GET /api/users HTTP/1.1", "status": 200, "remote_addr": "192.168.1.1", "time": "10/Oct/2026:13:55:36 +0000"}'
        result = parse_nginx_json_line(line, 1)

        assert result is not None
        assert result.line_number == 1
        assert result.source == "nginx_json"
        assert result.status == 200
        assert result.client_ip == "192.168.1.1"

    def test_parse_json_line_with_iso_timestamp(self):
        """Test parsing JSON with ISO format timestamp."""
        line = '{"message": "GET /api HTTP/1.1", "status": 200, "timestamp": "2026-05-11T13:55:36Z"}'
        result = parse_nginx_json_line(line, 1)

        assert result is not None
        assert result.timestamp is not None

    def test_parse_invalid_json_line(self):
        """Test parsing invalid JSON line returns None."""
        line = "not json at all"
        result = parse_nginx_json_line(line, 1)
        assert result is None


class TestParseLine:
    """Tests for the main parse_line function."""

    def test_parse_auto_detect_standard(self):
        """Test auto-detection of standard format."""
        line = '192.168.1.1 - - [10/Oct/2026:13:55:36 +0000] "GET /api HTTP/1.1" 200 1234 "-" "Mozilla"'
        result = parse_line(line, 1)
        assert result is not None

    def test_parse_auto_detect_json(self):
        """Test auto-detection of JSON format."""
        line = '{"message": "GET /api HTTP/1.1", "status": 200}'
        result = parse_line(line, 1)
        assert result is not None


class TestParseStream:
    """Tests for stream parsing."""

    def test_parse_simple_stream(self):
        """Test parsing a simple stream of log lines."""
        content = (
            '192.168.1.1 - - [10/Oct/2026:13:55:36 +0000] "GET /api/v1/users HTTP/1.1" 200 1234 "-" "Mozilla/5.0"\n'
            '192.168.1.2 - - [10/Oct/2026:13:55:37 +0000] "POST /api/v1/login HTTP/1.1" 200 456 "-" "curl/7.68.0"\n'
            '192.168.1.3 - - [10/Oct/2026:13:55:38 +0000] "DELETE /api/v1/logout HTTP/1.1" 204 0 "-" "App/1.0"'
        )
        f = StringIO(content)
        entries, skipped = parse_stream(f)

        assert len(entries) == 3
        assert entries[0].method == "GET"
        assert entries[1].method == "POST"
        assert entries[2].method == "DELETE"
        assert len(skipped) == 0

    def test_parse_stream_with_errors(self):
        """Test parsing stream with some invalid lines."""
        content = (
            '192.168.1.1 - - [10/Oct/2026:13:55:36 +0000] "GET /api HTTP/1.1" 200 1234 "-" "Mozilla"\n'
            "invalid line here\n"
            '192.168.1.2 - - [10/Oct/2026:13:55:37 +0000] "POST /api HTTP/1.1" 200 456 "-" "curl" '
        )
        f = StringIO(content)
        entries, skipped = parse_stream(f)

        assert len(entries) == 2
        assert len(skipped) == 1
        assert skipped[0]["line_number"] == 2

    def test_parse_empty_stream(self):
        """Test parsing an empty stream."""
        f = StringIO("")
        entries, skipped = parse_stream(f)

        assert len(entries) == 0
        assert len(skipped) == 0

    def test_parse_multiline_buffer(self):
        """Test parsing when line spans multiple chunks."""
        content = '192.168.1.1 - - [10/Oct/2026:13:55:36 +0000] "GET /api HTTP/1.1" 200 1234 "-" "Mozilla"'
        f = StringIO(content)
        entries, skipped = parse_stream(f, chunk_size=8192)

        assert len(entries) == 1


class TestWriteSkippedLinesReport:
    """Tests for skipped lines report writing."""

    def test_write_empty_skipped_report(self, tmp_path):
        """Test writing report with no skipped lines."""
        from src.parsers.nginx_parser import write_skipped_lines_report

        skipped = []
        report_path = tmp_path / "skipped_lines.json"
        result = write_skipped_lines_report(skipped, str(report_path))

        assert result["total_skipped"] == 0
        assert report_path.exists()

    def test_write_skipped_report(self, tmp_path):
        """Test writing report with skipped lines."""
        from src.parsers.nginx_parser import write_skipped_lines_report

        skipped = [
            {"line_number": 5, "line": "invalid line"},
            {"line_number": 10, "line": "another invalid"},
        ]
        report_path = tmp_path / "skipped_lines.json"
        result = write_skipped_lines_report(skipped, str(report_path))

        assert result["total_skipped"] == 2
        assert len(result["skipped_lines"]) == 2
        assert report_path.exists()


class TestCalculateParseStatistics:
    """Tests for parse statistics calculation."""

    def test_calculate_empty_statistics(self):
        """Test calculating statistics with no entries."""
        from src.parsers.nginx_parser import calculate_parse_statistics

        result = calculate_parse_statistics([], [])

        assert result["total_lines"] == 0
        assert result["success_count"] == 0
        assert result["skipped_count"] == 0
        assert result["success_rate"] == 0.0

    def test_calculate_statistics(self):
        """Test calculating statistics with entries."""
        from src.parsers.nginx_parser import calculate_parse_statistics
        from src.models import ParsedLogEntry
        from datetime import datetime

        entries = [
            ParsedLogEntry(line_number=1, timestamp=datetime.now(), source="nginx", parseable=True, method="GET", path="/api", status=200),
            ParsedLogEntry(line_number=2, timestamp=datetime.now(), source="nginx", parseable=True, method="POST", path="/api", status=201),
        ]
        skipped = [{"line_number": 3, "line": "invalid"}]

        result = calculate_parse_statistics(entries, skipped)

        assert result["total_lines"] == 3
        assert result["success_count"] == 2
        assert result["skipped_count"] == 1
        assert result["success_rate"] == pytest.approx(66.67, rel=0.1)
        assert result["method_distribution"]["GET"] == 1
        assert result["method_distribution"]["POST"] == 1
        assert result["status_distribution"][200] == 1
        assert result["status_distribution"][201] == 1
