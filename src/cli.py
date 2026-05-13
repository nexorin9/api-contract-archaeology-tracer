"""CLI tool for API Contract Archaeology Tracer."""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.table import Table

console = Console()


@click.group()
@click.option("--log-level", type=click.Choice(["DEBUG", "INFO", "WARNING", "ERROR"]), default="INFO")
@click.pass_context
def main(ctx, log_level: str):
    """API Contract Archaeology Tracer.

    从生产日志中\"考古\"重建接口契约历史版本，标注每个版本的时间窗口和有效字段，
    像地质层一样追踪\"谁先改的、什么时候改的\"。
    """
    ctx.ensure_object(dict)
    ctx.obj["log_level"] = log_level


@main.command("parse")
@click.argument("log_file", type=click.Path(exists=True))
@click.option("--format", "-f", "log_format", type=click.Choice(["nginx", "kong", "auto"]), default="auto", help="Log format")
@click.option("--output", "-o", type=click.Path(), help="Output JSON file path")
@click.option("--no-progress", is_flag=True, help="Disable progress bar")
def parse(log_file: str, log_format: str, output: Optional[str], no_progress: bool):
    """Parse log file and extract HTTP entries.

    LOG_FILE: Path to the log file to parse (Nginx or Kong format)
    """
    from src.parsers.nginx_parser import parse_file_with_report, detect_format, parse_stream

    console.print(f"[bold blue]Parsing log file:[/bold blue] {log_file}")

    # Detect format if auto
    if log_format == "auto":
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            first_line = f.readline()
        log_format = detect_format(first_line)
        if log_format == "unknown":
            console.print("[yellow]Could not auto-detect format, trying Nginx...[/yellow]")
            log_format = "nginx"

    # Parse the file
    try:
        entries = []
        skipped_lines = []

        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            entries, skipped_lines = parse_stream(f, chunk_size=8192)

        total_lines = len(entries) + len(skipped_lines)
        success_count = len(entries)
        skipped_count = len(skipped_lines)
        success_rate = (success_count / total_lines * 100) if total_lines > 0 else 0.0

        console.print(f"\n[bold green]Parse complete![/bold green]")
        console.print(f"  Total entries: {success_count}")
        console.print(f"  Skipped: {skipped_count}")
        console.print(f"  Success rate: {success_rate:.2f}%")

        # HTTP method distribution
        method_counts = {}
        status_counts = {}
        for entry in entries:
            if entry.method:
                method_counts[entry.method] = method_counts.get(entry.method, 0) + 1
            if entry.status:
                status_counts[entry.status] = status_counts.get(entry.status, 0) + 1

        if method_counts:
            table = Table(title="HTTP Method Distribution")
            table.add_column("Method", style="cyan")
            table.add_column("Count", style="magenta")
            for method, count in sorted(method_counts.items()):
                table.add_row(method, str(count))
            console.print(table)

        # Write skipped lines report
        import json
        skipped_report_path = "skipped_lines.json"
        with open(skipped_report_path, "w", encoding="utf-8") as f:
            json.dump({
                "total_skipped": skipped_count,
                "skipped_lines": skipped_lines,
                "generated_at": datetime.now().isoformat()
            }, f, indent=2, ensure_ascii=False)

        # Save entries to output file if specified
        if output:
            entries_data = [e.to_dict() for e in entries]
            with open(output, "w", encoding="utf-8") as f:
                json.dump(entries_data, f, indent=2, ensure_ascii=False)
            console.print(f"\n[bold]Output saved to:[/bold] {output}")

    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {e}")
        sys.exit(1)


