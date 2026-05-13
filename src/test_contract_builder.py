"""Unit tests for contract_builder module."""

import pytest
from datetime import datetime

from src.contract_builder import (
    ContractBuilder,
    FieldFrequencyTracker,
    VersionTreeBuilder,
    create_content_addressable_snapshot,
    extract_fields_from_body,
    field_structure_hash,
    infer_field_type,
)
from src.models import FieldSnapshot, FieldType, ParsedLogEntry


class TestInferFieldType:
    """Tests for infer_field_type function."""

    def test_string_type(self):
        assert infer_field_type("hello") == FieldType.STRING

    def test_int_type(self):
        assert infer_field_type(42) == FieldType.NUMBER

    def test_float_type(self):
        assert infer_field_type(3.14) == FieldType.NUMBER

    def test_bool_type(self):
        assert infer_field_type(True) == FieldType.BOOLEAN

    def test_none_type(self):
        assert infer_field_type(None) == FieldType.NULL

    def test_array_type(self):
        assert infer_field_type([1, 2, 3]) == FieldType.ARRAY

    def test_object_type(self):
        assert infer_field_type({"key": "value"}) == FieldType.OBJECT


class TestExtractFieldsFromBody:
    """Tests for extract_fields_from_body function."""

    def test_empty_body(self):
        result = extract_fields_from_body({})
        assert result == {}

    def test_simple_scalar_fields(self):
        body = {
            "name": "test",
            "age": 25,
            "active": True,
        }
        result = extract_fields_from_body(body)
        paths = set(result.keys())
        assert "name" in paths
        assert "age" in paths
        assert "active" in paths
        assert result["name"].field_type == FieldType.STRING
        assert result["age"].field_type == FieldType.NUMBER
        assert result["active"].field_type == FieldType.BOOLEAN

    def test_nested_object_fields(self):
        body = {
            "user": {
                "id": 1,
                "name": "test",
            }
        }
        result = extract_fields_from_body(body)
        paths = set(result.keys())
        assert "user" in paths
        assert "user.id" in paths
        assert "user.name" in paths
        assert result["user"].field_type == FieldType.OBJECT
        assert result["user.id"].field_type == FieldType.NUMBER
        assert result["user.name"].field_type == FieldType.STRING

    def test_array_fields(self):
        body = {
            "items": [
                {"id": 1, "name": "a"},
                {"id": 2, "name": "b"},
            ]
        }
        result = extract_fields_from_body(body)
        paths = set(result.keys())
        assert "items" in paths
        assert result["items"].field_type == FieldType.ARRAY

    def test_deeply_nested_fields(self):
        body = {
            "level1": {
                "level2": {
                    "level3": {
                        "value": "deep",
                    }
                }
            }
        }
        result = extract_fields_from_body(body)
        paths = set(result.keys())
        assert "level1" in paths
        assert "level1.level2" in paths
        assert "level1.level2.level3" in paths
        assert "level1.level2.level3.value" in paths

    def test_prefix_handling(self):
        body = {"key": "value"}
        result = extract_fields_from_body(body, prefix="data")
        paths = set(result.keys())
        assert "data.key" in paths


class TestFieldFrequencyTracker:
    """Tests for FieldFrequencyTracker class."""

    def test_empty_tracker(self):
        tracker = FieldFrequencyTracker()
        assert tracker.total_entries == 0
        assert tracker.get_frequency("any") == 0.0
        assert tracker.is_optional("any") is True

    def test_single_entry(self):
        tracker = FieldFrequencyTracker()
        entry = ParsedLogEntry(
            line_number=1,
            timestamp=datetime.now(),
            source="test",
            request_body={"name": "test", "age": 25},
        )
        tracker.add_entry(entry)
        assert tracker.total_entries == 1
        assert tracker.get_frequency("name") == 1.0
        assert tracker.is_optional("name") is False

    def test_optional_field_detection(self):
        tracker = FieldFrequencyTracker()
        # First entry has the field
        entry1 = ParsedLogEntry(
            line_number=1,
            timestamp=datetime.now(),
            source="test",
            request_body={"name": "test"},
        )
        tracker.add_entry(entry1)
        # Second entry doesn't have the field
        entry2 = ParsedLogEntry(
            line_number=2,
            timestamp=datetime.now(),
            source="test",
            request_body={},
        )
        tracker.add_entry(entry2)

        assert tracker.total_entries == 2
        assert tracker.get_frequency("name") == 0.5
        assert tracker.is_optional("name") is True


