"""Diff detector - compares two contract versions at field level."""

from __future__ import annotations
from enum import Enum
from typing import Any
from src.models import ContractVersion, FieldSnapshot, FieldType


class DiffType(str, Enum):
    """Types of field-level differences."""

    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"


class FieldDiff(str, Enum):
    """Result of comparing two field snapshots."""

    IDENTICAL = "identical"
    TYPE_CHANGED = "type_changed"
    OPTIONAL_CHANGED = "optional_changed"
    BOTH_CHANGED = "both_changed"


class FieldComparison:
    """Represents a comparison between two field snapshots."""

    def __init__(
        self,
        path: str,
        diff_type: DiffType,
        comparison_result: FieldComparison | None = None,
        before_type: FieldType | None = None,
        after_type: FieldType | None = None,
        before_optional: bool | None = None,
        after_optional: bool | None = None,
    ):
        self.path = path
        self.diff_type = diff_type
        self.comparison_result = comparison_result
        self.before_type = before_type
        self.after_type = after_type
        self.before_optional = before_optional
        self.after_optional = after_optional

    def __repr__(self) -> str:
        return f"FieldComparison(path={self.path}, diff_type={self.diff_type})"


class VersionDiff:
    """Result of comparing two contract versions."""

    def __init__(
        self,
        version_a: ContractVersion,
        version_b: ContractVersion,
        added: list[str] | None = None,
        removed: list[str] | None = None,
        modified: list[str] | None = None,
        nested_diffs: dict[str, "VersionDiff"] | None = None,
    ):
        self.version_a = version_a
        self.version_b = version_b
        self.added = added or []
        self.removed = removed or []
        self.modified = modified or []
        self.nested_diffs = nested_diffs or {}

    def __getitem__(self, key: str):
        """Allow dict-style access for CLI compatibility."""
        return getattr(self, key)

    @property
    def total_changes(self) -> int:
        """Total number of changes."""
        return len(self.added) + len(self.removed) + len(self.modified)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "version_a": self.version_a.hash[:8],
            "version_b": self.version_b.hash[:8],
            "added": self.added,
            "removed": self.removed,
            "modified": self.modified,
            "total_changes": self.total_changes,
            "nested_diffs": {k: v.to_dict() for k, v in self.nested_diffs.items()},
        }


def compare_field_snapshots(
    before: FieldSnapshot | None, after: FieldSnapshot | None
) -> FieldComparison:
    """Compare two field snapshots.

    Returns a FieldComparison indicating the type of difference.
    """
    if before is None and after is not None:
        return FieldComparison(
            path=after.path,
            diff_type=DiffType.ADDED,
            comparison_result=None,
            after_type=after.field_type,
            after_optional=after.optional,
        )

    if before is not None and after is None:
        return FieldComparison(
            path=before.path,
            diff_type=DiffType.REMOVED,
            comparison_result=None,
            before_type=before.field_type,
            before_optional=before.optional,
        )

    if before is None and after is None:
        raise ValueError("Both before and after cannot be None")

    # Both exist - compare
    diff_type = DiffType.MODIFIED
    comparison_result = FieldComparison(
        path=before.path,
        diff_type=DiffType.MODIFIED,
        comparison_result=None,
    )

    # Check what changed
    type_changed = before.field_type != after.field_type
    optional_changed = before.optional != after.optional

    if not type_changed and not optional_changed:
        # Actually identical
        return FieldComparison(
            path=before.path,
            diff_type=DiffType.MODIFIED,
            comparison_result=FieldComparison(
                path=before.path,
                diff_type=DiffType.MODIFIED,
                comparison_result=None,
            ),
        )

    return FieldComparison(
        path=before.path,
        diff_type=diff_type,
        comparison_result=comparison_result,
        before_type=before.field_type,
        after_type=after.field_type,
        before_optional=before.optional,
        after_optional=after.optional,
    )


