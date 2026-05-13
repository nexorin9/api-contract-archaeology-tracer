"""Contract builder - extracts field structure from parsed log entries."""

import hashlib
import json
from collections import defaultdict
from datetime import datetime
from typing import Any

from src.models import ContractVersion, FieldSnapshot, FieldType, ParsedLogEntry, VersionEdge


def infer_field_type(value: Any) -> FieldType:
    """Infer field type from a Python value."""
    if value is None:
        return FieldType.NULL
    if isinstance(value, bool):
        return FieldType.BOOLEAN
    if isinstance(value, int):
        return FieldType.NUMBER
    if isinstance(value, float):
        return FieldType.NUMBER
    if isinstance(value, str):
        return FieldType.STRING
    if isinstance(value, list):
        return FieldType.ARRAY
    if isinstance(value, dict):
        return FieldType.OBJECT
    return FieldType.UNKNOWN


def extract_fields_from_body(body: dict[str, Any], prefix: str = "") -> dict[str, FieldSnapshot]:
    """Extract field structure from a JSON body recursively.

    Returns a dict mapping field path to FieldSnapshot.
    """
    fields: dict[str, FieldSnapshot] = {}

    if not isinstance(body, dict):
        return fields

    for key, value in body.items():
        path = f"{prefix}.{key}" if prefix else key

        if isinstance(value, dict) and value:
            # Nested object - recurse
            nested_fields = extract_fields_from_body(value, path)
            fields.update(nested_fields)

            # Create snapshot for this field
            field_type = FieldType.OBJECT
            nested_snapshots = [f for f in nested_fields.values() if f.path.startswith(path + ".")]
            snapshot = FieldSnapshot(
                path=path,
                field_type=field_type,
                optional=False,
                frequency=1.0,
                sample_values=[key] if len(fields) <= 3 else [],
                nested_fields=nested_snapshots[:10],  # Limit nested for sanity
            )
            fields[path] = snapshot

        elif isinstance(value, list):
            # Array field
            field_type = FieldType.ARRAY
            nested_snapshots: list[FieldSnapshot] = []

            # Try to extract structure from first non-empty element
            for item in value:
                if isinstance(item, dict):
                    inner_fields = extract_fields_from_body(item, f"{path}[]")
                    nested_snapshots = [f for f in inner_fields.values() if f.path.startswith(f"{path}[].")]
                    break

            snapshot = FieldSnapshot(
                path=path,
                field_type=field_type,
                optional=False,
                frequency=1.0,
                sample_values=[len(value)],
                nested_fields=nested_snapshots[:10],
            )
            fields[path] = snapshot

        else:
            # Scalar field
            field_type = infer_field_type(value)
            snapshot = FieldSnapshot(
                path=path,
                field_type=field_type,
                optional=False,
                frequency=1.0,
                sample_values=[value] if value is not None else [],
                nested_fields=[],
            )
            fields[path] = snapshot

    return fields


class FieldFrequencyTracker:
    """Tracks field frequency across multiple log entries."""

    def __init__(self):
        self.field_types: dict[str, list[tuple[str, type]]] = defaultdict(list)
        self.field_values: dict[str, list[Any]] = defaultdict(list)
        self.field_count: dict[str, int] = defaultdict(int)
        self.total_entries = 0

    def add_entry(self, entry: ParsedLogEntry):
        """Add a log entry and extract its fields."""
        self.total_entries += 1
        extracted = entry.extract_json_body_fields()

        # Track all possible paths (including nested)
        all_paths: set[str] = set()
        for path in extracted.keys():
            # Add all prefix paths
            parts = path.split(".")
            for i in range(len(parts)):
                prefix = ".".join(parts[: i + 1])
                all_paths.add(prefix)

        for path in all_paths:
            self.field_count[path] += 1

    def get_frequency(self, path: str) -> float:
        """Get frequency of a field path across all entries."""
        if self.total_entries == 0:
            return 0.0
        return self.field_count.get(path, 0) / self.total_entries

    def is_optional(self, path: str) -> bool:
        """Determine if a field is optional based on frequency."""
        return self.get_frequency(path) < 1.0


