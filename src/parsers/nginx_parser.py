"""Nginx log parser for API Contract Archaeology Tracer."""

import json
import re
from datetime import datetime
from typing import Optional

from src.models import ParsedLogEntry


# Nginx standard log format regex
# Example: 192.168.1.1 - - [10/Oct/2026:13:55:36 +0000] "GET /api/v1/users HTTP/1.1" 200 1234 "-" "Mozilla/5.0"
NGINX_STD_REGEX = re.compile(
    r'(?P<ip>[\d\.]+)\s+-\s+-\s+\[(?P<timestamp>[^\]]+)\]\s+'
    r'"(?P<method>\w+)\s+(?P<path>\S+)\s+(?P<http_version>\S+)"\s+'
    r'(?P<status>\d+)\s+(?P<body_size>\S+)\s+'
    r'"(?P<referer>[^"]*)"\s+"(?P<user_agent>[^"]*)"'
)

# Alternative format without quotes around user-agent
NGINX_STD_ALT_REGEX = re.compile(
    r'(?P<ip>[\d\.]+)\s+-\s+-\s+\[(?P<timestamp>[^\]]+)\]\s+'
    r'"(?P<method>\w+)\s+(?P<path>\S+)\s+(?P<http_version>\S+)"\s+'
    r'(?P<status>\d+)\s+(?P<body_size>\d+)\s+'
    r'"(?P<referer>[^"]*)"\s+(?P<user_agent>\S+.+\S+)'
)

# Nginx JSON log format regex (when logged as JSON)
NGINX_JSON_REGEX = re.compile(r'\{.*"message":\s*"[^"]*".*\}')

# Response time in body size position (special format)
NGINX_WITH_RESPONSE_TIME_REGEX = re.compile(
    r'(?P<ip>[\d\.]+)\s+-\s+-\s+\[(?P<timestamp>[^\]]+)\]\s+'
    r'"(?P<method>\w+)\s+(?P<path>\S+)\s+(?P<http_version>\S+)"\s+'
    r'(?P<status>\d+)\s+(?P<body_size>\d+)\s+'
    r'(?P<response_time>[\d\.]+)\s+'
    r'"(?P<referer>[^"]*)"\s+"(?P<user_agent>[^"]*)"'
)


def parse_nginx_timestamp(timestamp_str: str) -> Optional[datetime]:
    """Parse Nginx timestamp format (10/Oct/2026:13:55:36 +0000)."""
    try:
        # Nginx default format: 10/Oct/2026:13:55:36 +0000
        dt = datetime.strptime(timestamp_str, "%d/%b/%Y:%H:%M:%S %z")
        return dt.replace(tzinfo=None)  # Remove timezone for consistency
    except ValueError:
        try:
            # Try without timezone
            dt = datetime.strptime(timestamp_str.split()[0], "%d/%b/%Y:%H:%M:%S")
            return dt
        except ValueError:
            return None


def clean_field(value: str) -> str:
    """Clean and normalize a field value."""
    if value is None:
        return ""
    return value.strip().strip('"')


def normalize_path(path: str) -> str:
    """Normalize URL path by removing query strings and trailing slashes."""
    path = clean_field(path)
    # Remove query string
    if "?" in path:
        path = path.split("?")[0]
    # Remove trailing slash (but keep root)
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return path


def try_parse_as_json(line: str) -> Optional[dict]:
    """Try to parse a line as JSON format."""
    # Handle JSON wrapped in log format
    try:
        data = json.loads(line)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass

    # Try to extract JSON from message field
    match = NGINX_JSON_REGEX.search(line)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return None


