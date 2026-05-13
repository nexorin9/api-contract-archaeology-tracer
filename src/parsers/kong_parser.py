"""Kong API Gateway log parser for API Contract Archaeology Tracer."""

import json
import re
from datetime import datetime
from typing import Any, Optional

from src.models import ParsedLogEntry


def parse_kong_timestamp(timestamp_str: str) -> Optional[datetime]:
    """Parse Kong timestamp format (ISO 8601 or unix timestamp)."""
    if not timestamp_str:
        return None

    # Try ISO format first
    try:
        dt = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
        return dt.replace(tzinfo=None)
    except (ValueError, AttributeError):
        pass

    # Try unix timestamp (float or int)
    try:
        ts = float(timestamp_str)
        # Handle both seconds and milliseconds
        if ts > 1e12:  # milliseconds
            ts = ts / 1000
        return datetime.fromtimestamp(ts)
    except (ValueError, OSError):
        pass

    return None


def clean_field(value: Any) -> str:
    """Clean and normalize a field value."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip().strip('"')
    return str(value)


def extract_latency(data: dict) -> tuple[Optional[float], Optional[float]]:
    """Extract latency values from Kong log entry."""
    proxy_latency = None
    upstream_latency = None

    # Kong adds latency in milliseconds
    if "latency" in data:
        latency = data["latency"]
        if isinstance(latency, dict):
            proxy_latency = latency.get("proxy")
            upstream_latency = latency.get("upstream")
        elif isinstance(latency, (int, float)):
            proxy_latency = latency

    # Also check direct X-Kong headers
    if "X-Kong-Proxy-Latency" in data:
        try:
            proxy_latency = float(data["X-Kong-Proxy-Latency"])
        except (ValueError, TypeError):
            pass

    if "X-Kong-Upstream-Latency" in data:
        try:
            upstream_latency = float(data["X-Kong-Upstream-Latency"])
        except (ValueError, TypeError):
            pass

    return proxy_latency, upstream_latency


def parse_headers(data: dict, prefix: str = "request_") -> dict[str, str]:
    """Extract headers from Kong log entry."""
    headers = {}
    for key, value in data.items():
        if key.lower().startswith(prefix.lower()) or any(
            h in key.lower() for h in ["header", "http_"]
        ):
            if isinstance(value, str):
                headers[key.lower()] = value
    return headers


def parse_kong_json_line(line: str, line_number: int) -> Optional[ParsedLogEntry]:
    """Parse a single Kong JSON format log line."""
    line = line.strip()
    if not line:
        return None

    # Try to parse as JSON
    data = None
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict):
        return None

    # Extract timestamp
    timestamp = None
    for ts_field in ["timestamp", "started_at", "time", "@timestamp", "date"]:
        if ts_field in data:
            timestamp = parse_kong_timestamp(str(data[ts_field]))
            if timestamp:
                break

    # Extract HTTP method and path
    method = clean_field(data.get("method", data.get("request_method", "")))
    path = clean_field(data.get("path", data.get("request_uri", data.get("uri", ""))))

    # Normalize path (remove query string)
    if "?" in path:
        path = path.split("?")[0]

    # Extract status
    status = None
    if "status" in data:
        try:
            status = int(data["status"])
        except (ValueError, TypeError):
            pass

    # Extract body size
    body_size = None
    if "body_bytes_sent" in data:
        try:
            body_size = int(data["body_bytes_sent"])
        except (ValueError, TypeError):
            pass

    # Extract response time / latency
    response_time = None
    proxy_latency, upstream_latency = extract_latency(data)
    if proxy_latency is not None:
        response_time = proxy_latency

    # Extract Kong-specific fields
    request_id = clean_field(data.get("request_id", data.get("headers", {}).get("x-request-id", "")))
    route = clean_field(data.get("route", data.get("route_name", "")))
    service = clean_field(data.get("service", data.get("service_name", "")))
    consumer = clean_field(data.get("consumer", data.get("consumer_username", "")))

    # Extract client IP
    client_ip = clean_field(
        data.get("client_ip", data.get("remote_addr", data.get("ip", "")))
    )

    # Extract user agent
    user_agent = clean_field(
        data.get("user_agent", data.get("http_user_agent", data.get("headers", {}).get("user-agent", "")))
    )

    # Extract headers
    request_headers = {}
    response_headers = {}
    if "headers" in data and isinstance(data["headers"], dict):
        request_headers = {k.lower(): v for k, v in data["headers"].items()}
    elif "request_headers" in data:
        request_headers = data["request_headers"]

    # Extract request/response body
    request_body = None
    response_body = None
    if "request_body" in data:
        try:
            request_body = json.loads(data["request_body"]) if isinstance(data["request_body"], str) else data["request_body"]
        except (json.JSONDecodeError, TypeError):
            request_body = data.get("request_body")
    elif "body" in data:
        try:
            request_body = json.loads(data["body"]) if isinstance(data["body"], str) else data["body"]
        except (json.JSONDecodeError, TypeError):
            request_body = data.get("body")

    if "response_body" in data:
        try:
            response_body = json.loads(data["response_body"]) if isinstance(data["response_body"], str) else data["response_body"]
        except (json.JSONDecodeError, TypeError):
            response_body = data.get("response_body")

    # Extract Kong metadata
    kong_version = clean_field(data.get("kong_version", ""))
    api_name = clean_field(data.get("api_name", data.get("api_name", "")))

    entry = ParsedLogEntry(
        line_number=line_number,
        timestamp=timestamp,
        source="kong",
        parseable=True,
        method=method,
        path=path,
        http_version=clean_field(data.get("protocol", data.get("http_version", "HTTP/1.1"))),
        status=status,
        body_size=body_size,
        response_time=response_time,
        upstream_latency=upstream_latency,
        request_id=request_id,
        route=route,
        service=service,
        consumer=consumer,
        user_agent=user_agent,
        client_ip=client_ip,
        server_ip=clean_field(data.get("server_ip", data.get("local_ip", ""))),
        request_headers=request_headers,
        response_headers=response_headers,
        request_body=request_body,
        response_body=response_body,
    )

    return entry


def detect_kong_format(line: str) -> bool:
    """Detect if a line is Kong JSON format."""
    line = line.strip()
    if not line:
        return False

    # Kong JSON typically contains these fields
    kong_markers = [
        '"request_id"',
        '"route"',
        '"service"',
        '"consumer"',
        '"latency"',
        '"kong"',
        '"X-Kong-',
    ]

    # Quick check for common Kong fields
    for marker in kong_markers:
        if marker in line:
            try:
                json.loads(line)
                return True
            except json.JSONDecodeError:
                pass

    # Check if it's JSON with kong marker
    if line.startswith("{"):
        try:
            data = json.loads(line)
            if isinstance(data, dict):
                # Check for Kong-specific structure
                if "latency" in data or "request_id" in data or "route" in data:
                    return True
                # Check for Kong Version header
                if any(k.lower() in str(data).lower() for k in ["kong", "gateway"]):
                    return True
        except json.JSONDecodeError:
            pass

    return False


def parse_line(line: str, line_number: int) -> Optional[ParsedLogEntry]:
    """Parse a single Kong log line."""
    line = line.strip()
    if not line:
        return None

    # Try Kong JSON format
    if detect_kong_format(line):
        return parse_kong_json_line(line, line_number)

    return None


def parse_stream(input_file, chunk_size: int = 8192) -> tuple[list[ParsedLogEntry], list[dict]]:
    """
    Parse a Kong log file as a stream, yielding entries incrementally.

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
    Parse a Kong log file and generate a full report.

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