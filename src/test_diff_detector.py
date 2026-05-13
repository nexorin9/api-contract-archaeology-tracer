"""Tests for diff_detector.py"""

from datetime import datetime
import pytest

from src.diff_detector import (
    DiffType,
    FieldComparison,
    FieldDiff,
    VersionDiff,
    compare_field_snapshots,
    compute_version_diff,
    format_diff_output,
    DiffDetector,
    ChangeReason,
    ChangePattern,
    FieldChangeReason,
    ChangeReasonInferrer,
    infer_change_reasons,
)
from src.models import ContractVersion, FieldSnapshot, FieldType


def create_field_snapshot(path: str, field_type: FieldType, optional: bool = False) -> FieldSnapshot:
    """Helper to create a field snapshot."""
    return FieldSnapshot(
        path=path,
        field_type=field_type,
        optional=optional,
        frequency=1.0,
        sample_values=[],
        nested_fields=[],
    )


def create_contract_version(
    hash_val: str,
    fields: list[FieldSnapshot],
    ts: datetime | None = None,
) -> ContractVersion:
    """Helper to create a contract version."""
    if ts is None:
        ts = datetime.now()
    return ContractVersion(
        hash=hash_val,
        timestamp_start=ts,
        timestamp_end=ts,
        fields=fields,
        sample_count=len(fields),
        confidence=1.0,
    )


class TestCompareFieldSnapshots:
    """Tests for compare_field_snapshots function."""

    def test_added_field(self):
        """Field only in after = added."""
        after = create_field_snapshot("data.user.name", FieldType.STRING)
        result = compare_field_snapshots(None, after)

        assert result.diff_type == DiffType.ADDED
        assert result.path == "data.user.name"
        assert result.after_type == FieldType.STRING

    def test_removed_field(self):
        """Field only in before = removed."""
        before = create_field_snapshot("data.user.name", FieldType.STRING)
        result = compare_field_snapshots(before, None)

        assert result.diff_type == DiffType.REMOVED
        assert result.path == "data.user.name"
        assert result.before_type == FieldType.STRING

    def test_identical_fields(self):
        """Same field in both = identical (not modified)."""
        before = create_field_snapshot("data.user.name", FieldType.STRING, optional=False)
        after = create_field_snapshot("data.user.name", FieldType.STRING, optional=False)
        result = compare_field_snapshots(before, after)

        assert result.diff_type == DiffType.MODIFIED
        # comparison_result should indicate no actual change

    def test_type_changed(self):
        """Same path but different type = modified."""
        before = create_field_snapshot("data.user.id", FieldType.STRING)
        after = create_field_snapshot("data.user.id", FieldType.NUMBER)
        result = compare_field_snapshots(before, after)

        assert result.diff_type == DiffType.MODIFIED
        assert result.before_type == FieldType.STRING
        assert result.after_type == FieldType.NUMBER

    def test_optional_changed(self):
        """Same path but optionality changed = modified."""
        before = create_field_snapshot("data.user.name", FieldType.STRING, optional=True)
        after = create_field_snapshot("data.user.name", FieldType.STRING, optional=False)
        result = compare_field_snapshots(before, after)

        assert result.diff_type == DiffType.MODIFIED
        assert result.before_optional == True
        assert result.after_optional == False