class TestContractBuilder:
    """Tests for ContractBuilder class."""

    def test_empty_builder(self):
        builder = ContractBuilder()
        result = builder.build_from_entries([])
        assert result == []

    def test_build_from_single_entry(self):
        builder = ContractBuilder()
        entry = ParsedLogEntry(
            line_number=1,
            timestamp=datetime.now(),
            source="test",
            request_body={
                "user": {
                    "id": 1,
                    "name": "test",
                }
            },
        )
        result = builder.build_from_entries([entry])
        paths = {f.path for f in result}
        assert "user" in paths
        assert "user.id" in paths
        assert "user.name" in paths

    def test_build_from_multiple_entries_same_structure(self):
        builder = ContractBuilder()
        entries = [
            ParsedLogEntry(
                line_number=i,
                timestamp=datetime.now(),
                source="test",
                request_body={"name": "test", "age": 25},
            )
            for i in range(5)
        ]
        result = builder.build_from_entries(entries)
        result_dict = {f.path: f for f in result}
        # All entries have same structure, so frequency should be 1.0
        assert result_dict["name"].frequency == 1.0
        assert result_dict["name"].optional is False

    def test_build_optional_field(self):
        builder = ContractBuilder()
        entries = [
            ParsedLogEntry(
                line_number=1,
                timestamp=datetime.now(),
                source="test",
                request_body={"name": "test", "email": "a@b.com"},
            ),
            ParsedLogEntry(
                line_number=2,
                timestamp=datetime.now(),
                source="test",
                request_body={"name": "test"},  # email missing
            ),
        ]
        result = builder.build_from_entries(entries)
        result_dict = {f.path: f for f in result}

        assert result_dict["name"].frequency == 1.0
        assert result_dict["name"].optional is False
        assert result_dict["email"].frequency == 0.5
        assert result_dict["email"].optional is True

    def test_nested_field_extraction(self):
        builder = ContractBuilder()
        entry = ParsedLogEntry(
            line_number=1,
            timestamp=datetime.now(),
            source="test",
            response_body={
                "data": {
                    "items": [
                        {"id": 1, "name": "item1"},
                        {"id": 2, "name": "item2"},
                    ]
                }
            },
        )
        result = builder.build_from_entries([entry])
        paths = {f.path for f in result}

        assert "data" in paths
        assert "data.items" in paths
        assert result_dict["data.items"].field_type == FieldType.ARRAY if (result_dict := {f.path: f for f in result}) else None


class TestFieldStructureHash:
    """Tests for field_structure_hash function."""

    def test_same_fields_same_hash(self):
        """Identical field structures should produce the same hash."""
        fields1 = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
            FieldSnapshot(path="age", field_type=FieldType.NUMBER, optional=False, frequency=1.0),
        ]
        fields2 = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
            FieldSnapshot(path="age", field_type=FieldType.NUMBER, optional=False, frequency=1.0),
        ]
        assert field_structure_hash(fields1) == field_structure_hash(fields2)

    def test_different_fields_different_hash(self):
        """Different field structures should produce different hashes."""
        fields1 = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
        ]
        fields2 = [
            FieldSnapshot(path="age", field_type=FieldType.NUMBER, optional=False, frequency=1.0),
        ]
        assert field_structure_hash(fields1) != field_structure_hash(fields2)

    def test_field_order_independent(self):
        """Field order should not affect the hash."""
        fields1 = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
            FieldSnapshot(path="age", field_type=FieldType.NUMBER, optional=False, frequency=1.0),
        ]
        fields2 = [
            FieldSnapshot(path="age", field_type=FieldType.NUMBER, optional=False, frequency=1.0),
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
        ]
        assert field_structure_hash(fields1) == field_structure_hash(fields2)

    def test_optional_matters(self):
        """Optional flag should affect the hash."""
        fields1 = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
        ]
        fields2 = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=True, frequency=0.5),
        ]
        assert field_structure_hash(fields1) != field_structure_hash(fields2)

    def test_type_matters(self):
        """Field type should affect the hash."""
        fields1 = [
            FieldSnapshot(path="value", field_type=FieldType.STRING, optional=False, frequency=1.0),
        ]
        fields2 = [
            FieldSnapshot(path="value", field_type=FieldType.NUMBER, optional=False, frequency=1.0),
        ]
        assert field_structure_hash(fields1) != field_structure_hash(fields2)

    def test_nested_fields_included(self):
        """Nested fields should be included in the hash."""
        fields1 = [
            FieldSnapshot(
                path="user",
                field_type=FieldType.OBJECT,
                optional=False,
                frequency=1.0,
                nested_fields=[
                    FieldSnapshot(path="user.id", field_type=FieldType.NUMBER, optional=False, frequency=1.0),
                ],
            ),
        ]
        fields2 = [
            FieldSnapshot(
                path="user",
                field_type=FieldType.OBJECT,
                optional=False,
                frequency=1.0,
                nested_fields=[
                    FieldSnapshot(path="user.name", field_type=FieldType.STRING, optional=False, frequency=1.0),
                ],
            ),
        ]
        assert field_structure_hash(fields1) != field_structure_hash(fields2)

    def test_hash_is_sha256(self):
        """Hash should be a valid SHA-256 hex string (64 chars)."""
        fields = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
        ]
        h = field_structure_hash(fields)
        assert len(h) == 64
        assert all(c in "0123456789abcdef" for c in h)


