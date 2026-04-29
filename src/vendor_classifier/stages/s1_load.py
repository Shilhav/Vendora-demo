"""Stage 1 - Load.

Build a per-vendor base record (`VendorCandidate`) keyed on Master_ID. The
canonical row comes from `Master Sheet`; we attach pointers to the matching
rows in the source-system extracts so later stages don't have to re-join.
"""

from __future__ import annotations

import pandas as pd

from ..io_xlsx import WorkbookBundle
from ..rules.category_lookup import build_lookup
from ..types import IdentityCluster, IdentityClusterRow, VendorCandidate
from .state import PipelineState


def _build_identity_cluster(
    master_id: str,
    master_name: str,
    mapping_for_id: pd.DataFrame,
) -> IdentityCluster:
    rows: list[IdentityClusterRow] = []
    for _, m in mapping_for_id.iterrows():
        rows.append(
            IdentityClusterRow(
                source=str(m.get("Source_System", "")).strip(),
                system_id=(None if pd.isna(m.get("System_ID")) else str(m.get("System_ID"))),
                raw_name=str(m.get("Vendor_Name_Raw", "")).strip(),
            )
        )
    return IdentityCluster(
        master_id=master_id,
        canonical_name=str(master_name or "").strip(),
        rows=rows,
    )


def run(bundle: WorkbookBundle) -> PipelineState:
    state = PipelineState(bundle=bundle)
    state.category_lookup = build_lookup(bundle.categories)

    mapping = bundle.mapping
    if "Master_ID" in mapping.columns:
        mapping_by_master = {
            mid: grp for mid, grp in mapping.groupby(mapping["Master_ID"].astype(str))
        }
    else:
        mapping_by_master = {}

    candidates: dict[str, VendorCandidate] = {}
    for _, row in bundle.master_sheet.iterrows():
        mid = str(row["Master_ID"]).strip()
        if not mid or mid.lower() == "nan":
            continue
        name = str(row.get("Master_Vendor_Name", "")).strip()
        cluster = _build_identity_cluster(
            mid,
            name,
            mapping_by_master.get(mid, pd.DataFrame()),
        )
        cand = VendorCandidate(
            master_id=mid,
            canonical_name=name or mid,
            identity_cluster=cluster,
        )
        candidates[mid] = cand

    state.candidates = candidates
    state.stage_metrics["s1_load"] = {
        "master_vendors": len(candidates),
        "mapping_rows": len(mapping),
        "categories": len(bundle.categories),
        "tier1_gold": len(bundle.tier1_gold),
        "tiering_form_inv": len(bundle.tiering_form),
        "coupa_rows": len(bundle.coupa),
        "bc_rows": len(bundle.bc),
        "zip_rows": len(bundle.zip_intake),
    }
    return state


__all__ = ["run"]