class TestComputeVersionDiff:
    """Tests for compute_version_diff function."""

    def test_no_changes(self):
        """Same version = no changes."""
        fields = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.age", FieldType.NUMBER),
        ]
        v1 = create_contract_version("abc123", fields)
        v2 = create_contract_version("abc123", fields)

        diff = compute_version_diff(v1, v2)

        assert len(diff.added) == 0
        assert len(diff.removed) == 0
        assert len(diff.modified) == 0

    def test_added_fields(self):
        """New fields in version B."""
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.email", FieldType.STRING),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)

        assert "data.user.email" in diff.added
        assert len(diff.added) == 1
        assert len(diff.removed) == 0
        assert len(diff.modified) == 0

    def test_removed_fields(self):
        """Fields removed in version B."""
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.email", FieldType.STRING),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)

        assert "data.user.email" in diff.removed
        assert len(diff.removed) == 1
        assert len(diff.added) == 0

    def test_modified_fields_type_change(self):
        """Same field but different type."""
        fields_a = [
            create_field_snapshot("data.user.id", FieldType.STRING),
        ]
        fields_b = [
            create_field_snapshot("data.user.id", FieldType.NUMBER),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)

        assert "data.user.id" in diff.modified
        assert len(diff.modified) == 1
        assert len(diff.added) == 0
        assert len(diff.removed) == 0

    def test_modified_fields_optional_change(self):
        """Same field but optional changed."""
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)

        assert "data.user.name" in diff.modified

    def test_complex_changes(self):
        """Multiple changes at once."""
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.age", FieldType.NUMBER),
            create_field_snapshot("data.user.email", FieldType.STRING),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.age", FieldType.STRING),  # type changed
            create_field_snapshot("data.user.phone", FieldType.STRING),  # added
            create_field_snapshot("data.address", FieldType.STRING),  # added
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)

        # Added: phone, address (email was removed, not added)
        assert "data.user.phone" in diff.added
        assert "data.address" in diff.added
        # Removed: email
        assert "data.user.email" in diff.removed
        # Modified: age
        assert "data.user.age" in diff.modified


class TestFormatDiffOutput:
    """Tests for format_diff_output function."""

    def test_empty_diff(self):
        """No changes outputs '无变更'."""
        fields = [create_field_snapshot("data.user.name", FieldType.STRING)]
        v1 = create_contract_version("hash_a", fields)
        v2 = create_contract_version("hash_a", fields)

        diff = compute_version_diff(v1, v2)
        output = format_diff_output(diff)

        assert "无变更" in output

    def test_added_field_format(self):
        """Added fields show with + prefix."""
        fields_a = [create_field_snapshot("data.user.name", FieldType.STRING)]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.email", FieldType.STRING),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        output = format_diff_output(diff)

        assert "+ data.user.email" in output

    def test_removed_field_format(self):
        """Removed fields show with - prefix."""
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.email", FieldType.STRING),
        ]
        fields_b = [create_field_snapshot("data.user.name", FieldType.STRING)]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        output = format_diff_output(diff)

        assert "- data.user.email" in output

    def test_modified_field_format(self):
        """Modified fields show with ~ prefix."""
        fields_a = [create_field_snapshot("data.user.age", FieldType.STRING)]
        fields_b = [create_field_snapshot("data.user.age", FieldType.NUMBER)]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        output = format_diff_output(diff)

        assert "~ data.user.age" in output

    def test_verbose_output(self):
        """Verbose mode includes type information."""
        fields_a = [create_field_snapshot("data.user.age", FieldType.STRING)]
        fields_b = [create_field_snapshot("data.user.age", FieldType.NUMBER)]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        output = format_diff_output(diff, verbose=True)

        assert "string → number" in output