class TestContentAddressableSnapshot:
    """Tests for create_content_addressable_snapshot function."""

    def test_snapshot_creation(self):
        """Should create a ContractVersion with correct hash."""
        fields = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
        ]
        now = datetime.now()
        version = create_content_addressable_snapshot(
            fields=fields,
            timestamp_start=now,
            timestamp_end=now,
            sample_count=10,
        )
        assert version.hash == field_structure_hash(fields)
        assert version.sample_count == 10
        assert version.confidence == 1.0  # 10/10 = 1.0

    def test_same_structure_same_hash(self):
        """Same structure should produce same hash in snapshot."""
        fields = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
        ]
        now = datetime.now()
        v1 = create_content_addressable_snapshot(fields, now, now, 5)
        v2 = create_content_addressable_snapshot(fields, now, now, 10)
        assert v1.hash == v2.hash

    def test_confidence_based_on_sample_count(self):
        """Confidence should scale with sample count."""
        fields = [
            FieldSnapshot(path="name", field_type=FieldType.STRING, optional=False, frequency=1.0),
        ]
        now = datetime.now()
        v1 = create_content_addressable_snapshot(fields, now, now, 5)
        v2 = create_content_addressable_snapshot(fields, now, now, 100)
        # Confidence is capped at 1.0, so 5 samples = 0.5, 100 samples = 1.0
        assert v1.confidence == 0.5
        assert v2.confidence == 1.0