@main.command("build")
@click.argument("log_entries_file", type=click.Path(exists=True))
@click.option("--output", "-o", type=click.Path(), default="version_snapshots.json", help="Output file path")
def build(log_entries_file: str, output: str):
    """Build contract version tree from parsed log entries.

    LOG_ENTRIES_FILE: Path to JSON file containing parsed log entries
    """
    from src.contract_builder import VersionTreeBuilder
    from src.models import ParsedLogEntry

    console.print(f"[bold blue]Building contract versions from:[/bold blue] {log_entries_file}")

    # Load log entries
    try:
        with open(log_entries_file, "r", encoding="utf-8") as f:
            entries_data = json.load(f)

        entries = []
        for item in entries_data:
            entry = ParsedLogEntry(**item)
            entries.append(entry)

        console.print(f"  Loaded {len(entries)} log entries")

    except Exception as e:
        console.print(f"[bold red]Error loading file:[/bold red] {e}")
        sys.exit(1)

    # Build version tree
    builder = VersionTreeBuilder()
    builder.add_entries(entries)
    versions = builder.build_versions()
    edges = builder.build_dag()

    console.print(f"\n[bold green]Build complete![/bold green]")
    console.print(f"  Discovered {len(versions)} contract versions")
    console.print(f"  Built {len(edges)} version edges")

    # Output version snapshots
    output_data = {
        "versions": [v.to_dict() for v in versions],
        "edges": [e.to_dict() for e in edges],
        "generated_at": datetime.now().isoformat(),
    }

    with open(output, "w", encoding="utf-8") as f:
        json.dump(output_data, f, indent=2, ensure_ascii=False)

    console.print(f"\n[bold]Version snapshots saved to:[/bold] {output}")

    # Summary table
    if versions:
        table = Table(title="Contract Versions")
        table.add_column("Hash (prefix)", style="cyan")
        table.add_column("Fields", style="magenta")
        table.add_column("Samples", style="green")
        table.add_column("Time Window", style="yellow")

        for v in versions:
            table.add_row(
                v.hash[:8],
                str(v.field_count()),
                str(v.sample_count),
                f"{v.timestamp_start.strftime('%Y-%m-%d')} to {v.timestamp_end.strftime('%Y-%m-%d')}",
            )
        console.print(table)


