"""Tier 1-4 trigger conditions, encoded verbatim from the Supporting Data
`ZIP_Configuration` sheet.

Tier 1: Critical Process + Single Point of Failure + no manual workaround.
Tier 2: (A) Critical Process WITH redundancy / manual workaround, OR
        (B) Non-Critical Process WITH Integration (User Access / Direct
            Integration) + Sensitive Data + Replacement >6 Months.
Tier 3: Non-Critical Process + No Integration + No Sensitive Data
        + Replacement 1-6 Months.
Tier 4: Non-Critical Process + No Integration + No Sensitive Data
        + Replacement <30 Days.

These are pure functions so they're trivially unit-testable.
"""

from __future__ import annotations

from typing import Optional

from ..types import TieringAnswers, TierVerdict, Tier


_INTEGRATION_PRESENT = {"Direct Integration", "User Access"}
_SENSITIVE = {
    "Customer Financial/Personal Data",
    "Confidential Internal Data",
}


def evaluate_rules(
    answers: TieringAnswers,
    *,
    bulk_tier_fallback: Optional[Tier] = None,
) -> TierVerdict:
    """Apply the trigger conditions; return tier + reason.

    If the questionnaire is not populated enough to make a decision and a
    `bulk_tier_fallback` is provided, fall back to that with a clear reason.
    Otherwise default to Tier 3 (matching the form's existing behavior).
    """

    pc = answers.process_class
    spof = answers.spof_no_workaround
    integ = answers.system_integration
    sens = answers.data_sensitivity
    repl = answers.replacement_timeframe

    # Tier 1
    if pc == "Critical" and spof is True:
        return TierVerdict(
            tier=1,
            confidence=1.0,
            reason="Tier 1: Critical Process + Single Point of Failure + no manual workaround.",
        )

    # Tier 2 (A): Critical Process WITH redundancy/workaround
    if pc == "Critical" and spof is False:
        return TierVerdict(
            tier=2,
            confidence=1.0,
            reason="Tier 2 (A): Critical Process WITH redundancy or manual workaround.",
        )

    # Tier 2 (B): Non-Critical + Integration + Sensitive Data + Replacement >6mo
    if (
        pc == "Non-Critical"
        and integ in _INTEGRATION_PRESENT
        and sens in _SENSITIVE
        and repl == ">6 Months"
    ):
        return TierVerdict(
            tier=2,
            confidence=1.0,
            reason=(
                "Tier 2 (B): Non-Critical Process with Integration + Sensitive Data + "
                "Replacement >6 Months."
            ),
        )

    # Tier 4
    if (
        pc == "Non-Critical"
        and integ == "No Access"
        and sens == "No Sensitive Data"
        and repl == "<30 Days"
    ):
        return TierVerdict(
            tier=4,
            confidence=1.0,
            reason="Tier 4: Non-Critical + No Integration + No Sensitive Data + Replacement <30 Days.",
        )

    # Tier 3
    if (
        pc == "Non-Critical"
        and integ == "No Access"
        and sens == "No Sensitive Data"
        and repl == "1-6 Months"
    ):
        return TierVerdict(
            tier=3,
            confidence=1.0,
            reason="Tier 3: Non-Critical + No Integration + No Sensitive Data + Replacement 1-6 Months.",
        )

    # Insufficient questionnaire data: fall back
    if bulk_tier_fallback is not None:
        return TierVerdict(
            tier=bulk_tier_fallback,
            confidence=0.5,
            reason=f"Bulk-tier fallback (questionnaire incomplete): Tier {bulk_tier_fallback}.",
        )

    return TierVerdict(
        tier=3,
        confidence=0.3,
        reason="Default Tier 3: questionnaire incomplete and no bulk-tier available.",
    )


__all__ = ["evaluate_rules"]
