"""Unit tests for the four ZIP_Configuration trigger conditions."""

from __future__ import annotations

import pytest

from vendor_classifier.rules.tiering_rules import evaluate_rules
from vendor_classifier.types import TieringAnswers


def _ans(**overrides) -> TieringAnswers:
    base = dict(
        process_class=None,
        spof_no_workaround=None,
        system_integration=None,
        data_sensitivity=None,
        replacement_timeframe=None,
    )
    base.update(overrides)
    return TieringAnswers(**base)


def test_tier1_critical_with_spof_no_workaround():
    a = _ans(process_class="Critical", spof_no_workaround=True)
    v = evaluate_rules(a)
    assert v.tier == 1
    assert "Tier 1" in v.reason


def test_tier2_critical_with_redundancy():
    a = _ans(process_class="Critical", spof_no_workaround=False)
    v = evaluate_rules(a)
    assert v.tier == 2
    assert "Tier 2" in v.reason


def test_tier2_noncritical_integration_sensitive_long_replace():
    a = _ans(
        process_class="Non-Critical",
        system_integration="Direct Integration",
        data_sensitivity="Customer Financial/Personal Data",
        replacement_timeframe=">6 Months",
    )
    v = evaluate_rules(a)
    assert v.tier == 2


def test_tier3_noncritical_no_integration_no_sensitive_medium_replace():
    a = _ans(
        process_class="Non-Critical",
        system_integration="No Access",
        data_sensitivity="No Sensitive Data",
        replacement_timeframe="1-6 Months",
    )
    v = evaluate_rules(a)
    assert v.tier == 3


def test_tier4_noncritical_no_integration_no_sensitive_short_replace():
    a = _ans(
        process_class="Non-Critical",
        system_integration="No Access",
        data_sensitivity="No Sensitive Data",
        replacement_timeframe="<30 Days",
    )
    v = evaluate_rules(a)
    assert v.tier == 4


def test_fallback_to_bulk_tier_when_questionnaire_blank():
    v = evaluate_rules(_ans(), bulk_tier_fallback=2)
    assert v.tier == 2
    assert "Bulk-tier fallback" in v.reason


def test_default_to_tier3_when_no_signal():
    v = evaluate_rules(_ans())
    assert v.tier == 3


@pytest.mark.parametrize(
    "integ",
    ["User Access", "Direct Integration"],
)
def test_tier2b_integration_variants(integ):
    a = _ans(
        process_class="Non-Critical",
        system_integration=integ,
        data_sensitivity="Confidential Internal Data",
        replacement_timeframe=">6 Months",
    )
    assert evaluate_rules(a).tier == 2
