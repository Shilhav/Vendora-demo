"""Shared dataclasses used across stages, the LLM client, and the Streamlit UI.

Pydantic is used so the same types serialize cleanly to JSON for the audit log
and the Streamlit session state.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Tier = Literal[1, 2, 3, 4]


# --- Identity / hierarchy / category ---------------------------------------

class IdentityClusterRow(BaseModel):
    source: str  # "ZIP" / "BC" / "COUPA"
    system_id: Optional[str] = None
    raw_name: str
    extra: dict = Field(default_factory=dict)


class IdentityCluster(BaseModel):
    master_id: str
    canonical_name: str
    rows: list[IdentityClusterRow] = Field(default_factory=list)
    fuzzy_score: Optional[float] = None  # 0..100; None if exact match


class IdentityVerdict(BaseModel):
    same_vendor: bool
    confidence: float  # 0..1
    rationale: str


class HierarchyContext(BaseModel):
    master_id: str
    canonical_name: str
    notes_flags: Optional[str] = None
    reseller_flag: Optional[str] = None
    resell_for: Optional[str] = None
    coupa_item_desc_samples: list[str] = Field(default_factory=list)
    tier1_notes: Optional[str] = None


class HierarchyVerdict(BaseModel):
    is_reseller: bool
    parent: Optional[str] = None  # canonical name of upstream vendor
    confidence: float
    rationale: str


class CategoryContext(BaseModel):
    free_text: str
    candidates: list[str] = Field(default_factory=list)


class CategoryVerdict(BaseModel):
    category: str
    confidence: float
    rationale: str


# --- Tier engine ----------------------------------------------------------

class TieringAnswers(BaseModel):
    """Maps to the `Tiering_Form` columns / the ZIP_Configuration questions."""

    process_class: Optional[Literal["Critical", "Non-Critical"]] = None
    spof_no_workaround: Optional[bool] = None
    system_integration: Optional[Literal["Direct Integration", "User Access", "No Access"]] = None
    data_sensitivity: Optional[
        Literal["Customer Financial/Personal Data", "Confidential Internal Data", "No Sensitive Data"]
    ] = None
    replacement_timeframe: Optional[Literal[">6 Months", "1-6 Months", "<30 Days"]] = None


class VendorContext(BaseModel):
    """Payload handed to LLMClient.classify_tier. PII has been stripped."""

    master_id: str
    canonical_name: str
    category: Optional[str] = None
    bulk_tier: Optional[Tier] = None
    answers: TieringAnswers = Field(default_factory=TieringAnswers)
    coupa_2025_spend_usd: Optional[float] = None
    bc_postings_last_12mo: Optional[int] = None
    dora_ict_flag: Optional[str] = None  # "Y" / "N" / None
    is_tier1_gold_example: bool = False
    extra_signals: dict = Field(default_factory=dict)


class TierVerdict(BaseModel):
    tier: Tier
    confidence: float
    reason: str
    evidence_ids: list[str] = Field(default_factory=list)


# --- Aggregated per-vendor record (what the pipeline emits) ---------------

class VendorCandidate(BaseModel):
    """One row of `candidates.xlsx` / one entry in the Streamlit review queue."""

    master_id: str
    canonical_name: str

    # identity
    identity_cluster: IdentityCluster
    identity_verdict: Optional[IdentityVerdict] = None

    # hierarchy
    hierarchy_verdict: Optional[HierarchyVerdict] = None

    # completeness
    presence_zip: bool = False
    presence_bc: bool = False
    presence_coupa: bool = False
    completeness_flag: Optional[str] = None  # "intake_gap" / "stale_intake" / "mapping_debt" / None

    # normalize
    category: Optional[str] = None
    category_source: Optional[str] = None  # "master_sheet" / "zip" / "llm" / "unknown"
    category_confidence: Optional[float] = None

    # enrich (the 7 diagram columns + Master Sheet flags)
    location: Optional[str] = None
    contract_date: Optional[str] = None
    renewal_date: Optional[str] = None
    termination_date: Optional[str] = None
    contract_value_usd: Optional[float] = None
    regulatory_exposure: Optional[str] = None
    criticality: Optional[str] = None
    dora_ict_flag: Optional[str] = None
    reseller_flag: Optional[str] = None
    osp_flag: Optional[str] = None
    risk_score: Optional[str] = None
    in_panorays_dd: Optional[str] = None
    in_panorays_cyber: Optional[str] = None
    last_cyber_review_date: Optional[str] = None
    in_scope: Optional[str] = None

    # tier engine
    bulk_tier: Optional[Tier] = None
    rules_tier: Optional[Tier] = None
    rules_reason: Optional[str] = None
    llm_tier: Optional[Tier] = None
    llm_confidence: Optional[float] = None
    llm_rationale: Optional[str] = None
    final_proposal: Optional[Tier] = None
    low_confidence: bool = False
    evidence_ids: list[str] = Field(default_factory=list)