def parse_nginx_std_line(line: str, line_number: int) -> Optional[ParsedLogEntry]:
    """Parse a single Nginx standard format log line."""
    line = line.strip()
    if not line:
        return None

    # Try main regex first
    match = NGINX_STD_REGEX.match(line)
    if not match:
        # Try alternative regex
        match = NGINX_STD_ALT_REGEX.match(line)

    if not match:
        # Try response time format
        match = NGINX_WITH_RESPONSE_TIME_REGEX.match(line)

    if not match:
        return None

    timestamp = parse_nginx_timestamp(match.group("timestamp"))
    if timestamp is None:
        return None

    try:
        status = int(match.group("status"))
    except ValueError:
        status = None

    try:
        body_size = int(match.group("body_size"))
    except ValueError:
        body_size = None

    entry = ParsedLogEntry(
        line_number=line_number,
        timestamp=timestamp,
        source="nginx",
        parseable=True,
        method=clean_field(match.group("method")),
        path=normalize_path(match.group("path")),
        query_string=None,
        http_version=clean_field(match.group("http_version")),
        status=status,
        body_size=body_size,
        user_agent=clean_field(match.group("user_agent")),
        client_ip=clean_field(match.group("ip")),
    )

    return entry


def parse_nginx_json_line(line: str, line_number: int) -> Optional[ParsedLogEntry]:
    """Parse a single Nginx JSON format log line."""
    line = line.strip()
    if not line:
        return None

    data = try_parse_as_json(line)
    if data is None:
        return None

    # Extract timestamp
    timestamp = None
    if "time" in data:
        timestamp = parse_nginx_timestamp(data["time"])
    elif "timestamp" in data:
        try:
            timestamp = datetime.fromisoformat(data["timestamp"].replace("Z", "+00:00"))
            timestamp = timestamp.replace(tzinfo=None)
        except (ValueError, AttributeError):
            pass

    if timestamp is None:
        # Try to parse from any time-like field
        for key in ["@timestamp", "time_local", "request_time"]:
            if key in data:
                timestamp = parse_nginx_timestamp(str(data[key]))
                if timestamp:
                    break

    # Extract HTTP method and path
    method = clean_field(data.get("method", data.get("request_method", "")))
    path = normalize_path(data.get("path", data.get("request_uri", data.get("uri", ""))))

    # Extract status
    status = None
    if "status" in data:
        try:
            status = int(data["status"])
        except ValueError:
            pass

    # Extract body size
    body_size = None
    if "body_bytes_sent" in data:
        try:
            body_size = int(data["body_bytes_sent"])
        except ValueError:
            pass

    # Extract response time
    response_time = None
    if "request_time" in data:
        try:
            response_time = float(data["request_time"])
        except ValueError:
            pass

    # Extract client IP
    client_ip = clean_field(data.get("remote_addr", data.get("ip", data.get("client_ip", ""))))

    # Extract user agent
    user_agent = clean_field(data.get("http_user_agent", data.get("user_agent", "")))

    entry = ParsedLogEntry(
        line_number=line_number,
        timestamp=timestamp,
        source="nginx_json",
        parseable=True,
        method=method,
        path=path,
        http_version=clean_field(data.get("protocol", "")),
        status=status,
        body_size=body_size,
        response_time=response_time,
        user_agent=user_agent,
        client_ip=client_ip,
    )

    return entry


def detect_format(line: str) -> str:
    """Detect whether line is nginx standard or json format."""
    line = line.strip()
    if not line:
        return "unknown"

    # Check if it starts with { and looks like JSON
    if line.startswith("{") and line.endswith("}"):
        try:
            json.loads(line)
            return "nginx_json"
        except json.JSONDecodeError:
            pass

    # Check for JSON pattern anywhere in line
    if '"message":' in line or '"request":' in line:
        try:
            json.loads(line)
            return "nginx_json"
        except json.JSONDecodeError:
            pass

    # Default to standard format
    if "[" in line and "]" in line and '"' in line:
        return "nginx_std"

    return "unknown"


def parse_line(line: str, line_number: int, fmt: Optional[str] = None) -> Optional[ParsedLogEntry]:
    """Parse a single log line, auto-detecting format if not specified."""
    if fmt is None:
        fmt = detect_format(line)

    if fmt == "nginx_json":
        return parse_nginx_json_line(line, line_number)
    elif fmt == "nginx_std":
        return parse_nginx_std_line(line, line_number)
    else:
        # Try both formats
        entry = parse_nginx_std_line(line, line_number)
        if entry is None:
            entry = parse_nginx_json_line(line, line_number)
        return entry