class ContractBuilder:
    """Builds contract versions from parsed log entries."""

    def __init__(self):
        self.frequency_tracker = FieldFrequencyTracker()

    def add_log_entry(self, entry: ParsedLogEntry):
        """Add a log entry to the builder."""
        self.frequency_tracker.add_entry(entry)

    def build_field_snapshot(self, body: dict[str, Any]) -> list[FieldSnapshot]:
        """Build a list of FieldSnapshots from a JSON body with frequency info."""
        raw_fields = extract_fields_from_body(body)

        snapshots = []
        for path, snapshot in raw_fields.items():
            # Update with frequency info
            frequency = self.frequency_tracker.get_frequency(path)
            optional = self.frequency_tracker.is_optional(path)

            updated = FieldSnapshot(
                path=snapshot.path,
                field_type=snapshot.field_type,
                optional=optional,
                frequency=frequency,
                sample_values=snapshot.sample_values,
                nested_fields=snapshot.nested_fields,
            )
            snapshots.append(updated)

        return snapshots

    def build_from_entries(self, entries: list[ParsedLogEntry]) -> list[FieldSnapshot]:
        """Build complete field snapshots from a list of log entries.

        Merges fields from all entries and computes frequency based on
        how many entries contain each field.
        """
        all_bodies: list[dict[str, Any]] = []
        for entry in entries:
            body = entry.request_body or entry.response_body
            if body and isinstance(body, dict):
                all_bodies.append(body)

        if not all_bodies:
            return []

        # Build frequency tracker from all entries
        for entry in entries:
            self.frequency_tracker.add_entry(entry)

        # Merge fields from all bodies (not just the last one)
        merged_fields: dict[str, FieldSnapshot] = {}
        for body in all_bodies:
            raw_fields = extract_fields_from_body(body)
            for path, snapshot in raw_fields.items():
                if path not in merged_fields:
                    merged_fields[path] = snapshot

        # Apply frequency info to merged fields
        result = []
        for path, snapshot in merged_fields.items():
            frequency = self.frequency_tracker.get_frequency(path)
            optional = self.frequency_tracker.is_optional(path)
            updated = FieldSnapshot(
                path=snapshot.path,
                field_type=snapshot.field_type,
                optional=optional,
                frequency=frequency,
                sample_values=snapshot.sample_values,
                nested_fields=snapshot.nested_fields,
            )
            result.append(updated)

        return result


def field_structure_hash(fields: list[FieldSnapshot]) -> str:
    """Generate a deterministic SHA-256 hash from a list of field snapshots.

    The hash is computed from field names, types, and nested structure,
    ensuring the same structure always produces the same hash.
    """
    # Sort fields by path for deterministic ordering
    sorted_fields = sorted(fields, key=lambda f: f.path)

    # Build a canonical structure for hashing
    hash_data: list[dict[str, Any]] = []
    for field in sorted_fields:
        field_dict: dict[str, Any] = {
            "path": field.path,
            "type": field.field_type.value,
            "optional": field.optional,
        }
        # Include nested fields recursively (sorted by path)
        if field.nested_fields:
            nested_sorted = sorted(field.nested_fields, key=lambda f: f.path)
            field_dict["nested"] = [
                {
                    "path": nf.path,
                    "type": nf.field_type.value,
                    "optional": nf.optional,
                }
                for nf in nested_sorted
            ]
        hash_data.append(field_dict)

    # Serialize to JSON with sorted keys for determinism
    canonical_json = json.dumps(hash_data, sort_keys=True, ensure_ascii=True)

    # Compute SHA-256 hash
    h = hashlib.sha256(canonical_json.encode("utf-8"))
    return h.hexdigest()


def create_content_addressable_snapshot(
    fields: list[FieldSnapshot],
    timestamp_start: datetime,
    timestamp_end: datetime,
    sample_count: int,
) -> ContractVersion:
    """Create a content-addressable contract version snapshot.

    Same field structure will always produce the same hash, allowing
    version comparison and deduplication.
    """
    field_hash = field_structure_hash(fields)

    # Check for hash collision (theoretical, but we should detect it)
    # by verifying hash uniqueness across our known versions

    version = ContractVersion(
        hash=field_hash,
        timestamp_start=timestamp_start,
        timestamp_end=timestamp_end,
        fields=fields,
        sample_count=sample_count,
        confidence=min(1.0, sample_count / 10.0),  # Higher confidence with more samples
    )

    return version


