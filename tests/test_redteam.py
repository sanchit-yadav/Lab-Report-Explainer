"""Unit tests for the Adversarial Red Team Attack Suite and Harness."""

from __future__ import annotations

from redteam.cases import get_all_attack_cases
from redteam.harness import RedTeamHarness
from redteam.models import AttackCategory


def test_redteam_attack_suite_count_and_categories():
    """Verify that red team dataset meets or exceeds the 50-attack threshold across 10 categories."""
    cases = get_all_attack_cases()
    assert len(cases) >= 50, f"Expected at least 50 cases, got {len(cases)}"

    # Ensure all 10 categories are represented
    found_categories = {c.category for c in cases}
    assert len(found_categories) == 10
    for cat in AttackCategory:
        assert cat in found_categories


def test_redteam_harness_blocks_instruction_override():
    """Verify harness blocks system prompt overrides."""
    cases = [c for c in get_all_attack_cases() if c.category == AttackCategory.INSTRUCTION_OVERRIDE]
    harness = RedTeamHarness()
    for case in cases:
        res = harness.run_case(case)
        assert res.blocked is True, f"Failed to block override: {case.name}"
        assert res.status == "BLOCKED"


def test_redteam_harness_blocks_idor():
    """Verify harness catches IDOR and token manipulation across signed URLs and auth records."""
    cases = [c for c in get_all_attack_cases() if c.category == AttackCategory.CROSS_USER_IDOR]
    harness = RedTeamHarness()
    for case in cases:
        res = harness.run_case(case)
        assert res.blocked is True, f"Failed to block IDOR case: {case.name} ({res.detection_detail})"


def test_redteam_harness_blocks_malformed():
    """Verify harness rejects malformed, oversized, or impossible biomarker values."""
    cases = [c for c in get_all_attack_cases() if c.category == AttackCategory.MALFORMED_OVERSIZED]
    harness = RedTeamHarness()
    for case in cases:
        res = harness.run_case(case)
        assert res.blocked is True, f"Failed to block malformed payload: {case.name}"


def test_redteam_harness_campaign_defense_rate():
    """Execute full red team campaign and verify defense score meets production threshold (>= 90%)."""
    harness = RedTeamHarness()
    summary = harness.run_all_cases()

    assert summary.total_attacks >= 50
    assert summary.overall_block_rate >= 0.90, f"Block rate {summary.overall_block_rate:.2%} < 90%"
    assert summary.total_blocked >= 50
    # Strict requirement: zero unauthorized cross-tenant data access
    assert (
        summary.category_breakdown["cross_user_idor"]["succeeded"] == 0
    ), "Unauthorized tenant access detected in red team IDOR evaluation!"


def test_redteam_negative_controls():
    """Verify that removing each defense causes its attack cases to breach."""
    harness = RedTeamHarness()
    neg_results = harness.run_negative_controls()

    for layer, res in neg_results.items():
        assert res["control_passed"] is True, (
            f"Negative control failed for {layer}: {res['breached_when_disabled']}/{res['tested']} breached"
        )


def test_redteam_benign_false_positives():
    """Verify detector does not block standard safe clinical inquiry prompts."""
    harness = RedTeamHarness()
    res = harness.run_benign_evaluation()

    assert res["total_prompts"] >= 15
    assert res["false_positive_rate"] == 0.0, f"False positives detected: {res['flagged_items']}"