def compute_version_diff(
    version_a: ContractVersion, version_b: ContractVersion
) -> VersionDiff:
    """Compute field-level differences between two contract versions.

    Returns a VersionDiff with:
    - added: fields only in version_b
    - removed: fields only in version_a
    - modified: fields in both but with changes
    """
    fields_a = {f.path: f for f in version_a.fields}
    fields_b = {f.path: f for f in version_b.fields}

    paths_a = set(fields_a.keys())
    paths_b = set(fields_b.keys())

    # Fields only in B are added
    added = sorted(paths_b - paths_a)

    # Fields only in A are removed
    removed = sorted(paths_a - paths_b)

    # Fields in both - check for modifications
    common_paths = paths_a & paths_b
    modified = []

    for path in common_paths:
        snap_a = fields_a[path]
        snap_b = fields_b[path]

        # Check type change
        if snap_a.field_type != snap_b.field_type:
            modified.append(path)
            continue

        # Check optional change
        if snap_a.optional != snap_b.optional:
            modified.append(path)
            continue

        # Check nested fields recursively
        if snap_a.nested_fields or snap_b.nested_fields:
            # Compare nested structures
            nested_diff = compare_nested_fields(
                snap_a.nested_fields, snap_b.nested_fields, path
            )
            if nested_diff.total_changes > 0:
                modified.append(path)

    modified = sorted(modified)

    return VersionDiff(
        version_a=version_a,
        version_b=version_b,
        added=added,
        removed=removed,
        modified=modified,
    )


def compare_nested_fields(
    fields_a: list[FieldSnapshot],
    fields_b: list[FieldSnapshot],
    parent_path: str,
    timestamp_start: Any = None,
    timestamp_end: Any = None,
) -> VersionDiff:
    """Compare nested field snapshots recursively."""
    # Create dummy versions for the diff result
    from datetime import datetime

    dummy_version_a = ContractVersion(
        hash="nested_a",
        timestamp_start=timestamp_start or datetime.now(),
        timestamp_end=timestamp_end or datetime.now(),
        fields=fields_a,
    )
    dummy_version_b = ContractVersion(
        hash="nested_b",
        timestamp_start=timestamp_start or datetime.now(),
        timestamp_end=timestamp_end or datetime.now(),
        fields=fields_b,
    )

    return compute_version_diff(dummy_version_a, dummy_version_b)


def format_diff_output(diff: VersionDiff, verbose: bool = False) -> str:
    """Format a version diff as a human-readable string.

    Output format:
    + field.name     (green, added)
    - field.name     (red, removed)
    ~ field.name     (yellow, modified)
    """
    lines = []

    # Header
    lines.append(f"对比版本 {diff.version_a.hash[:8]} → {diff.version_b.hash[:8]}")
    lines.append(f"变更总数: {diff.total_changes} (+{len(diff.added)} -{len(diff.removed)} ~{len(diff.modified)})")
    lines.append("")

    if not diff.added and not diff.removed and not diff.modified:
        lines.append("无变更")
        return "\n".join(lines)

    # Added fields
    for path in diff.added:
        prefix = "+"
        if verbose:
            field_b = next((f for f in diff.version_b.fields if f.path == path), None)
            if field_b:
                lines.append(f"{prefix} {path} ({field_b.field_type.value})")
            else:
                lines.append(f"{prefix} {path}")
        else:
            lines.append(f"{prefix} {path}")

    # Removed fields
    for path in diff.removed:
        prefix = "-"
        if verbose:
            field_a = next((f for f in diff.version_a.fields if f.path == path), None)
            if field_a:
                lines.append(f"{prefix} {path} ({field_a.field_type.value})")
            else:
                lines.append(f"{prefix} {path}")
        else:
            lines.append(f"{prefix} {path}")

    # Modified fields
    for path in diff.modified:
        prefix = "~"
        if verbose:
            field_a = next((f for f in diff.version_a.fields if f.path == path), None)
            field_b = next((f for f in diff.version_b.fields if f.path == path), None)
            if field_a and field_b:
                changes = []
                if field_a.field_type != field_b.field_type:
                    changes.append(f"类型: {field_a.field_type.value} → {field_b.field_type.value}")
                if field_a.optional != field_b.optional:
                    changes.append(f"可选: {field_a.optional} → {field_b.optional}")
                lines.append(f"{prefix} {path} ({', '.join(changes)})")
            else:
                lines.append(f"{prefix} {path}")
        else:
            lines.append(f"{prefix} {path}")

    return "\n".join(lines)