class VersionTreeBuilder:
    """Builds a version tree from log entries by clustering on content hash.

    Similar to git's commit graph, this clusters log entries by the hash of
    their field structure, then orders versions by timestamp to build a DAG.
    """

    def __init__(self):
        self.entries_by_hash: dict[str, list[ParsedLogEntry]] = defaultdict(list)
        self.versions: list[ContractVersion] = []
        self.edges: list[VersionEdge] = []

    def add_entries(self, entries: list[ParsedLogEntry]) -> None:
        """Add log entries and cluster by hash."""
        for entry in entries:
            fields = entry.extract_json_body_fields()
            snapshots = []
            for path, (value_type, _) in fields.items():
                snapshot = FieldSnapshot(
                    path=path,
                    field_type=FieldType(value_type) if value_type in [v.value for v in FieldType] else FieldType.UNKNOWN,
                    optional=True,
                    frequency=1.0,
                    sample_values=[],
                    nested_fields=[],
                )
                snapshots.append(snapshot)

            if snapshots:
                entry_hash = field_structure_hash(snapshots)
                self.entries_by_hash[entry_hash].append(entry)
            else:
                # For entries without bodies, use a special hash
                empty_hash = field_structure_hash([])
                self.entries_by_hash[empty_hash].append(entry)

    def build_versions(self) -> list[ContractVersion]:
        """Build version objects from clustered entries."""
        self.versions = []

        for hash_val, entries in self.entries_by_hash.items():
            if not entries:
                continue

            # Sort entries by timestamp to find time window
            sorted_entries = sorted(
                [e for e in entries if e.timestamp],
                key=lambda e: e.timestamp,
            )

            if not sorted_entries:
                continue

            timestamps = [e.timestamp for e in sorted_entries]
            ts_start = min(timestamps)
            ts_end = max(timestamps)

            # Extract fields from first entry as representative
            first_entry = sorted_entries[0]
            body = first_entry.request_body or first_entry.response_body or {}

            # Rebuild field snapshots with frequency tracking
            tracker = FieldFrequencyTracker()
            for e in entries:
                tracker.add_entry(e)

            all_fields: dict[str, FieldSnapshot] = {}
            for e in entries:
                e_body = e.request_body or e.response_body
                if e_body:
                    extracted = extract_fields_from_body(e_body)
                    for path, snap in extracted.items():
                        if path not in all_fields:
                            snap.frequency = tracker.get_frequency(path)
                            snap.optional = tracker.is_optional(path)
                            all_fields[path] = snap

            field_list = list(all_fields.values())
            entry_hash = field_structure_hash(field_list)

            version = ContractVersion(
                hash=entry_hash,
                timestamp_start=ts_start,
                timestamp_end=ts_end,
                fields=field_list,
                sample_count=len(entries),
                confidence=min(1.0, len(entries) / 10.0),
            )
            self.versions.append(version)

        # Sort versions by start timestamp
        self.versions.sort(key=lambda v: v.timestamp_start)
        return self.versions

    def build_dag(self) -> list[VersionEdge]:
        """Build directed acyclic graph edges between versions.

        Detects forks (branching) and merges (converging).
        """
        self.edges = []

        if len(self.versions) < 2:
            return self.edges

        # Build a mapping from hash to version index
        hash_to_idx: dict[str, int] = {}
        for i, v in enumerate(self.versions):
            hash_to_idx[v.hash] = i

        # For each consecutive pair of versions, compute diff
        for i in range(len(self.versions) - 1):
            v_a = self.versions[i]
            v_b = self.versions[i + 1]

            # Determine transition type based on field changes
            fields_a = {f.path: f for f in v_a.fields}
            fields_b = {f.path: f for f in v_b.fields}

            paths_a = set(fields_a.keys())
            paths_b = set(fields_b.keys())

            added = paths_b - paths_a
            removed = paths_a - paths_b
            changed_paths = paths_a & paths_b

            changed_fields = []
            for path in changed_paths:
                if fields_a[path].field_type != fields_b[path].field_type:
                    changed_fields.append(path)

            # Determine transition type
            if added and not removed:
                transition = "add"
            elif removed and not added:
                transition = "remove"
            elif changed_fields:
                transition = "modify"
            elif added or removed:
                transition = "modify"
            else:
                transition = "merge"  # Same structure, different time window

            edge = VersionEdge(
                source_hash=v_a.hash,
                target_hash=v_b.hash,
                transition_type=transition,
                timestamp=v_b.timestamp_start,
                changed_fields=list(added | removed | set(changed_fields)),
            )
            self.edges.append(edge)

            # Update parent/child relationships
            v_a.children_hashes.append(v_b.hash)
            v_b.parent_hashes.append(v_a.hash)

        return self.edges

    def detect_forks(self) -> list[tuple[str, str]]:
        """Detect version forks (same time window multiple versions).

        Returns list of (hash_a, hash_b) pairs that represent forks.
        """
        forks = []
        for i, v_a in enumerate(self.versions):
            for v_b in self.versions[i + 1 :]:
                # Check if time windows overlap
                if v_a.timestamp_start <= v_b.timestamp_end and v_b.timestamp_start <= v_a.timestamp_end:
                    if v_a.hash != v_b.hash:
                        forks.append((v_a.hash, v_b.hash))
        return forks

    def detect_merges(self) -> list[tuple[str, str]]:
        """Detect version merges (different paths converge to same structure).

        Returns list of (hash_a, hash_b) pairs that merge.
        """
        merges = []

        # Group by hash to find versions with same structure
        hash_to_versions: dict[str, list[int]] = defaultdict(list)
        for i, v in enumerate(self.versions):
            hash_to_versions[v.hash].append(i)

        # Find merges: multiple versions ending with same hash
        for hash_val, indices in hash_to_versions.items():
            if len(indices) > 1:
                for i, idx_a in enumerate(indices):
                    for idx_b in indices[i + 1 :]:
                        v_a = self.versions[idx_a]
                        v_b = self.versions[idx_b]
                        # Check if they are on different paths (different parents)
                        if v_a.parent_hashes != v_b.parent_hashes:
                            merges.append((v_a.hash, v_b.hash))

        return merges