"""Unit tests for core data models."""

import pytest
from datetime import datetime

from src.models import (
    FieldType,
    FieldSnapshot,
    ContractVersion,
    LogEntry,
    ParsedLogEntry,
    VersionEdge,
)


class TestFieldType:
    """Tests for FieldType enum."""

    def test_field_type_values(self):
        """Test FieldType enum values."""
        assert FieldType.STRING.value == "string"
        assert FieldType.NUMBER.value == "number"
        assert FieldType.BOOLEAN.value == "boolean"
        assert FieldType.ARRAY.value == "array"
        assert FieldType.OBJECT.value == "object"
        assert FieldType.NULL.value == "null"
        assert FieldType.UNKNOWN.value == "unknown"


class TestFieldSnapshot:
    """Tests for FieldSnapshot model."""

    def test_create_field_snapshot(self):
        """Test creating a FieldSnapshot."""
        field = FieldSnapshot(
            path="data.user.id",
            field_type=FieldType.NUMBER,
            optional=False,
            frequency=1.0,
        )
        assert field.path == "data.user.id"
        assert field.field_type == FieldType.NUMBER
        assert field.optional is False
        assert field.frequency == 1.0

    def test_to_dict(self):
        """Test converting FieldSnapshot to dictionary."""
        field = FieldSnapshot(
            path="name",
            field_type=FieldType.STRING,
            optional=True,
            frequency=0.8,
            sample_values=["test", "example"],
        )
        result = field.to_dict()
        assert result["path"] == "name"
        assert result["type"] == "string"
        assert result["optional"] is True
        assert result["frequency"] == 0.8


class TestContractVersion:
    """Tests for ContractVersion model."""

    def test_create_contract_version(self):
        """Test creating a ContractVersion."""
        version = ContractVersion(
            hash="abc123",
            timestamp_start=datetime(2024, 1, 1),
            timestamp_end=datetime(2024, 1, 2),
            sample_count=100,
        )
        assert version.hash == "abc123"
        assert version.sample_count == 100

    def test_field_count_empty(self):
        """Test field_count with no fields."""
        version = ContractVersion(
            hash="abc123",
            timestamp_start=datetime(2024, 1, 1),
            timestamp_end=datetime(2024, 1, 2),
        )
        assert version.field_count() == 0

    def test_field_count_with_fields(self):
        """Test field_count with nested fields."""
        nested = FieldSnapshot(path="user", field_type=FieldType.OBJECT, nested_fields=[])
        version = ContractVersion(
            hash="abc123",
            timestamp_start=datetime(2024, 1, 1),
            timestamp_end=datetime(2024, 1, 2),
            fields=[
                FieldSnapshot(path="id", field_type=FieldType.NUMBER),
                nested,
            ],
        )
        # id + user (nested has 0 children) = 2
        assert version.field_count() == 2


class TestLogEntry:
    """Tests for LogEntry model."""

    def test_create_log_entry(self):
        """Test creating a LogEntry."""
        entry = LogEntry(
            raw='127.0.0.1 - - [01/Jan/2024:00:00:01 +0000] "GET /api/users HTTP/1.1" 200 123',
            line_number=1,
            source="nginx",
        )
        assert entry.line_number == 1
        assert entry.source == "nginx"
        assert entry.parseable is True


class TestParsedLogEntry:
    """Tests for ParsedLogEntry model."""

    def test_create_parsed_entry(self):
        """Test creating a ParsedLogEntry."""
        entry = ParsedLogEntry(
            line_number=1,
            timestamp=datetime(2024, 1, 1, 12, 0, 0),
            source="nginx",
            method="GET",
            path="/api/users",
            status=200,
        )
        assert entry.method == "GET"
        assert entry.path == "/api/users"
        assert entry.status == 200

    def test_extract_json_body_fields(self):
        """Test extracting fields from JSON body."""
        entry = ParsedLogEntry(
            line_number=1,
            source="nginx",
            timestamp=datetime(2024, 1, 1, 12, 0, 0),
            request_body={"user": {"id": 123, "name": "test"}},
        )
        fields = entry.extract_json_body_fields()
        assert "user" in fields or "user.id" in fields or "user.name" in fields


class TestVersionEdge:
    """Tests for VersionEdge model."""

    def test_create_version_edge(self):
        """Test creating a VersionEdge."""
        edge = VersionEdge(
            source_hash="abc123",
            target_hash="def456",
            transition_type="add",
            timestamp=datetime(2024, 1, 1),
            changed_fields=["new_field"],
        )
        assert edge.source_hash == "abc123"
        assert edge.target_hash == "def456"
        assert edge.transition_type == "add"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])