@main.command("diff")
@click.argument("version_snapshots_file", type=click.Path(exists=True))
@click.argument("hash_a", type=str)
@click.argument("hash_b", type=str)
@click.option("--format", "-f", type=click.Choice(["compact", "detailed"]), default="detailed", help="Output format")
def diff(version_snapshots_file: str, hash_a: str, hash_b: str, format: str):
    """Compare two contract versions and show field-level differences.

    HASH_A: First version hash (or prefix)
    HASH_B: Second version hash (or prefix)
    """
    from src.diff_detector import FieldDiffDetector, ChangeReasonAnalyzer

    console.print(f"[bold blue]Comparing versions:[/bold blue] {hash_a} -> {hash_b}")

    # Load version snapshots
    try:
        with open(version_snapshots_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        versions = data.get("versions", [])

        # Find matching versions by hash prefix
        def find_version(hash_prefix: str):
            for v in versions:
                if v["hash"].startswith(hash_prefix):
                    return v
            return None

        version_a = find_version(hash_a)
        version_b = find_version(hash_b)

        if not version_a:
            console.print(f"[red]Version '{hash_a}' not found[/red]")
            sys.exit(1)
        if not version_b:
            console.print(f"[red]Version '{hash_b}' not found[/red]")
            sys.exit(1)

    except Exception as e:
        console.print(f"[bold red]Error loading file:[/bold red] {e}")
        sys.exit(1)

    # Perform diff
    from src.models import ContractVersion, FieldSnapshot
    from datetime import datetime

    # Convert dicts to ContractVersion objects
    def dict_to_version(v: dict) -> ContractVersion:
        fields = []
        for f in v.get("fields", []):
            nested = []
            for nf in f.get("nested_fields", []):
                nested.append(FieldSnapshot(
                    path=nf.get("path", ""),
                    field_type=nf.get("type", "unknown"),
                    optional=nf.get("optional", False),
                    frequency=nf.get("frequency", 1.0),
                    sample_values=nf.get("sample_values", []),
                    nested_fields=[],
                ))
            fields.append(FieldSnapshot(
                path=f.get("path", ""),
                field_type=f.get("type", "unknown"),
                optional=f.get("optional", False),
                frequency=f.get("frequency", 1.0),
                sample_values=f.get("sample_values", []),
                nested_fields=nested,
            ))
        return ContractVersion(
            hash=v["hash"],
            timestamp_start=datetime.fromisoformat(v["timestamp_start"]) if v.get("timestamp_start") else datetime.now(),
            timestamp_end=datetime.fromisoformat(v["timestamp_end"]) if v.get("timestamp_end") else datetime.now(),
            fields=fields,
            sample_count=v.get("sample_count", 0),
            confidence=v.get("confidence", 1.0),
            parent_hashes=v.get("parent_hashes", []),
            children_hashes=v.get("children_hashes", []),
        )

    version_a_obj = dict_to_version(version_a)
    version_b_obj = dict_to_version(version_b)

    detector = FieldDiffDetector()
    diff_result = detector.detect_diff(version_a_obj, version_b_obj)

    console.print(f"\n[bold]Field Changes ({version_a_obj.hash[:8]} -> {version_b_obj.hash[:8]}):[/bold]")

    if not diff_result.added and not diff_result.removed and not diff_result.modified:
        console.print("[green]No field changes detected[/green]")
        return

    # Show added fields
    if diff_result.added:
        console.print("\n[bold green]+ Added fields:[/bold green]")
        for field in diff_result.added:
            console.print(f"  + {field}")

    # Show removed fields
    if diff_result.removed:
        console.print("\n[bold red]- Removed fields:[/bold red]")
        for field in diff_result.removed:
            console.print(f"  - {field}")

    # Show modified fields
    if diff_result.modified:
        console.print("\n[bold yellow]~ Modified fields:[/bold yellow]")
        for item in diff_result.modified:
            console.print(f"  ~ {item}: type changed")

    # Change reason analysis
    if format == "detailed":
        analyzer = ChangeReasonAnalyzer()
        reasons = analyzer.infer_from_version_diff(diff_result)

        if reasons:
            console.print("\n[bold]Change Reason Analysis:[/bold]")
            for reason in reasons:
                console.print(f"  • {reason.description}")

    # Summary
    console.print(f"\n[bold]Summary:[/bold]")
    console.print(f"  Added: {len(diff_result.added)}")
    console.print(f"  Removed: {len(diff_result.removed)}")
    console.print(f"  Modified: {len(diff_result.modified)}")


@main.command("timeline")
@click.argument("version_snapshots_file", type=click.Path(exists=True))
@click.option("--window", "-w", type=click.Choice(["day", "week", "month"]), default="day", help="Time window size")
@click.option("--rich/--no-rich", default=True, help="Use Rich formatted output")
def timeline(version_snapshots_file: str, window: str, rich: bool):
    """Display ASCII timeline of contract versions.

    VERSION_SNAPSHOTS_FILE: Path to version snapshots JSON file
    """
    from src.timeline_aligner import TimelineAligner

    console.print(f"[bold blue]Loading versions from:[/bold blue] {version_snapshots_file}")

    # Load data
    try:
        with open(version_snapshots_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        versions = data.get("versions", [])
        edges = data.get("edges", [])
    except Exception as e:
        console.print(f"[bold red]Error loading file:[/bold red] {e}")
        sys.exit(1)

    if not versions:
        console.print("[yellow]No versions found[/yellow]")
        return

    # Convert dict versions to ContractVersion objects
    from src.models import ContractVersion, FieldSnapshot, FieldType
    from datetime import datetime

    def dict_to_version(v: dict) -> ContractVersion:
        fields = []
        for f in v.get("fields", []):
            nested = []
            for nf in f.get("nested_fields", []):
                nested.append(FieldSnapshot(
                    path=nf.get("path", ""),
                    field_type=FieldType(nf.get("type", "unknown")) if nf.get("type") in [e.value for e in FieldType] else FieldType.UNKNOWN,
                    optional=nf.get("optional", False),
                    frequency=nf.get("frequency", 1.0),
                    sample_values=nf.get("sample_values", []),
                    nested_fields=[],
                ))
            fields.append(FieldSnapshot(
                path=f.get("path", ""),
                field_type=FieldType(f.get("type", "unknown")) if f.get("type") in [e.value for e in FieldType] else FieldType.UNKNOWN,
                optional=f.get("optional", False),
                frequency=f.get("frequency", 1.0),
                sample_values=f.get("sample_values", []),
                nested_fields=nested,
            ))
        return ContractVersion(
            hash=v["hash"],
            timestamp_start=datetime.fromisoformat(v["timestamp_start"]) if v.get("timestamp_start") else datetime.now(),
            timestamp_end=datetime.fromisoformat(v["timestamp_end"]) if v.get("timestamp_end") else datetime.now(),
            fields=fields,
            sample_count=v.get("sample_count", 0),
            confidence=v.get("confidence", 1.0),
            parent_hashes=v.get("parent_hashes", []),
            children_hashes=v.get("children_hashes", []),
        )

    version_objs = [dict_to_version(v) for v in versions]

    # Build timeline
    from src.timeline_aligner import TimelineAligner, WindowSize
    aligner = TimelineAligner(window_size=WindowSize(window))
    aligner.split_into_windows(version_objs)

    # Output timeline
    if rich:
        output = aligner.generate_rich_timeline(version_objs)
    else:
        output = aligner.generate_ascii_timeline(version_objs)

    console.print(output)


@main.command("report")
@click.argument("version_snapshots_file", type=click.Path(exists=True))
@click.option("--output", "-o", type=click.Path(), default="api_report.html", help="Output HTML file")
@click.option("--title", "-t", type=str, default="API Contract Archaeology Report", help="Report title")
def report(version_snapshots_file: str, output: str, title: str):
    """Generate HTML visualization report.

    VERSION_SNAPSHOTS_FILE: Path to version snapshots JSON file
    """
    console.print(f"[bold blue]Generating HTML report...[/bold blue]")

    # Load data
    try:
        with open(version_snapshots_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        versions = data.get("versions", [])
        edges = data.get("edges", [])
    except Exception as e:
        console.print(f"[bold red]Error loading file:[/bold red] {e}")
        sys.exit(1)

    if not versions:
        console.print("[yellow]No versions found[/yellow]")
        sys.exit(1)

    # Generate HTML report
    from pathlib import Path

    template_path = Path("templates/report.html")
    if template_path.exists():
        from jinja2 import Environment, FileSystemLoader

        env = Environment(loader=FileSystemLoader("templates"))
        template = env.get_template("report.html")

        html = template.render(
            title=title,
            versions=versions,
            edges=edges,
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
    else:
        # Generate inline HTML
        html = generate_inline_report(title, versions, edges)

    with open(output, "w", encoding="utf-8") as f:
        f.write(html)

    console.print(f"[bold green]Report generated:[/bold green] {output}")


def generate_inline_report(title: str, versions: list, edges: list) -> str:
    """Generate an inline HTML report when template is not available."""
    from src.diff_detector import FieldDiffDetector

    # Group versions by time windows
    version_map = {v["hash"]: v for v in versions}

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"></script>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #f5f5f5; padding: 20px; }}
        .container {{ max-width: 1200px; margin: 0 auto; }}
        .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 30px; border-radius: 10px; margin-bottom: 20px; }}
        .header h1 {{ font-size: 28px; margin-bottom: 10px; }}
        .header p {{ opacity: 0.9; }}
        .card {{ background: white; border-radius: 10px; padding: 20px; margin-bottom: 20px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
        .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin-bottom: 20px; }}
        .stat {{ background: white; padding: 20px; border-radius: 10px; text-align: center; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
        .stat-value {{ font-size: 32px; font-weight: bold; color: #667eea; }}
        .stat-label {{ color: #666; margin-top: 5px; }}
        table {{ width: 100%; border-collapse: collapse; }}
        th, td {{ padding: 12px; text-align: left; border-bottom: 1px solid #eee; }}
        th {{ background: #f8f9fa; font-weight: 600; }}
        tr:hover {{ background: #f8f9fa; }}
        .hash {{ font-family: monospace; color: #667eea; }}
        .version-tag {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 12px; }}
        .tag-add {{ background: #d4edda; color: #155724; }}
        .tag-remove {{ background: #f8d7da; color: #721c24; }}
        .tag-modify {{ background: #fff3cd; color: #856404; }}
        #timeline-chart {{ width: 100%; height: 400px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>{title}</h1>
            <p>Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        </div>

        <div class="stats">
            <div class="stat">
                <div class="stat-value">{len(versions)}</div>
                <div class="stat-label">Contract Versions</div>
            </div>
            <div class="stat">
                <div class="stat-value">{len(edges)}</div>
                <div class="stat-label">Version Edges</div>
            </div>
            <div class="stat">
                <div class="stat-value">{sum(v.get('sample_count', 0) for v in versions)}</div>
                <div class="stat-label">Total Samples</div>
            </div>
        </div>

        <div class="card">
            <h2 style="margin-bottom: 15px;">Version Timeline</h2>
            <div id="timeline-chart"></div>
        </div>

        <div class="card">
            <h2 style="margin-bottom: 15px;">Version List</h2>
            <table>
                <thead>
                    <tr>
                        <th>Hash</th>
                        <th>Fields</th>
                        <th>Samples</th>
                        <th>Start Date</th>
                        <th>End Date</th>
                        <th>Confidence</th>
                    </tr>
                </thead>
                <tbody>
"""

    for v in sorted(versions, key=lambda x: x.get("timestamp_start", "")):
        html += f"""
                    <tr>
                        <td class="hash">{v.get("hash", "")[:12]}</td>
                        <td>{v.get("field_count", 0)}</td>
                        <td>{v.get("sample_count", 0)}</td>
                        <td>{v.get("timestamp_start", "")[:10]}</td>
                        <td>{v.get("timestamp_end", "")[:10]}</td>
                        <td>{v.get("confidence", 0):.2f}</td>
                    </tr>
"""

    html += """
                </tbody>
            </table>
        </div>

        <div class="card">
            <h2 style="margin-bottom: 15px;">Version Changes</h2>
            <table>
                <thead>
                    <tr>
                        <th>Transition</th>
                        <th>Changed Fields</th>
                        <th>Timestamp</th>
                    </tr>
                </thead>
                <tbody>
"""

    for edge in edges:
        transition = edge.get("transition_type", "")
        tag_class = {"add": "tag-add", "remove": "tag-remove", "modify": "tag-modify"}.get(transition, "")
        html += f"""
                    <tr>
                        <td><span class="version-tag {tag_class}">{transition}</span></td>
                        <td>{len(edge.get("changed_fields", []))} fields</td>
                        <td>{edge.get("timestamp", "")[:19]}</td>
                    </tr>
"""

    html += """
                </tbody>
            </table>
        </div>
    </div>

    <script>
        var chart = echarts.init(document.getElementById('timeline-chart'));
        var dates = """ + json.dumps([v.get("timestamp_start", "")[:10] for v in sorted(versions, key=lambda x: x.get("timestamp_start", ""))], ensure_ascii=False) + """;
        var hashes = """ + json.dumps([v.get("hash", "")[:8] for v in sorted(versions, key=lambda x: x.get("timestamp_start", ""))], ensure_ascii=False) + """;
        var fields = """ + json.dumps([v.get("field_count", 0) for v in sorted(versions, key=lambda x: x.get("timestamp_start", ""))], ensure_ascii=False) + """;
        var samples = """ + json.dumps([v.get("sample_count", 0) for v in sorted(versions, key=lambda x: x.get("timestamp_start", ""))], ensure_ascii=False) + """;

        var option = {
            tooltip: { trigger: 'axis' },
            legend: { data: ['Fields', 'Samples'] },
            xAxis: { type: 'category', data: dates },
            yAxis: [
                { type: 'value', name: 'Fields', position: 'left' },
                { type: 'value', name: 'Samples', position: 'right' }
            ],
            series: [
                { name: 'Fields', type: 'line', data: fields, itemStyle: { color: '#667eea' } },
                { name: 'Samples', type: 'line', yAxisIndex: 1, data: samples, itemStyle: { color: '#764ba2' } }
            ]
        };
        chart.setOption(option);
    </script>
</body>
</html>
"""
    return html


if __name__ == "__main__":
    main()