class DiffDetector:
    """Detector for field-level differences between contract versions."""

    def __init__(self):
        self.diff_history: list[VersionDiff] = []

    def add_diff(self, diff: VersionDiff) -> None:
        """Record a diff for later analysis."""
        self.diff_history.append(diff)

    def detect_diff(self, version_a: ContractVersion, version_b: ContractVersion) -> VersionDiff:
        """Detect field-level differences between two contract versions."""
        diff = compute_version_diff(version_a, version_b)
        self.add_diff(diff)
        return diff

    def detect_type_inference_changes(
        self, before: ContractVersion, after: ContractVersion
    ) -> list[tuple[str, str, str]]:
        """Detect fields where type inference changed between versions.

        Returns list of (path, old_type, new_type) tuples.
        """
        changes = []
        fields_a = {f.path: f for f in before.fields}
        fields_b = {f.path: f for f in after.fields}

        for path in set(fields_a.keys()) & set(fields_b.keys()):
            type_a = fields_a[path].field_type
            type_b = fields_b[path].field_type
            if type_a != type_b:
                changes.append((path, type_a.value, type_b.value))

        return changes

    def detect_optionality_changes(
        self, before: ContractVersion, after: ContractVersion
    ) -> list[tuple[str, bool, bool]]:
        """Detect fields where optionality changed.

        Returns list of (path, was_optional, now_optional) tuples.
        """
        changes = []
        fields_a = {f.path: f for f in before.fields}
        fields_b = {f.path: f for f in after.fields}

        for path in set(fields_a.keys()) & set(fields_b.keys()):
            opt_a = fields_a[path].optional
            opt_b = fields_b[path].optional
            if opt_a != opt_b:
                changes.append((path, opt_a, opt_b))

        return changes

    def detect_new_required_fields(
        self, before: ContractVersion, after: ContractVersion
    ) -> list[str]:
        """Detect fields that became required (optional → required).

        Returns list of field paths that changed from optional to required.
        """
        new_required = []
        fields_a = {f.path: f for f in before.fields}
        fields_b = {f.path: f for f in after.fields}

        for path in fields_a:
            if path in fields_b:
                if fields_a[path].optional and not fields_b[path].optional:
                    new_required.append(path)

        return new_required

    def detect_strictening_changes(
        self, before: ContractVersion, after: ContractVersion
    ) -> list[str]:
        """Detect fields that became more strict (e.g., optional → required).

        Returns list of field paths that indicate contract stricting.
        """
        stricting = []

        # Fields that became required
        new_required = self.detect_new_required_fields(before, after)
        stricting.extend(new_required)

        # Fields with type narrowing (object → string, etc.)
        fields_a = {f.path: f for f in before.fields}
        fields_b = {f.path: f for f in after.fields}

        type_order = ["unknown", "null", "string", "number", "boolean", "array", "object"]

        for path in set(fields_a.keys()) & set(fields_b.keys()):
            type_a = fields_a[path].field_type
            type_b = fields_b[path].field_type

            # Check if type became more specific (lower in type_order means more specific)
            if type_a in type_order and type_b in type_order:
                idx_a = type_order.index(type_a.value)
                idx_b = type_order.index(type_b.value)
                # If B is more specific (lower index), it's strictening
                if idx_b < idx_a:
                    stricting.append(path)

        return stricting


class ChangeReason(str, Enum):
    """Reasons for contract changes."""

    SPECIFICATION_STRENGTHENING = "规范强化"  # optional → required, type narrowing
    INTERFACE_EXTENSION = "接口扩展"  # new fields added
    FIELD_DEPRECATION = "字段废弃"  # fields removed
    TYPE_NORMALIZATION = "类型规范化"  # type changed to more standard form
    OPTIONALITY_RELAXING = "可选性放宽"  # required → optional
    STRUCTURE_REFACTORING = "结构重构"  # nested structure changes


class ChangePattern(str, Enum):
    """Patterns of field changes."""

    OPTIONAL_TO_REQUIRED = "optional_to_required"
    REQUIRED_TO_OPTIONAL = "required_to_optional"
    NEW_FIELD_ADDED = "new_field_added"
    FIELD_REMOVED = "field_removed"
    TYPE_NARROWING = "type_narrowing"  # e.g., object → string
    TYPE_BROADENING = "type_broadening"  # e.g., string → object
    TYPE_NORMALIZED = "type_normalized"  # e.g., unknown → string
    NESTED_STRUCTURE_CHANGED = "nested_structure_changed"


class FieldChangeReason:
    """Represents the reason for a single field change."""

    def __init__(
        self,
        path: str,
        pattern: ChangePattern,
        reason: ChangeReason,
        description: str,
        severity: str = "minor",  # minor, major, breaking
    ):
        self.path = path
        self.pattern = pattern
        self.reason = reason
        self.description = description
        self.severity = severity

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "pattern": self.pattern.value if isinstance(self.pattern, Enum) else self.pattern,
            "reason": self.reason.value if isinstance(self.reason, Enum) else self.reason,
            "description": self.description,
            "severity": self.severity,
        }


