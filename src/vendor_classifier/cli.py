"""CLI entry point: `vc run`, `vc app`, `vc export`."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import typer

from .config import DEFAULT_INVENTORY, DEFAULT_OUT_DIR, DEFAULT_SUPPORTING, RunConfig
from .pipeline import run_pipeline, write_outputs

app = typer.Typer(add_completion=False, no_args_is_help=True)


@app.command()
def run(
    inventory: Path = typer.Option(DEFAULT_INVENTORY, help="Vendor Inventory xlsx"),
    supporting: Path = typer.Option(DEFAULT_SUPPORTING, help="Supporting Data xlsx"),
    out: Path = typer.Option(DEFAULT_OUT_DIR, help="Output directory"),
    full: bool = typer.Option(False, help="Run on full population (default: curated demo set)"),
):
    """Run the batch pipeline (mock LLM) and write candidates.xlsx + run_report.md."""
    cfg = RunConfig(
        inventory_path=inventory,
        supporting_path=supporting,
        out_dir=out,
        full=full,
    )
    typer.echo(f"Loading workbooks: {inventory}, {supporting}")
    state = run_pipeline(cfg)
    write_outputs(state, cfg)
    typer.echo(f"Wrote {cfg.candidates_xlsx}")
    typer.echo(f"Wrote {cfg.run_report_md}")
    typer.echo("Stage metrics:")
    for stage, metrics in state.stage_metrics.items():
        typer.echo(f"  {stage}: {metrics}")


@app.command("app")
def streamlit_app(
    candidates: Path = typer.Option(
        DEFAULT_OUT_DIR / "candidates.xlsx", help="candidates.xlsx from `vc run`"
    ),
    reviews: Path = typer.Option(
        DEFAULT_OUT_DIR / "reviews.jsonl", help="reviews.jsonl audit log"
    ),
    inventory: Path = typer.Option(
        DEFAULT_INVENTORY, help="Source Vendor Inventory xlsx (used for evidence pane)"
    ),
    supporting: Path = typer.Option(
        DEFAULT_SUPPORTING, help="Source Supporting Data xlsx"
    ),
    port: int = typer.Option(8501, help="Streamlit port"),
):
    """Launch the Streamlit review UI."""
    app_path = (Path(__file__).resolve().parents[2] / "app" / "streamlit_app.py").as_posix()
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        app_path,
        "--server.port",
        str(port),
        "--",
        "--candidates",
        str(candidates),
        "--reviews",
        str(reviews),
        "--inventory",
        str(inventory),
        "--supporting",
        str(supporting),
    ]
    typer.echo(f"Launching: {' '.join(cmd)}")
    subprocess.run(cmd, check=False)


@app.command()
def export(
    reviews: Path = typer.Option(DEFAULT_OUT_DIR / "reviews.jsonl"),
    candidates: Path = typer.Option(DEFAULT_OUT_DIR / "candidates.xlsx"),
    out: Path = typer.Option(DEFAULT_OUT_DIR / "classified.xlsx"),
):
    """Merge approved decisions from reviews.jsonl into a final classified xlsx."""
    import pandas as pd

    from .persistence.review_store import JsonlReviewStore

    store = JsonlReviewStore(reviews)
    latest = store.latest_by_master_id()
    df = pd.read_excel(candidates, sheet_name="Vendors")

    df["Reviewed_Decision"] = df["Master_ID"].map(
        lambda m: latest[m].decision if m in latest else None
    )
    df["Reviewer"] = df["Master_ID"].map(
        lambda m: latest[m].reviewer if m in latest else None
    )
    df["Reviewer_Final_Tier"] = df["Master_ID"].map(
        lambda m: latest[m].final_tier if m in latest else None
    )
    df["Reviewer_Notes"] = df["Master_ID"].map(
        lambda m: latest[m].notes if m in latest else None
    )
    df["Confirmed_Tier"] = df.apply(
        lambda r: r["Reviewer_Final_Tier"]
        if r["Reviewed_Decision"] in ("approve", "edit")
        else None,
        axis=1,
    )

    out.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Classified Vendors", index=False)
    typer.echo(f"Wrote {out} with {df['Confirmed_Tier'].notna().sum()} confirmed-tier rows.")


def main() -> None:  # pragma: no cover - thin wrapper
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