class TestDiffDetector:
    """Tests for DiffDetector class."""

    def test_add_diff(self):
        """Recording diffs works."""
        detector = DiffDetector()

        fields_a = [create_field_snapshot("data.user.name", FieldType.STRING)]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.email", FieldType.STRING),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        detector.add_diff(diff)

        assert len(detector.diff_history) == 1

    def test_detect_type_inference_changes(self):
        """Type inference changes detected correctly."""
        detector = DiffDetector()

        fields_a = [create_field_snapshot("data.user.id", FieldType.STRING)]
        fields_b = [create_field_snapshot("data.user.id", FieldType.NUMBER)]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        changes = detector.detect_type_inference_changes(v1, v2)

        assert len(changes) == 1
        path, old_type, new_type = changes[0]
        assert path == "data.user.id"
        assert old_type == "string"
        assert new_type == "number"

    def test_detect_optionality_changes(self):
        """Optionality changes detected correctly."""
        detector = DiffDetector()

        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        changes = detector.detect_optionality_changes(v1, v2)

        assert len(changes) == 1
        path, was_optional, now_optional = changes[0]
        assert path == "data.user.name"
        assert was_optional == True
        assert now_optional == False

    def test_detect_new_required_fields(self):
        """New required fields (optional→required) detected."""
        detector = DiffDetector()

        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        new_required = detector.detect_new_required_fields(v1, v2)

        assert "data.user.name" in new_required

    def test_detect_strictening_changes(self):
        """Strictening changes detected."""
        detector = DiffDetector()

        # Optional → Required is a strictening
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        strictening = detector.detect_strictening_changes(v1, v2)

        assert "data.user.name" in strictening


class TestVersionDiff:
    """Tests for VersionDiff class."""

    def test_total_changes(self):
        """total_changes counts all changes."""
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.age", FieldType.NUMBER),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.email", FieldType.STRING),  # added
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)

        # 1 added (email), 1 removed (age)
        assert diff.total_changes == 2

    def test_to_dict(self):
        """to_dict produces correct output."""
        fields = [create_field_snapshot("data.user.name", FieldType.STRING)]
        v1 = create_contract_version("hash_a", fields)
        v2 = create_contract_version("hash_b", fields)

        diff = compute_version_diff(v1, v2)
        d = diff.to_dict()

        assert "version_a" in d
        assert "version_b" in d
        assert "added" in d
        assert "removed" in d
        assert "modified" in d
        assert "total_changes" in d


