"""End-to-end smoke test on the real workbooks."""

from __future__ import annotations

from pathlib import Path

import pytest

from vendor_classifier.config import RunConfig
from vendor_classifier.pipeline import run_pipeline, write_outputs

_INV = Path("Source Materials/Vendor Inventory_March 2026.xlsx")
_SUP = Path("Source Materials/Supporting Data for AI Initiative.xlsx")


@pytest.mark.skipif(
    not (_INV.exists() and _SUP.exists()),
    reason="Source xlsx workbooks not available in this environment.",
)
def test_curated_pipeline_smoke(tmp_path):
    cfg = RunConfig(
        inventory_path=_INV,
        supporting_path=_SUP,
        out_dir=tmp_path,
        full=False,
    )
    state = run_pipeline(cfg)

    assert state.candidates, "expected at least one vendor in the curated set"
    assert "s1_load" in state.stage_metrics
    assert "s7_tier" in state.stage_metrics

    write_outputs(state, cfg)
    assert cfg.candidates_xlsx.exists()
    assert cfg.run_report_md.exists()

    # Benchmark should match the targets the plan committed to.
    bm = state.stage_metrics.get("benchmark", {})
    if bm.get("ground_truth_rows", 0) > 0:
        assert bm["accuracy"] >= 0.85, bm
        assert bm["tier1_accuracy"] >= 0.95, bm
