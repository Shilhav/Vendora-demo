"""Unit tests for the identity resolution rules and the Mock LLM."""

from __future__ import annotations

from vendor_classifier.llm.mock import MockLLMClient
from vendor_classifier.types import (
    CategoryContext,
    HierarchyContext,
    IdentityCluster,
    IdentityClusterRow,
)


def _cluster(*names: str) -> IdentityCluster:
    return IdentityCluster(
        master_id="V-test",
        canonical_name=names[0] if names else "V-test",
        rows=[
            IdentityClusterRow(source="ZIP", system_id=str(i), raw_name=n)
            for i, n in enumerate(names)
        ],
    )


def test_identity_high_confidence_when_names_match():
    llm = MockLLMClient()
    c = _cluster(
        "Amazon Web Services",
        "Amazon Web Services Inc.",
        "AMAZON WEB SERVICES, INC.",
    )
    v = llm.classify_identity(c)
    assert v.same_vendor is True
    assert v.confidence >= 0.7


def test_identity_low_confidence_when_names_diverge():
    llm = MockLLMClient()
    c = _cluster("Acme Lighting", "Beta Hosting Services")
    v = llm.classify_identity(c)
    assert v.same_vendor is False


def test_hierarchy_detects_master_sheet_reseller_flag():
    llm = MockLLMClient()
    v = llm.detect_hierarchy(
        HierarchyContext(
            master_id="V-test",
            canonical_name="TeraSky",
            reseller_flag="Y",
            resell_for="Google Cloud",
        )
    )
    assert v.is_reseller is True
    assert v.parent == "Google Cloud"


def test_hierarchy_detects_free_text_reseller_marker():
    llm = MockLLMClient()
    v = llm.detect_hierarchy(
        HierarchyContext(
            master_id="V-test",
            canonical_name="Some Vendor",
            tier1_notes="Resold via TeraSky",
        )
    )
    assert v.is_reseller is True


def test_normalize_category_returns_best_fuzzy_match():
    llm = MockLLMClient()
    v = llm.normalize_category(
        CategoryContext(
            free_text="Cloud hosting and infrastructure subscription",
            candidates=["Software", "Training", "IT Security"],
        )
    )
    assert v.category in {"Software", "IT Security"}
    assert 0 <= v.confidence <= 1