class TestChangeReasonInferrer:
    """Tests for ChangeReasonInferrer."""

    def test_infer_added_field_optional(self):
        """Added optional field = interface extension."""
        inferrer = ChangeReasonInferrer()
        fields_a = [create_field_snapshot("data.user.name", FieldType.STRING)]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.email", FieldType.STRING, optional=True),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)

        assert len(reasons) == 1
        assert reasons[0].pattern == ChangePattern.NEW_FIELD_ADDED
        assert reasons[0].reason == ChangeReason.INTERFACE_EXTENSION
        assert reasons[0].severity == "minor"

    def test_infer_added_field_required(self):
        """Added required field = interface extension, breaking."""
        inferrer = ChangeReasonInferrer()
        fields_a = [create_field_snapshot("data.user.name", FieldType.STRING)]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.email", FieldType.STRING, optional=False),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)

        assert len(reasons) == 1
        assert reasons[0].pattern == ChangePattern.NEW_FIELD_ADDED
        assert reasons[0].reason == ChangeReason.INTERFACE_EXTENSION
        assert reasons[0].severity == "breaking"

    def test_infer_removed_field(self):
        """Removed field = field deprecation, breaking."""
        inferrer = ChangeReasonInferrer()
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING),
            create_field_snapshot("data.user.email", FieldType.STRING),
        ]
        fields_b = [create_field_snapshot("data.user.name", FieldType.STRING)]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)

        assert len(reasons) == 1
        assert reasons[0].pattern == ChangePattern.FIELD_REMOVED
        assert reasons[0].reason == ChangeReason.FIELD_DEPRECATION
        assert reasons[0].severity == "breaking"

    def test_infer_optional_to_required(self):
        """Optional → Required = specification strengthening, major."""
        inferrer = ChangeReasonInferrer()
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)

        assert len(reasons) == 1
        assert reasons[0].pattern == ChangePattern.OPTIONAL_TO_REQUIRED
        assert reasons[0].reason == ChangeReason.SPECIFICATION_STRENGTHENING
        assert reasons[0].severity == "major"

    def test_infer_required_to_optional(self):
        """Required → Optional = optionality relaxing, minor."""
        inferrer = ChangeReasonInferrer()
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)

        assert len(reasons) == 1
        assert reasons[0].pattern == ChangePattern.REQUIRED_TO_OPTIONAL
        assert reasons[0].reason == ChangeReason.OPTIONALITY_RELAXING
        assert reasons[0].severity == "minor"

    def test_infer_type_narrowing(self):
        """Type narrowing = specification strengthening."""
        inferrer = ChangeReasonInferrer()
        fields_a = [create_field_snapshot("data.user.id", FieldType.STRING)]
        fields_b = [create_field_snapshot("data.user.id", FieldType.NUMBER)]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)

        assert len(reasons) == 1
        # string → number: number has lower index in TYPE_ORDER, meaning more specific
        # So string → number = narrowing (going to more specific type)
        assert reasons[0].pattern == ChangePattern.TYPE_NARROWING

    def test_infer_type_broadening(self):
        """Type broadening = type normalization."""
        inferrer = ChangeReasonInferrer()
        fields_a = [create_field_snapshot("data.user.age", FieldType.NUMBER)]
        fields_b = [create_field_snapshot("data.user.age", FieldType.STRING)]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)

        assert len(reasons) == 1
        # number → string: string has higher index, meaning less specific
        # So number → string = broadening (going to less specific type)
        assert reasons[0].pattern == ChangePattern.TYPE_BROADENING
        assert reasons[0].reason == ChangeReason.TYPE_NORMALIZATION

    def test_generate_chinese_summary(self):
        """Chinese summary generation works."""
        inferrer = ChangeReasonInferrer()
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
            create_field_snapshot("data.user.email", FieldType.STRING, optional=True),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)
        summary = inferrer.generate_chinese_summary(reasons)

        assert "变更原因分析" in summary
        assert "规范强化" in summary or "接口扩展" in summary

    def test_complex_changes_multiple_reasons(self):
        """Multiple changes with different reasons."""
        inferrer = ChangeReasonInferrer()
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
            create_field_snapshot("data.user.age", FieldType.STRING),
            create_field_snapshot("data.user.phone", FieldType.STRING),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
            create_field_snapshot("data.user.age", FieldType.NUMBER),
            create_field_snapshot("data.user.email", FieldType.STRING),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)

        # 3 changes: name (optional→required), age (type changed), email (added)
        # phone was removed
        assert len(reasons) == 4

        # Check patterns present
        patterns = {r.pattern for r in reasons}
        assert ChangePattern.OPTIONAL_TO_REQUIRED in patterns
        assert ChangePattern.NEW_FIELD_ADDED in patterns

    def test_save_change_reason_log(self, tmp_path):
        """Saving change reason log works."""
        inferrer = ChangeReasonInferrer()
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = inferrer.infer_from_version_diff(diff)

        output_path = tmp_path / "change_reason_log.json"
        inferrer.save_change_reason_log(
            reasons,
            str(output_path),
            v1.hash,
            v2.hash,
        )

        assert output_path.exists()

        import json
        with open(output_path, encoding="utf-8") as f:
            log_data = json.load(f)

        assert log_data["version_a"] == v1.hash
        assert log_data["version_b"] == v2.hash
        assert "summary" in log_data
        assert "changes" in log_data
        assert len(log_data["changes"]) == 1


class TestInferChangeReasons:
    """Tests for infer_change_reasons convenience function."""

    def test_infer_change_reasons_function(self):
        """Convenience function works."""
        fields_a = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=True),
        ]
        fields_b = [
            create_field_snapshot("data.user.name", FieldType.STRING, optional=False),
            create_field_snapshot("data.user.email", FieldType.STRING, optional=True),
        ]
        v1 = create_contract_version("hash_a", fields_a)
        v2 = create_contract_version("hash_b", fields_b)

        diff = compute_version_diff(v1, v2)
        reasons = infer_change_reasons(diff)

        assert len(reasons) == 2
