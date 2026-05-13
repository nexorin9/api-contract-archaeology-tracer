"""Tests for Kong parser."""

from datetime import datetime
from io import StringIO

import pytest

from src.parsers.kong_parser import (
    detect_kong_format,
    parse_kong_timestamp,
    parse_kong_json_line,
    parse_stream,
    extract_latency,
    clean_field,
)


class TestKongTimestamp:
    """Tests for timestamp parsing."""

    def test_iso_format(self):
        """Test ISO format timestamp parsing."""
        ts = parse_kong_timestamp("2026-05-11T13:55:36Z")
        assert ts is not None
        assert ts.year == 2026
        assert ts.month == 5
        assert ts.day == 11

    def test_iso_format_with_timezone(self):
        """Test ISO format with timezone."""
        ts = parse_kong_timestamp("2026-05-11T13:55:36+08:00")
        assert ts is not None
        assert ts.tzinfo is None  # Normalized to no tz

    def test_unix_timestamp_seconds(self):
        """Test unix timestamp in seconds."""
        ts = parse_kong_timestamp("1715432136")
        assert ts is not None
        assert ts.year == 2024

    def test_unix_timestamp_milliseconds(self):
        """Test unix timestamp in milliseconds."""
        ts = parse_kong_timestamp("1715432136000")
        assert ts is not None
        assert ts.year == 2024

    def test_invalid_timestamp(self):
        """Test invalid timestamp returns None."""
        ts = parse_kong_timestamp("invalid")
        assert ts is None


class TestCleanField:
    """Tests for field cleaning."""

    def test_none_value(self):
        """Test None value returns empty string."""
        assert clean_field(None) == ""

    def test_string_value(self):
        """Test string value is stripped."""
        assert clean_field("  hello  ") == "hello"
        assert clean_field('"hello"') == "hello"

    def test_numeric_value(self):
        """Test numeric value is converted to string."""
        assert clean_field(123) == "123"
        assert clean_field(45.67) == "45.67"


class TestLatencyExtraction:
    """Tests for latency extraction."""

    def test_latency_dict(self):
        """Test latency as dict."""
        proxy, upstream = extract_latency({
            "latency": {"proxy": 125, "upstream": 80}
        })
        assert proxy == 125
        assert upstream == 80

    def test_latency_number(self):
        """Test latency as single number."""
        proxy, upstream = extract_latency({"latency": 125})
        assert proxy == 125
        assert upstream is None

    def test_kong_headers(self):
        """Test latency from Kong headers."""
        proxy, upstream = extract_latency({
            "X-Kong-Proxy-Latency": "50",
            "X-Kong-Upstream-Latency": "30"
        })
        assert proxy == 50.0
        assert upstream == 30.0


class TestDetectKongFormat:
    """Tests for Kong format detection."""

    def test_detects_kong_with_request_id(self):
        """Test detection of Kong JSON with request_id."""
        line = '{"request_id": "abc123", "route": "/api/test", "latency": {"proxy": 50}}'
        assert detect_kong_format(line) is True

    def test_detects_kong_with_service(self):
        """Test detection of Kong JSON with service."""
        line = '{"service": "my-service", "consumer": "test-user"}'
        assert detect_kong_format(line) is True

    def test_detects_kong_with_kong_header(self):
        """Test detection with X-Kong header."""
        line = '{"X-Kong-Proxy-Latency": "50", "method": "GET"}'
        assert detect_kong_format(line) is True

    def test_rejects_non_kong_json(self):
        """Test rejection of non-Kong JSON."""
        line = '{"message": "hello", "level": "info"}'
        assert detect_kong_format(line) is False

    def test_rejects_empty_line(self):
        """Test rejection of empty line."""
        assert detect_kong_format("") is False
        assert detect_kong_format("   ") is False


