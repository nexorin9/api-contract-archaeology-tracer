# API Contract Archaeology Tracer

Reconstruct API contract historical versions from production logs, annotate each version's time window and valid fields, and track "who changed it first and when" like geological strata.

## Project Background

In hospital information systems, API interface contracts continuously evolve with business requirements and version iterations. When interface anomalies occur or accountability is needed, historical review is often required: when was a certain field added? Who changed it first? Having a tool to "archaeologically excavate" contract version evolution history from massive logs would greatly improve the information department's troubleshooting efficiency.

## Core Features

- **Log Parser**: Supports Nginx, Kong Gateway and other log format parsing
- **Contract Version Building**: Automatically infer contract versions based on request/response JSON structure
- **Content-Addressable Hash**: Same structure generates same hash for easy version comparison
- **Version Tree Construction**: Build git-like version Directed Acyclic Graph (DAG)
- **Timeline Alignment Engine**: Split by day/week/month time windows, detect version switching points
- **Difference Detector**: Field-level add/delete/modify comparison
- **CLI Tool**: Complete command-line interface with parse/build/diff/timeline/report subcommands
- **HTML Visualization Report**: Interactive timeline and field difference visualization

## Tech Stack

- Python 3.10+
- Pydantic (data models)
- Click (CLI)
- Rich (colored output)
- Jinja2 (templates)
- ECharts (visualization)
- SHA-256 (content addressing)

## Installation

```bash
pip install -r requirements.txt
```

## Usage

### Parse Log Files

```bash
python -m src.cli parse data/sample_nginx.log --format nginx -o parsed.json
```

### Build Contract Version Tree

```bash
python -m src.cli build parsed.json -o version_snapshots.json
```

### Compare Two Versions

```bash
python -m src.cli diff <hash_a> <hash_b> --format detailed
```

### Output Timeline

```bash
python -m src.cli timeline version_snapshots.json --window month
```

### Generate HTML Report

```bash
python -m src.cli report version_snapshots.json -o report.html
```

## Configuration

Edit `config.yaml` to modify various settings.

### Log Format Configuration

```yaml
log_format:
  nginx:
    pattern: '^(?P<ip>\S+) \S+ \S+ \[(?P<timestamp>[^\]]+)\] "(?P<method>\S+) (?P<path>\S+) \S+" (?P<status>\d+) (?P<body_size>\S+) "(?P<referer>[^"]*)" "(?P<user_agent>[^"]*)"'
    timestamp_format: "%d/%b/%Y:%H:%M:%S %z"
```

Supports custom regex patterns for matching Nginx log fields.

### Version Detection Configuration

```yaml
version_detection:
  major_version_threshold: 0.8   # Frequency > 80% considered dominant version
  min_sample_count: 2             # Minimum sample count
  hash_algorithm: "sha256"       # Content-addressable hash algorithm
```

### Timeline Configuration

```yaml
timeline:
  default_window: "day"           # Default day-based splitting
  timezone: "Asia/Shanghai"       # Timezone setting
```

Supports hour/day/week/month four window granularities.

### Difference Detection Configuration

```yaml
diff_detection:
  change_reasons:
    optional_to_required: "Specification Enhancement"
    new_field: "Interface Extension"
    type_narrowing: "Type Narrowing"
```

Automatically infer change reasons: specification enhancement, interface extension, type narrowing, field renaming, etc.

## Output Format Explanation

### parse Command Output (parsed.json)

```json
{
  "line_number": 1,
  "timestamp": "2026-05-10T10:30:00",
  "source": "nginx",
  "parseable": true,
  "method": "POST",
  "path": "/api/patient",
  "status": 200,
  "body_size": 1024,
  "response_time": 35.5,
  "client_ip": "192.168.1.100",
  "request_body": { "name": "张三", "age": 45 },
  "response_body": { "id": "P001", "success": true }
}
```

### build Command Output (version_snapshots.json)

```json
{
  "hash": "a1b2c3d4e5f6...",
  "timestamp_start": "2026-05-01T00:00:00",
  "timestamp_end": "2026-05-10T23:59:59",
  "field_count": 15,
  "sample_count": 128,
  "confidence": 0.95,
  "parent_hashes": ["previous_hash..."],
  "children_hashes": [],
  "fields": [
    {
      "path": "data.patient_id",
      "type": "string",
      "optional": false,
      "frequency": 1.0,
      "nested_fields": []
    }
  ]
}
```

### diff Command Output (Field Differences)

```
Version A: a1b2c3d4 (2026-05-01 ~ 2026-05-05)
Version B: e5f6g7h8 (2026-05-06 ~ 2026-05-10)

Field Differences:
  + data.new_field       [Added] string
  - data.old_field       [Deleted] number
  ~ status               [Modified] boolean → number

Change Reason Inference:
  + data.new_field: Interface Extension
  ~ status: Type Narrowing
```

### timeline Command Output (ASCII Timeline)

```
● a1b2c3d4 [2026-05-01~05]  Dominant Version 15 fields 128 times
│
● e5f6g7h8 [2026-05-06~07]  Dominant Version 18 fields 256 times ← Version Switch Point
│
● i9j0k1l2 [2026-05-08~10]  Dominant Version 17 fields 512 times
```

## FAQ

**Q: What log formats are supported?**
A: Currently supports Nginx standard format (regex matching), Nginx JSON format, Kong Gateway JSON format. Can be extended via custom regex in `config.yaml`.

**Q: How to handle lines that fail to parse?**
A: Lines that fail to parse are recorded in `skipped_lines.json`, including line numbers and original content for manual inspection.

**Q: What does it mean when version hashes are the same?**
A: Same hash means identical field structure (field names, types, nested relationships are all the same), regardless of actual time distance, they are considered the same contract version.

**Q: How to determine if it's a dominant version or a secondary version?**
A: A dominant version (major version) refers to a version whose frequency exceeds `major_version_threshold` (default 80%) within a certain time window.

**Q: Can I compare any two versions?**
A: Yes. Use `diff <hash_a> <hash_b>` command, input the first 6 characters of the hash to locate the version.

**Q: Will large file processing crash?**
A: No. Uses streaming parsing, large files are read in chunks without loading entirely into memory.

**Q: How to view the generated HTML report?**
A: Open `report.html` directly in a browser, supports zoom, version node click navigation, and field difference expand/collapse.

**Q: How to customize field type inference rules?**
A: Edit the `field_inference` section in `config.yaml` to configure type mappings and field name heuristic rules (naming patterns for ID/time/flag fields).

## Project Structure

```
api-contract-archaeology-tracer/
├── src/
│   ├── __init__.py
│   ├── models.py          # Data models
│   ├── parsers/           # Log parsers
│   ├── contract_builder.py # Contract version building
│   ├── timeline_aligner.py # Timeline alignment
│   ├── diff_detector.py   # Difference detection
│   └── cli.py             # CLI entry point
├── templates/
│   └── report.html        # HTML report template
├── data/
│   └── sample_nginx.log   # Sample data
├── scripts/
│   └── generate_sample_data.py
├── config.yaml
└── requirements.txt
```

## Applicable Scenarios

- Information Department Interface Maintenance: Track interface field change history
- Fault Troubleshooting: Locate "when it was changed and who changed it"
- Version Rollback Decision: Understand field structure of each version
- Interface Documentation Sync: Automatically generate contract change logs