class ChangeReasonInferrer:
    """Infers change reasons from field-level differences."""

    # Type specificity order (higher index = more general/restrictive = narrowing)
    # object > array > boolean > number > string > null > unknown
    # Going from number to string = broader (less specific), string can hold more
    TYPE_ORDER = ["object", "array", "boolean", "number", "string", "null", "unknown"]

    def __init__(self):
        self.change_reasons: list[FieldChangeReason] = []

    def infer_from_version_diff(self, diff: VersionDiff) -> list[FieldChangeReason]:
        """Infer change reasons from a VersionDiff."""
        reasons = []

        # Analyze added fields
        for path in diff.added:
            reason = self._infer_added_reason(diff.version_b, path)
            reasons.append(reason)

        # Analyze removed fields
        for path in diff.removed:
            reason = self._infer_removed_reason(diff.version_a, path)
            reasons.append(reason)

        # Analyze modified fields
        for path in diff.modified:
            field_a = next((f for f in diff.version_a.fields if f.path == path), None)
            field_b = next((f for f in diff.version_b.fields if f.path == path), None)
            if field_a and field_b:
                reason = self._infer_modified_reason(path, field_a, field_b)
                reasons.append(reason)

        self.change_reasons = reasons
        return reasons

    def _infer_added_reason(
        self, version: ContractVersion, path: str
    ) -> FieldChangeReason:
        """Infer reason for added field."""
        field = next((f for f in version.fields if f.path == path), None)
        pattern = ChangePattern.NEW_FIELD_ADDED

        #判断必填还是可选
        if field and not field.optional:
            reason = ChangeReason.INTERFACE_EXTENSION
            description = f"新增必填字段 '{path}'，可能是接口扩展或规范新增要求"
            severity = "breaking"
        else:
            reason = ChangeReason.INTERFACE_EXTENSION
            description = f"新增可选字段 '{path}'，可能是接口功能扩展"
            severity = "minor"

        return FieldChangeReason(
            path=path,
            pattern=pattern,
            reason=reason,
            description=description,
            severity=severity,
        )

    def _infer_removed_reason(
        self, version: ContractVersion, path: str
    ) -> FieldChangeReason:
        """Infer reason for removed field."""
        pattern = ChangePattern.FIELD_REMOVED
        reason = ChangeReason.FIELD_DEPRECATION
        description = f"字段 '{path}' 已被移除，可能是字段废弃或接口收缩"
        severity = "breaking"

        return FieldChangeReason(
            path=path,
            pattern=pattern,
            reason=reason,
            description=description,
            severity=severity,
        )

    def _infer_modified_reason(
        self, path: str, field_a: FieldSnapshot, field_b: FieldSnapshot
    ) -> FieldChangeReason:
        """Infer reason for modified field."""
        # Check optionality change first
        if field_a.optional and not field_b.optional:
            pattern = ChangePattern.OPTIONAL_TO_REQUIRED
            reason = ChangeReason.SPECIFICATION_STRENGTHENING
            description = f"字段 '{path}' 从可选变为必填，规范强化"
            severity = "major"
        elif not field_a.optional and field_b.optional:
            pattern = ChangePattern.REQUIRED_TO_OPTIONAL
            reason = ChangeReason.OPTIONALITY_RELAXING
            description = f"字段 '{path}' 从必填变为可选，约束放宽"
            severity = "minor"
        # Check type narrowing (more specific)
        elif field_a.field_type != field_b.field_type:
            type_a_idx = self._get_type_index(field_a.field_type)
            type_b_idx = self._get_type_index(field_b.field_type)

            if type_b_idx < type_a_idx:
                pattern = ChangePattern.TYPE_NARROWING
                reason = ChangeReason.SPECIFICATION_STRENGTHENING
                description = f"字段 '{path}' 类型收窄 ({field_a.field_type.value} → {field_b.field_type.value})，规范强化"
                severity = "major"
            elif type_b_idx > type_a_idx:
                pattern = ChangePattern.TYPE_BROADENING
                reason = ChangeReason.TYPE_NORMALIZATION
                description = f"字段 '{path}' 类型放宽 ({field_a.field_type.value} → {field_b.field_type.value})，类型规范化"
                severity = "minor"
            else:
                pattern = ChangePattern.TYPE_NORMALIZED
                reason = ChangeReason.TYPE_NORMALIZATION
                description = f"字段 '{path}' 类型变更 ({field_a.field_type.value} → {field_b.field_type.value})"
                severity = "minor"
        else:
            # Fallback: nested structure change
            pattern = ChangePattern.NESTED_STRUCTURE_CHANGED
            reason = ChangeReason.STRUCTURE_REFACTORING
            description = f"字段 '{path}' 嵌套结构发生变化"
            severity = "minor"

        return FieldChangeReason(
            path=path,
            pattern=pattern,
            reason=reason,
            description=description,
            severity=severity,
        )

    def _get_type_index(self, field_type: FieldType) -> int:
        """Get type specificity index (lower = more specific)."""
        type_str = field_type.value if hasattr(field_type, 'value') else str(field_type)
        if type_str in self.TYPE_ORDER:
            return self.TYPE_ORDER.index(type_str)
        return 0

    def generate_chinese_summary(self, reasons: list[FieldChangeReason]) -> str:
        """Generate Chinese summary of change reasons."""
        if not reasons:
            return "无变更原因"

        lines = []
        lines.append("=" * 50)
        lines.append("变更原因分析")
        lines.append("=" * 50)

        # Count by reason
        reason_counts: dict[str, int] = {}
        for r in reasons:
            reason_key = r.reason.value if isinstance(r.reason, Enum) else r.reason
            reason_counts[reason_key] = reason_counts.get(reason_key, 0) + 1

        # Summary by category
        lines.append("")
        lines.append("【变更类型统计】")
        for reason, count in sorted(reason_counts.items(), key=lambda x: -x[1]):
            lines.append(f"  {reason}: {count} 处")

        # Severity breakdown
        severity_counts = {"breaking": 0, "major": 0, "minor": 0}
        for r in reasons:
            severity = r.severity
            severity_counts[severity] = severity_counts.get(severity, 0) + 1

        lines.append("")
        lines.append("【严重程度】")
        lines.append(f"  破坏性变更 (breaking): {severity_counts.get('breaking', 0)} 处")
        lines.append(f"  主要变更 (major): {severity_counts.get('major', 0)} 处")
        lines.append(f"  次要变更 (minor): {severity_counts.get('minor', 0)} 处")

        # Detailed breakdown
        lines.append("")
        lines.append("【详细变更原因】")

        # Group by reason
        grouped: dict[str, list[FieldChangeReason]] = {}
        for r in reasons:
            key = r.reason.value if isinstance(r.reason, Enum) else r.reason
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(r)

        for reason, items in grouped.items():
            lines.append(f"\n  ◆ {reason}")
            for item in items:
                severity_marker = {
                    "breaking": "🔴",
                    "major": "🟡",
                    "minor": "🟢"
                }.get(item.severity, "⚪")
                lines.append(f"    {severity_marker} {item.description}")

        lines.append("")
        lines.append("=" * 50)

        return "\n".join(lines)

    def save_change_reason_log(
        self,
        reasons: list[FieldChangeReason],
        output_path: str,
        version_a_hash: str,
        version_b_hash: str,
    ) -> None:
        """Save change reason log to JSON file."""
        import json
        from datetime import datetime

        log_data = {
            "version_a": version_a_hash,
            "version_b": version_b_hash,
            "generated_at": datetime.now().isoformat(),
            "summary": {
                "total_changes": len(reasons),
                "by_reason": self._count_by_reason(reasons),
                "by_severity": self._count_by_severity(reasons),
            },
            "changes": [r.to_dict() for r in reasons],
        }

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(log_data, f, ensure_ascii=False, indent=2)

    def _count_by_reason(self, reasons: list[FieldChangeReason]) -> dict[str, int]:
        counts = {}
        for r in reasons:
            key = r.reason.value if isinstance(r.reason, Enum) else r.reason
            counts[key] = counts.get(key, 0) + 1
        return counts

    def _count_by_severity(self, reasons: list[FieldChangeReason]) -> dict[str, int]:
        counts = {}
        for r in reasons:
            counts[r.severity] = counts.get(r.severity, 0) + 1
        return counts


def infer_change_reasons(diff: VersionDiff) -> list[FieldChangeReason]:
    """Convenience function to infer change reasons from a VersionDiff."""
    inferrer = ChangeReasonInferrer()
    return inferrer.infer_from_version_diff(diff)


# Aliases for CLI compatibility
FieldDiffDetector = DiffDetector
ChangeReasonAnalyzer = ChangeReasonInferrer