class TestVersionTreeBuilder:
    """Tests for VersionTreeBuilder class."""

    def test_empty_builder(self):
        """Empty builder should produce no versions."""
        builder = VersionTreeBuilder()
        assert builder.build_versions() == []
        assert builder.build_dag() == []

    def test_single_entry(self):
        """Single entry should produce one version."""
        builder = VersionTreeBuilder()
        entry = ParsedLogEntry(
            line_number=1,
            timestamp=datetime(2024, 1, 1, 10, 0, 0),
            source="test",
            request_body={"name": "test", "age": 25},
        )
        builder.add_entries([entry])
        versions = builder.build_versions()
        assert len(versions) == 1
        assert versions[0].sample_count == 1

    def test_multiple_entries_same_structure(self):
        """Multiple entries with same structure should produce one version."""
        builder = VersionTreeBuilder()
        entries = [
            ParsedLogEntry(
                line_number=i,
                timestamp=datetime(2024, 1, i + 1, 10, 0, 0),
                source="test",
                request_body={"name": "test", "age": 25},
            )
            for i in range(5)
        ]
        builder.add_entries(entries)
        versions = builder.build_versions()
        assert len(versions) == 1
        assert versions[0].sample_count == 5

    def test_multiple_entries_different_structure(self):
        """Entries with different structures should produce multiple versions."""
        builder = VersionTreeBuilder()
        entries = [
            ParsedLogEntry(
                line_number=1,
                timestamp=datetime(2024, 1, 1, 10, 0, 0),
                source="test",
                request_body={"name": "test"},
            ),
            ParsedLogEntry(
                line_number=2,
                timestamp=datetime(2024, 1, 2, 10, 0, 0),
                source="test",
                request_body={"name": "test", "age": 25},
            ),
        ]
        builder.add_entries(entries)
        versions = builder.build_versions()
        assert len(versions) == 2

    def test_version_ordering(self):
        """Versions should be sorted by timestamp."""
        builder = VersionTreeBuilder()
        entries = [
            ParsedLogEntry(
                line_number=2,
                timestamp=datetime(2024, 1, 2, 10, 0, 0),
                source="test",
                request_body={"name": "test", "email": "a@b.com"},
            ),
            ParsedLogEntry(
                line_number=1,
                timestamp=datetime(2024, 1, 1, 10, 0, 0),
                source="test",
                request_body={"name": "test"},
            ),
        ]
        builder.add_entries(entries)
        versions = builder.build_versions()
        assert versions[0].timestamp_start < versions[1].timestamp_start

    def test_dag_edges_created(self):
        """Build DAG should create edges between versions."""
        builder = VersionTreeBuilder()
        entries = [
            ParsedLogEntry(
                line_number=1,
                timestamp=datetime(2024, 1, 1, 10, 0, 0),
                source="test",
                request_body={"name": "test"},
            ),
            ParsedLogEntry(
                line_number=2,
                timestamp=datetime(2024, 1, 2, 10, 0, 0),
                source="test",
                request_body={"name": "test", "age": 25},
            ),
        ]
        builder.add_entries(entries)
        builder.build_versions()
        edges = builder.build_dag()
        assert len(edges) == 1
        assert edges[0].transition_type in ("add", "modify")

    def test_detect_forks(self):
        """Should detect forks (overlapping versions)."""
        builder = VersionTreeBuilder()
        # Two entries with different structures but same day (overlapping time windows)
        entries = [
            ParsedLogEntry(
                line_number=1,
                timestamp=datetime(2024, 1, 1, 10, 0, 0),
                source="test",
                request_body={"name": "alice"},
            ),
            ParsedLogEntry(
                line_number=2,
                timestamp=datetime(2024, 1, 1, 10, 30, 0),
                source="test",
                request_body={"name": "bob", "age": 30},
            ),
            ParsedLogEntry(
                line_number=3,
                timestamp=datetime(2024, 1, 1, 11, 0, 0),
                source="test",
                request_body={"name": "charlie"},
            ),
            ParsedLogEntry(
                line_number=4,
                timestamp=datetime(2024, 1, 1, 11, 30, 0),
                source="test",
                request_body={"name": "diana", "email": "d@d.com"},
            ),
        ]
        builder.add_entries(entries)
        builder.build_versions()
        forks = builder.detect_forks()
        # Should have multiple versions with overlapping time windows
        assert len(forks) >= 1

    def test_detect_merges(self):
        """Should detect merges (same structure from different paths)."""
        builder = VersionTreeBuilder()
        # This test requires multiple versions with same hash
        # In practice, merges are detected when same hash appears at different times
        builder = VersionTreeBuilder()
        entries = [
            ParsedLogEntry(
                line_number=1,
                timestamp=datetime(2024, 1, 1, 10, 0, 0),
                source="test",
                request_body={"name": "test"},
            ),
        ]
        builder.add_entries(entries)
        builder.build_versions()
        # With only one version, no merges should be detected
        merges = builder.detect_merges()
        assert merges == []

    def test_hash_based_clustering(self):
        """Entries should be clustered by content hash."""
        builder = VersionTreeBuilder()
        entries = [
            ParsedLogEntry(
                line_number=1,
                timestamp=datetime(2024, 1, 1, 10, 0, 0),
                source="test",
                request_body={"name": "alice"},
            ),
            ParsedLogEntry(
                line_number=2,
                timestamp=datetime(2024, 1, 1, 11, 0, 0),
                source="test",
                request_body={"name": "bob"},
            ),
            ParsedLogEntry(
                line_number=3,
                timestamp=datetime(2024, 1, 2, 10, 0, 0),
                source="test",
                request_body={"name": "charlie", "age": 30},
            ),
        ]
        builder.add_entries(entries)
        versions = builder.build_versions()
        # First two entries have same structure (different names), third has extra field
        assert len(versions) == 2