def parse_stream(input_file, chunk_size: int = 8192) -> tuple[list[ParsedLogEntry], list[dict]]:
    """
    Parse a log file as a stream, yielding entries incrementally.

    Args:
        input_file: File object to read
        chunk_size: Size of chunks to read at a time

    Yields:
        ParsedLogEntry objects

    Returns:
        Tuple of (entries, skipped_lines info)
    """
    entries = []
    skipped_lines = []
    buffer = ""
    line_number = 0

    while True:
        chunk = input_file.read(chunk_size)
        if not chunk:
            break

        buffer += chunk
        lines = buffer.split("\n")
        buffer = lines[-1]  # Keep incomplete line in buffer

        for line in lines[:-1]:
            line_number += 1
            if not line.strip():
                continue

            entry = parse_line(line, line_number)
            if entry is not None:
                entries.append(entry)
            else:
                skipped_lines.append({
                    "line_number": line_number,
                    "line": line[:200] if len(line) > 200 else line
                })

    # Process remaining buffer
    if buffer.strip():
        line_number += 1
        entry = parse_line(buffer, line_number)
        if entry is not None:
            entries.append(entry)
        else:
            skipped_lines.append({
                "line_number": line_number,
                "line": buffer[:200] if len(buffer) > 200 else buffer
            })

    return entries, skipped_lines


def write_skipped_lines_report(skipped_lines: list[dict], output_path: str) -> dict:
    """
    Write skipped lines report to JSON file.

    Args:
        skipped_lines: List of skipped line info
        output_path: Path to output JSON file

    Returns:
        Statistics dict with total_lines, skipped_count, success_rate
    """
    import json

    total_lines = len(skipped_lines)
    report = {
        "total_skipped": total_lines,
        "skipped_lines": skipped_lines,
        "generated_at": datetime.now().isoformat()
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    return report


def calculate_parse_statistics(entries: list[ParsedLogEntry], skipped_lines: list[dict]) -> dict:
    """
    Calculate parsing statistics.

    Args:
        entries: List of successfully parsed entries
        skipped_lines: List of skipped lines

    Returns:
        Statistics dict with success_rate, total_lines, etc.
    """
    total_lines = len(entries) + len(skipped_lines)
    success_count = len(entries)
    skipped_count = len(skipped_lines)

    success_rate = (success_count / total_lines * 100) if total_lines > 0 else 0.0

    # HTTP method distribution
    method_counts = {}
    status_counts = {}
    for entry in entries:
        if entry.method:
            method_counts[entry.method] = method_counts.get(entry.method, 0) + 1
        if entry.status:
            status_counts[entry.status] = status_counts.get(entry.status, 0) + 1

    return {
        "total_lines": total_lines,
        "success_count": success_count,
        "skipped_count": skipped_count,
        "success_rate": round(success_rate, 2),
        "method_distribution": method_counts,
        "status_distribution": status_counts,
    }


def parse_file_with_report(input_path: str, output_dir: str = ".", chunk_size: int = 8192) -> dict:
    """
    Parse a log file and generate a full report.

    Args:
        input_path: Path to input log file
        output_dir: Directory for output files
        chunk_size: Size of chunks to read at a time

    Returns:
        Statistics dict
    """
    import os

    entries = []
    skipped_lines = []

    with open(input_path, "r", encoding="utf-8", errors="replace") as f:
        entries, skipped_lines = parse_stream(f, chunk_size=chunk_size)

    # Write skipped lines report
    skipped_report_path = os.path.join(output_dir, "skipped_lines.json")
    write_skipped_lines_report(skipped_lines, skipped_report_path)

    # Calculate and return statistics
    stats = calculate_parse_statistics(entries, skipped_lines)
    stats["skipped_report_path"] = skipped_report_path
    stats["entries_count"] = len(entries)

    return stats
