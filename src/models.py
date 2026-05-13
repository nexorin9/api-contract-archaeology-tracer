"""Core data models for API Contract Archaeology Tracer."""

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class FieldType(str, Enum):
    """Field type enumeration."""

    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"
    ARRAY = "array"
    OBJECT = "object"
    NULL = "null"
    UNKNOWN = "unknown"


class FieldSnapshot(BaseModel):
    """Represents a snapshot of a field at a point in time."""

    path: str = Field(..., description="Dot-notation path to field, e.g. 'data.user.id'")
    field_type: FieldType = Field(..., description="Inferred field type")
    optional: bool = Field(default=False, description="Whether field is optional (not present in all samples)")
    frequency: float = Field(default=1.0, description="Frequency of appearance (0.0-1.0)")
    sample_values: list[Any] = Field(default_factory=list, description="Sample values for this field")
    nested_fields: list["FieldSnapshot"] = Field(default_factory=list, description="Nested sub-fields for objects")

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "path": self.path,
            "type": self.field_type.value,
            "optional": self.optional,
            "frequency": self.frequency,
            "sample_values": self.sample_values[:3],  # Limit sample values
            "nested_fields": [f.to_dict() for f in self.nested_fields],
        }


class ContractVersion(BaseModel):
    """Represents a version of the API contract."""

    hash: str = Field(..., description="SHA-256 hash of the field structure")
    timestamp_start: datetime = Field(..., description="Start of time window")
    timestamp_end: datetime = Field(..., description="End of time window")
    fields: list[FieldSnapshot] = Field(default_factory=list, description="List of fields in this version")
    sample_count: int = Field(default=0, description="Number of log entries in this version")
    confidence: float = Field(default=1.0, description="Confidence score (0.0-1.0)")
    version_label: Optional[str] = Field(None, description="Optional human-readable label")
    parent_hashes: list[str] = Field(default_factory=list, description="Parent version hashes (for DAG)")
    children_hashes: list[str] = Field(default_factory=list, description="Child version hashes (for DAG)")

    def field_count(self) -> int:
        """Get total number of fields (including nested)."""
        count = len(self.fields)
        for field in self.fields:
            count += self._count_nested(field)
        return count

    def _count_nested(self, field: FieldSnapshot) -> int:
        """Recursively count nested fields."""
        count = len(field.nested_fields)
        for nested in field.nested_fields:
            count += self._count_nested(nested)
        return count

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "hash": self.hash,
            "timestamp_start": self.timestamp_start.isoformat(),
            "timestamp_end": self.timestamp_end.isoformat(),
            "field_count": self.field_count(),
            "sample_count": self.sample_count,
            "confidence": self.confidence,
            "version_label": self.version_label,
            "parent_hashes": self.parent_hashes,
            "children_hashes": self.children_hashes,
            "fields": [f.to_dict() for f in self.fields],
        }


class LogEntry(BaseModel):
    """Represents a raw log entry."""

    raw: str = Field(..., description="Raw log line")
    line_number: int = Field(..., description="Line number in source file")
    timestamp: Optional[datetime] = Field(None, description="Parsed timestamp")
    source: str = Field(..., description="Log source (nginx, kong, etc.)")
    parseable: bool = Field(default=True, description="Whether the log was successfully parsed")

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "line_number": self.line_number,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "source": self.source,
            "parseable": self.parseable,
            "raw": self.raw[:200] if len(self.raw) > 200 else self.raw,  # Truncate for storage
        }


class ParsedLogEntry(BaseModel):
    """Represents a fully parsed log entry with HTTP details."""

    # Basic fields from LogEntry
    line_number: int
    timestamp: Optional[datetime]
    source: str
    parseable: bool = True

    # HTTP request fields
    method: Optional[str] = None
    path: Optional[str] = None
    query_string: Optional[str] = None
    http_version: Optional[str] = None

    # HTTP response fields
    status: Optional[int] = None
    body_size: Optional[int] = None

    # Timing fields
    response_time: Optional[float] = None  # milliseconds
    upstream_latency: Optional[float] = None

    # Kong-specific fields
    request_id: Optional[str] = None
    route: Optional[str] = None
    service: Optional[str] = None
    consumer: Optional[str] = None

    # Additional metadata
    user_agent: Optional[str] = None
    client_ip: Optional[str] = None
    server_ip: Optional[str] = None

    # Headers (for field extraction)
    request_headers: dict[str, str] = Field(default_factory=dict)
    response_headers: dict[str, str] = Field(default_factory=dict)

    # Body (JSON parsed if applicable)
    request_body: Optional[dict[str, Any]] = None
    response_body: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "line_number": self.line_number,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "source": self.source,
            "parseable": self.parseable,
            "method": self.method,
            "path": self.path,
            "query_string": self.query_string,
            "http_version": self.http_version,
            "status": self.status,
            "body_size": self.body_size,
            "response_time": self.response_time,
            "upstream_latency": self.upstream_latency,
            "request_id": self.request_id,
            "route": self.route,
            "service": self.service,
            "consumer": self.consumer,
            "user_agent": self.user_agent,
            "client_ip": self.client_ip,
            "server_ip": self.server_ip,
            "request_headers": self.request_headers,
            "response_headers": self.response_headers,
            "request_body": self.request_body,
            "response_body": self.response_body,
        }

    def extract_json_body_fields(self) -> dict[str, Any]:
        """Extract field structure from JSON body."""
        result = {}
        body = self.request_body or self.response_body
        if body and isinstance(body, dict):
            result = self._extract_fields_recursive(body, "")
        return result

    def _extract_fields_recursive(
        self, obj: Any, prefix: str
    ) -> dict[str, tuple[Any, str]]:
        """Recursively extract field paths and types."""
        fields = {}
        if isinstance(obj, dict):
            for key, value in obj.items():
                path = f"{prefix}.{key}" if prefix else key
                if isinstance(value, dict):
                    fields.update(self._extract_fields_recursive(value, path))
                elif isinstance(value, list) and len(value) > 0:
                    fields[path] = (type(value[0]).__name__, "array")
                    if isinstance(value[0], dict):
                        fields.update(self._extract_fields_recursive(value[0], f"{path}[]"))
                else:
                    fields[path] = (type(value).__name__, "scalar")
        return fields


class VersionEdge(BaseModel):
    """Represents an edge between two versions in the version graph."""

    source_hash: str = Field(..., description="Source version hash")
    target_hash: str = Field(..., description="Target version hash")
    transition_type: str = Field(..., description="Type of transition: 'add', 'remove', 'modify', 'merge', 'fork'")
    timestamp: datetime = Field(..., description="When this transition was detected")
    changed_fields: list[str] = Field(default_factory=list, description="List of changed field paths")

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "source_hash": self.source_hash,
            "target_hash": self.target_hash,
            "transition_type": self.transition_type,
            "timestamp": self.timestamp.isoformat(),
            "changed_fields": self.changed_fields,
        }