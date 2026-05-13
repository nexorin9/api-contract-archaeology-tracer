#!/usr/bin/env python3
"""Generate sample API logs for testing with JSON body content."""

import json
from datetime import datetime, timedelta

def generate_log_with_body(method, path, body_json, timestamp, client_ip="192.168.1.1", status=200):
    """Generate a log line with JSON body in referer field (simulating body content)."""
    body_str = json.dumps(body_json)
    timestamp_str = timestamp.strftime("%d/%b/%Y:%H:%M:%S +0000")
    # Put body JSON in the referer position as a workaround for testing
    return f'{client_ip} - - [{timestamp_str}] "{method} {path} HTTP/1.1" {status} {len(body_str)} "{body_str}" "Mozilla/5.0"'

# Base time
base = datetime(2026, 5, 1, 10, 0, 0)

logs = []

# Version 1: user_id, name (5 entries)
for i in range(5):
    body = {"user_id": 100 + i, "name": f"user{i}"}
    logs.append(generate_log_with_body("POST", "/api/users", body, base + timedelta(hours=i)))

# Version 2: added email field (3 entries)
for i in range(3):
    body = {"user_id": 200 + i, "name": f"admin{i}", "email": f"admin{i}@test.com"}
    logs.append(generate_log_with_body("POST", "/api/users", body, base + timedelta(hours=10 + i)))

# Version 3: added role field (4 entries)
for i in range(4):
    body = {"user_id": 300 + i, "name": f"super{i}", "email": f"super{i}@test.com", "role": "admin"}
    logs.append(generate_log_with_body("POST", "/api/users", body, base + timedelta(hours=20 + i)))

# Write to file
with open("data/sample_nginx.log", "w", encoding="utf-8") as f:
    for log in logs:
        f.write(log + "\n")

print(f"Generated {len(logs)} log entries to data/sample_nginx.log")

# Also create log_entries.json directly with body data for build testing
# This simulates what would happen if we had a parser that extracts body content
entries = []
entry_id = 0

# Version 1 entries
for i in range(5):
    entry_id += 1
    entries.append({
        "line_number": entry_id,
        "timestamp": (base + timedelta(hours=i)).isoformat(),
        "source": "nginx",
        "parseable": True,
        "method": "POST",
        "path": "/api/users",
        "query_string": None,
        "http_version": "HTTP/1.1",
        "status": 200,
        "body_size": 33,
        "response_time": None,
        "upstream_latency": None,
        "request_id": None,
        "route": None,
        "service": None,
        "consumer": None,
        "user_agent": "Mozilla/5.0",
        "client_ip": "192.168.1.1",
        "server_ip": None,
        "request_headers": {},
        "response_headers": {},
        "request_body": {"user_id": 100 + i, "name": f"user{i}"},
        "response_body": None
    })

# Version 2 entries
for i in range(3):
    entry_id += 1
    entries.append({
        "line_number": entry_id,
        "timestamp": (base + timedelta(hours=10 + i)).isoformat(),
        "source": "nginx",
        "parseable": True,
        "method": "POST",
        "path": "/api/users",
        "query_string": None,
        "http_version": "HTTP/1.1",
        "status": 200,
        "body_size": 62,
        "response_time": None,
        "upstream_latency": None,
        "request_id": None,
        "route": None,
        "service": None,
        "consumer": None,
        "user_agent": "Mozilla/5.0",
        "client_ip": "192.168.1.1",
        "server_ip": None,
        "request_headers": {},
        "response_headers": {},
        "request_body": {"user_id": 200 + i, "name": f"admin{i}", "email": f"admin{i}@test.com"},
        "response_body": None
    })

# Version 3 entries
for i in range(4):
    entry_id += 1
    entries.append({
        "line_number": entry_id,
        "timestamp": (base + timedelta(hours=20 + i)).isoformat(),
        "source": "nginx",
        "parseable": True,
        "method": "POST",
        "path": "/api/users",
        "query_string": None,
        "http_version": "HTTP/1.1",
        "status": 200,
        "body_size": 79,
        "response_time": None,
        "upstream_latency": None,
        "request_id": None,
        "route": None,
        "service": None,
        "consumer": None,
        "user_agent": "Mozilla/5.0",
        "client_ip": "192.168.1.1",
        "server_ip": None,
        "request_headers": {},
        "response_headers": {},
        "request_body": {"user_id": 300 + i, "name": f"super{i}", "email": f"super{i}@test.com", "role": "admin"},
        "response_body": None
    })

with open("data/log_entries.json", "w", encoding="utf-8") as f:
    json.dump(entries, f, indent=2, ensure_ascii=False)

print(f"Generated {len(entries)} log entries with bodies to data/log_entries.json")