class TestParseKongJsonLine:
    """Tests for Kong JSON line parsing."""

    def test_basic_kong_entry(self):
        """Test parsing a basic Kong log entry."""
        line = '''{"timestamp": "2026-05-11T13:55:36Z", "method": "GET", "path": "/api/v1/users", "status": 200, "route": "/api/v1/users", "service": "user-service", "consumer": "test-consumer", "latency": {"proxy": 125, "upstream": 80}, "client_ip": "192.168.1.100"}'''

        entry = parse_kong_json_line(line, 1)
        assert entry is not None
        assert entry.method == "GET"
        assert entry.path == "/api/v1/users"
        assert entry.status == 200
        assert entry.route == "/api/v1/users"
        assert entry.service == "user-service"
        assert entry.consumer == "test-consumer"
        assert entry.response_time == 125
        assert entry.upstream_latency == 80
        assert entry.client_ip == "192.168.1.100"
        assert entry.source == "kong"

    def test_kong_entry_with_request_body(self):
        """Test parsing Kong entry with JSON body."""
        line = '''{"timestamp": "2026-05-11T13:55:36Z", "method": "POST", "path": "/api/v1/users", "status": 201, "request_body": {"username": "test", "email": "test@example.com"}, "client_ip": "10.0.0.1"}'''

        entry = parse_kong_json_line(line, 1)
        assert entry is not None
        assert entry.method == "POST"
        assert entry.request_body is not None
        assert entry.request_body["username"] == "test"
        assert entry.request_body["email"] == "test@example.com"

    def test_kong_entry_with_request_id(self):
        """Test parsing Kong entry with request ID."""
        line = '''{"timestamp": "2026-05-11T13:55:36Z", "request_id": "req-abc123xyz", "method": "GET", "path": "/api/test", "status": 200}'''

        entry = parse_kong_json_line(line, 1)
        assert entry is not None
        assert entry.request_id == "req-abc123xyz"

    def test_kong_entry_with_headers(self):
        """Test parsing Kong entry with headers."""
        line = '''{"timestamp": "2026-05-11T13:55:36Z", "method": "GET", "path": "/api/test", "status": 200, "headers": {"content-type": "application/json", "authorization": "Bearer token"}}'''

        entry = parse_kong_json_line(line, 1)
        assert entry is not None
        assert entry.request_headers is not None

    def test_kong_entry_unix_timestamp(self):
        """Test parsing Kong entry with unix timestamp."""
        line = '''{"timestamp": 1715432136, "method": "GET", "path": "/api/test", "status": 200}'''

        entry = parse_kong_json_line(line, 1)
        assert entry is not None
        assert entry.timestamp is not None

    def test_invalid_json_returns_none(self):
        """Test that invalid JSON returns None."""
        line = "not valid json {"
        entry = parse_kong_json_line(line, 1)
        assert entry is None

    def test_empty_line_returns_none(self):
        """Test that empty line returns None."""
        entry = parse_kong_json_line("", 1)
        assert entry is None

    def test_path_query_string_normalization(self):
        """Test that query string is removed from path."""
        line = '''{"timestamp": "2026-05-11T13:55:36Z", "method": "GET", "path": "/api/users?page=1&limit=10", "status": 200}'''

        entry = parse_kong_json_line(line, 1)
        assert entry is not None
        assert entry.path == "/api/users"


class TestParseStream:
    """Tests for Kong stream parsing."""

    def test_parse_stream_basic(self):
        """Test basic stream parsing."""
        content = '''{"timestamp": "2026-05-11T13:55:36Z", "method": "GET", "path": "/api/v1/users", "status": 200, "route": "/api/v1/users", "service": "user-service"}
{"timestamp": "2026-05-11T13:55:37Z", "method": "POST", "path": "/api/v1/posts", "status": 201, "route": "/api/v1/posts", "service": "post-service"}'''

        entries, skipped = parse_stream(StringIO(content))
        assert len(entries) == 2
        assert entries[0].path == "/api/v1/users"
        assert entries[1].path == "/api/v1/posts"
        assert len(skipped) == 0

    def test_parse_stream_with_skipped_lines(self):
        """Test stream parsing with invalid lines."""
        content = '''{"timestamp": "2026-05-11T13:55:36Z", "method": "GET", "path": "/api/v1/users", "status": 200, "route": "/api/v1/users"}
not valid json line
{"timestamp": "2026-05-11T13:55:37Z", "method": "POST", "path": "/api/v1/posts", "status": 201, "route": "/api/v1/posts"}'''

        entries, skipped = parse_stream(StringIO(content))
        assert len(entries) == 2
        assert len(skipped) == 1
        assert skipped[0]["line_number"] == 2

    def test_parse_stream_empty_file(self):
        """Test parsing empty file."""
        entries, skipped = parse_stream(StringIO(""))
        assert len(entries) == 0
        assert len(skipped) == 0

    def test_parse_stream_with_whitespace(self):
        """Test stream parsing ignores whitespace."""
        content = '''
{"timestamp": "2026-05-11T13:55:36Z", "method": "GET", "path": "/api/v1/users", "status": 200, "route": "/api/v1/users"}

{"timestamp": "2026-05-11T13:55:37Z", "method": "POST", "path": "/api/v1/posts", "status": 201, "route": "/api/v1/posts"}
'''

        entries, skipped = parse_stream(StringIO(content))
        assert len(entries) == 2
