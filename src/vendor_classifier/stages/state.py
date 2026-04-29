"""In-memory state object passed between pipeline stages.

Every stage reads from `state` and writes back to it (mutating where
practical). This keeps the CLI / Streamlit orchestration simple and lets
us export every intermediate artifact to xlsx at the end.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

from ..io_xlsx import WorkbookBundle
from ..rules.category_lookup import CategoryLookup
from ..types import VendorCandidate


@dataclass
class PipelineState:
    bundle: WorkbookBundle

    # populated by S1
    candidates: dict[str, VendorCandidate] = field(default_factory=dict)
    category_lookup: Optional[CategoryLookup] = None

    # populated as stages run
    identity_clusters_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    hierarchy_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    completeness_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    unmapped_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    duplicate_tools_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    benchmark_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    scope_conflicts_df: pd.DataFrame = field(default_factory=pd.DataFrame)

    stage_metrics: dict[str, dict] = field(default_factory=dict)


__all__ = ["PipelineState"]
