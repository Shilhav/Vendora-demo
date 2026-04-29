"""Static configuration: paths, sheet names, thresholds, rule constants.

All knobs that the pipeline reads live here so they are easy to audit and
change without hunting through stage code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_INVENTORY = Path("Source Materials/Vendor Inventory_March 2026.xlsx")
DEFAULT_SUPPORTING = Path("Source Materials/Supporting Data for AI Initiative.xlsx")
DEFAULT_OUT_DIR = Path("out")


@dataclass(frozen=True)
class SheetNames:
    inv_master: str = "Master Sheet"
    inv_mapping: str = "Mapping"
    inv_categories: str = "Unique Categories Tiering"
    inv_aux: str = "Updated_Aux_Lists"
    inv_tiering_form: str = "Tiering_Form"
    inv_changes: str = "Changes"
    inv_coupa_latest: str = "Coupa Latest Extraction"
    inv_bc_latest: str = "BC Latest Extraction"
    inv_zip_latest: str = "ZIP Latest Extraction"

    sup_tier1: str = "Tier 1 Vendors"
    sup_tiering_form: str = "Tiering_Form"
    sup_zip_config: str = "ZIP_Configuration"
    sup_coupa: str = "Coupa Latest Extraction"
    sup_bc: str = "BC Latest Extraction"
    sup_zip: str = "ZIP Latest Extraction"


SHEETS = SheetNames()


# Rapidfuzz token-set ratio bands for identity resolution.
# Anything in [LO, HI) is "ambiguous" and gets escalated to the LLM.
IDENTITY_AMBIGUOUS_LO: int = 60
IDENTITY_AMBIGUOUS_HI: int = 92

# Tier-engine confidence threshold; below this we flag low_confidence=True.
LLM_CONFIDENCE_THRESHOLD: float = 0.7

# Curated demo set: top-N vendors by 2025 spend + Tier 1 ICT + edge cases.
CURATED_TOP_N_BY_SPEND: int = 100
CURATED_EDGE_CASES: tuple[str, ...] = (
    "Aryaka",
    "Reblaze",
    "NS1 / IBM Israel",
    "Google Cloud",
)

# Activity windows for completeness checks.
RECENT_ACTIVITY_MONTHS: int = 12
STALE_ACTIVITY_YEARS: int = 3

# DORA heuristic: ICT-ish categories that suggest "in scope" when DORA flag
# is blank. Used only as a fallback in S6 enrichment; never overrides a
# Master Sheet `DORA ICT (Y/N) = Y`.
DORA_ICT_HINT_CATEGORIES: tuple[str, ...] = (
    "Software",
    "IT Security",
    "Outsourcing",
    "Finance Services",
)

PAYONEER_EU_ENTITY_HINTS: tuple[str, ...] = (
    "Europe",
    "Ireland",
    "Germany",
    "Netherlands",
    "France",
    "Italy",
    "Spain",
    "Poland",
)


@dataclass
class RunConfig:
    """Runtime config assembled from CLI flags."""

    inventory_path: Path = DEFAULT_INVENTORY
    supporting_path: Path = DEFAULT_SUPPORTING
    out_dir: Path = DEFAULT_OUT_DIR
    full: bool = False  # if False, restrict to curated demo set
    edge_cases: tuple[str, ...] = field(default_factory=lambda: CURATED_EDGE_CASES)

    @property
    def candidates_xlsx(self) -> Path:
        return self.out_dir / "candidates.xlsx"

    @property
    def reviews_jsonl(self) -> Path:
        return self.out_dir / "reviews.jsonl"

    @property
    def classified_xlsx(self) -> Path:
        return self.out_dir / "classified.xlsx"

    @property
    def run_report_md(self) -> Path:
        return self.out_dir / "run_report.md"
