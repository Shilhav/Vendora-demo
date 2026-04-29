"""Small UI helpers used across the Streamlit pages.

Goals:
- One place for tier color / chip rendering so every page is consistent.
- Cheap formatters for currency / dates / percent.
- Progress strip + keyboard-shortcut JS injection used on multiple pages.
"""

from __future__ import annotations

from typing import Any, Iterable, Optional

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components


# Tier color palette - aligned with the AI Faculty design system score
# coloring (green / yellow / gray + red for highest tier). Format: (text, bg).
_TIER_COLORS: dict[int, tuple[str, str]] = {
    1: ("#991b1b", "#fee2e2"),  # red - highest risk / critical
    2: ("#854d0e", "#fef9c3"),  # yellow - design system "medium score"
    3: ("#6b7280", "#f3f4f8"),  # gray - design system "low score"
    4: ("#16a34a", "#dcfce7"),  # green - design system "high score" / success
}


def tier_chip(tier: Any, *, label: Optional[str] = None) -> str:
    """Return an inline-HTML chip for a tier value. Use with `st.markdown(..., unsafe_allow_html=True)`."""
    if tier is None or pd.isna(tier):
        return (
            '<span style="background:#eee;color:#555;padding:2px 8px;'
            'border-radius:10px;font-size:0.85em;">no tier</span>'
        )
    try:
        t = int(tier)
    except (TypeError, ValueError):
        t = 3
    text, bg = _TIER_COLORS.get(t, ("#444", "#eee"))
    txt = label if label is not None else f"Tier {t}"
    return (
        f'<span style="background:{bg};color:{text};padding:3px 10px;'
        f'border-radius:12px;font-weight:600;font-size:0.9em;">{txt}</span>'
    )


def status_chip(text: str, *, kind: str = "info") -> str:
    palette = {
        "info": ("#5b21b6", "#f5f3ff"),  # accent purple tint
        "warn": ("#854d0e", "#fef9c3"),  # yellow
        "good": ("#16a34a", "#dcfce7"),  # green
        "bad": ("#991b1b", "#fee2e2"),  # red
        "muted": ("#6b7280", "#f3f4f8"),  # gray
    }
    fg, bg = palette.get(kind, palette["muted"])
    return (
        f'<span style="background:{bg};color:{fg};padding:3px 10px;'
        f'border-radius:10px;font-size:0.85em;">{text}</span>'
    )


def fmt_money(v: Any) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "-"
    try:
        return f"${float(v):,.0f}"
    except (TypeError, ValueError):
        return str(v)


def fmt_percent(v: Any, *, digits: int = 0) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "-"
    try:
        return f"{float(v) * 100:.{digits}f}%"
    except (TypeError, ValueError):
        return str(v)


def fmt_str(v: Any, *, blank: str = "-") -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return blank
    s = str(v).strip()
    return s if s and s.lower() != "nan" else blank


def progress_strip(
    *,
    reviewed_count: int,
    total_count: int,
    reviewed_value: float,
    total_value: float,
    label: str = "Review progress",
) -> None:
    """Top-of-dashboard motivator: 'Reviewed X of Y ($A of $B)'."""
    pct = (reviewed_count / total_count) if total_count else 0.0
    spend_pct = (reviewed_value / total_value) if total_value else 0.0
    cols = st.columns([3, 2])
    with cols[0]:
        st.markdown(f"**{label}**")
        st.progress(min(1.0, pct), text=f"{reviewed_count} of {total_count} vendors")
    with cols[1]:
        st.markdown("**Spend covered**")
        st.progress(
            min(1.0, spend_pct),
            text=f"{fmt_money(reviewed_value)} of {fmt_money(total_value)}",
        )


def kpi_tiles(items: Iterable[tuple[str, Any, Optional[str]]]) -> None:
    """Render a row of metric tiles. Each item is `(label, value, help)`."""
    items = list(items)
    if not items:
        return
    cols = st.columns(len(items))
    for col, (label, value, help_text) in zip(cols, items):
        col.metric(label, value, help=help_text)


# --- Column-config helpers used on every dataframe -----------------------

def money_column(label: str = "Spend (USD)") -> "st.column_config.NumberColumn":
    return st.column_config.NumberColumn(label, format="$%,.0f")


def tier_column(label: str = "Tier", *, width: str = "small") -> "st.column_config.Column":
    return st.column_config.NumberColumn(label, format="%d", width=width)


def date_column(label: str) -> "st.column_config.DateColumn":
    return st.column_config.DateColumn(label, format="YYYY-MM-DD")


# --- Keyboard shortcuts injection ----------------------------------------

KEYBOARD_HELP_HTML = """
<div style="font-family:system-ui;font-size:0.9em;line-height:1.6;">
<b>Shortcuts</b><br>
<kbd>a</kbd> Approve as proposed &nbsp; <kbd>d</kbd> Disagree &nbsp;
<kbd>s</kbd> Skip &nbsp; <kbd>j</kbd> Next &nbsp; <kbd>k</kbd> Prev &nbsp;
<kbd>?</kbd> Toggle this help
</div>
"""


def inject_keyboard_shortcuts() -> None:
    """Find buttons by their label substring and click them on key press.

    Uses a dispatcher that walks the parent DOM for the data-testid='stButton'
    Streamlit emits. Keyboard events are captured at window level and the
    dispatch hops up through the iframe parent to reach the buttons rendered
    by Streamlit itself.
    """
    js = """
<script>
(function() {
  if (window.__vc_shortcuts_installed) return;
  window.__vc_shortcuts_installed = true;
  function clickByLabel(prefix) {
    const doc = window.parent.document;
    const btns = doc.querySelectorAll('button');
    for (const b of btns) {
      const t = (b.innerText || '').trim().toLowerCase();
      if (t.startsWith(prefix.toLowerCase())) { b.click(); return true; }
    }
    return false;
  }
  function focused(el) {
    const tag = (el && el.tagName || '').toLowerCase();
    return tag === 'input' || tag === 'textarea' || (el && el.isContentEditable);
  }
  window.parent.document.addEventListener('keydown', function(e) {
    if (focused(window.parent.document.activeElement)) return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === 'a') { e.preventDefault(); clickByLabel('approve'); }
    if (e.key === 'd') { e.preventDefault(); clickByLabel('disagree'); }
    if (e.key === 's') { e.preventDefault(); clickByLabel('skip'); }
    if (e.key === 'j') { e.preventDefault(); clickByLabel('next'); }
    if (e.key === 'k') { e.preventDefault(); clickByLabel('prev'); }
    if (e.key === '?') {
      e.preventDefault();
      const doc = window.parent.document;
      const summaries = doc.querySelectorAll('summary, [data-testid="stExpander"] button');
      for (const s of summaries) {
        if ((s.innerText || '').toLowerCase().includes('keyboard')) { s.click(); return; }
      }
    }
  }, true);
})();
</script>
"""
    components.html(js, height=0)


def show_help_popover() -> None:
    """Render the shortcut help inside a popover-like expander."""
    with st.expander("Keyboard shortcuts"):
        st.markdown(KEYBOARD_HELP_HTML, unsafe_allow_html=True)


# --- Dashboard charts -----------------------------------------------------
#
# All five builders below take the `Vendors` dataframe (as produced by the
# pipeline) and return an Altair chart, or `None` when there's not enough
# data to plot. The page should fall back to a friendly `st.info(...)` when
# `None` is returned.

# Saturated chart-friendly tier colors. The chip bg shades are too pale for
# bar marks; these are the bolder versions of the same semantic palette
# (red / yellow / gray / green) used by `tier_chip` and the design system.
_TIER_CHART_COLORS: dict[int, str] = {
    1: "#dc2626",  # red-600
    2: "#ca8a04",  # yellow-600
    3: "#94a3b8",  # slate-400
    4: "#16a34a",  # green-600
}

# Single-color brand accent for non-tier charts (Pareto, category bars).
_BRAND_ACCENT = "#6c63ff"
_BRAND_ACCENT_DARK = "#5b21b6"


def _ensure_money_col(df: pd.DataFrame, col: str = "Contract_Value_USD") -> pd.DataFrame:
    out = df.copy()
    out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0)
    return out


def chart_spend_by_tier(vendors: pd.DataFrame) -> Optional[alt.Chart]:
    """Horizontal bar: total spend per proposed tier, color-coded T1->T4."""
    if (
        vendors.empty
        or "Final_Proposal" not in vendors.columns
        or "Contract_Value_USD" not in vendors.columns
    ):
        return None
    df = _ensure_money_col(vendors)
    df["Final_Proposal"] = pd.to_numeric(df["Final_Proposal"], errors="coerce")
    df = df.dropna(subset=["Final_Proposal"])
    if df.empty:
        return None
    df["TierNum"] = df["Final_Proposal"].astype(int)
    df["Tier"] = df["TierNum"].map(lambda t: f"Tier {t}")
    grouped = df.groupby(["TierNum", "Tier"], as_index=False).agg(
        spend=("Contract_Value_USD", "sum"),
        count=("Master_ID", "count"),
    ).sort_values("TierNum")
    if grouped["spend"].sum() <= 0:
        return None
    domain = grouped["Tier"].tolist()
    range_ = [_TIER_CHART_COLORS.get(int(t), "#888") for t in grouped["TierNum"].tolist()]
    return (
        alt.Chart(grouped)
        .mark_bar()
        .encode(
            y=alt.Y("Tier:N", sort=domain, title=None),
            x=alt.X("spend:Q", title="Spend (USD)", axis=alt.Axis(format="$,.2s")),
            color=alt.Color(
                "Tier:N",
                scale=alt.Scale(domain=domain, range=range_),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("Tier:N"),
                alt.Tooltip("spend:Q", title="Spend", format="$,.0f"),
                alt.Tooltip("count:Q", title="Vendors"),
            ],
        )
        .properties(height=180)
    )


def chart_spend_by_category(vendors: pd.DataFrame, *, top_n: int = 10) -> Optional[alt.Chart]:
    """Horizontal bar: top-N categories by total spend."""
    if (
        vendors.empty
        or "Category" not in vendors.columns
        or "Contract_Value_USD" not in vendors.columns
    ):
        return None
    df = _ensure_money_col(vendors)
    df["Category"] = (
        df["Category"]
        .astype(str)
        .str.strip()
        .replace({"": "(unmapped)", "nan": "(unmapped)", "None": "(unmapped)"})
    )
    grouped = df.groupby("Category", as_index=False).agg(
        spend=("Contract_Value_USD", "sum"),
        count=("Master_ID", "count"),
    )
    grouped = grouped.sort_values("spend", ascending=False).head(top_n)
    if grouped.empty or grouped["spend"].sum() <= 0:
        return None
    return (
        alt.Chart(grouped)
        .mark_bar(color=_BRAND_ACCENT)
        .encode(
            y=alt.Y("Category:N", sort="-x", title=None),
            x=alt.X("spend:Q", title="Spend (USD)", axis=alt.Axis(format="$,.2s")),
            tooltip=[
                alt.Tooltip("Category:N"),
                alt.Tooltip("spend:Q", title="Spend", format="$,.0f"),
                alt.Tooltip("count:Q", title="Vendors"),
            ],
        )
        .properties(height=240)
    )


def chart_spend_pareto(vendors: pd.DataFrame) -> Optional[alt.Chart]:
    """Cumulative-spend curve with an 80% rule and a 'Top N = 80%' annotation."""
    if vendors.empty or "Contract_Value_USD" not in vendors.columns:
        return None
    df = _ensure_money_col(vendors)
    df = df[df["Contract_Value_USD"] > 0].copy()
    if df.empty:
        return None
    df = df.sort_values("Contract_Value_USD", ascending=False).reset_index(drop=True)
    df["Rank"] = df.index + 1
    total = float(df["Contract_Value_USD"].sum())
    if total <= 0:
        return None
    df["CumPct"] = df["Contract_Value_USD"].cumsum() / total * 100.0

    crossing = df.index[df["CumPct"] >= 80.0]
    n_for_80 = int(crossing[0]) + 1 if len(crossing) else len(df)

    name_col = "Canonical_Name" if "Canonical_Name" in df.columns else "Master_ID"
    line = (
        alt.Chart(df[["Rank", "CumPct", name_col]])
        .mark_line(strokeWidth=2, color=_BRAND_ACCENT_DARK)
        .encode(
            x=alt.X("Rank:Q", title="Vendor rank (by spend)"),
            y=alt.Y(
                "CumPct:Q",
                title="Cumulative spend (%)",
                scale=alt.Scale(domain=[0, 100]),
            ),
            tooltip=[
                alt.Tooltip("Rank:Q"),
                alt.Tooltip(f"{name_col}:N", title="Vendor"),
                alt.Tooltip("CumPct:Q", title="Cumulative %", format=".1f"),
            ],
        )
    )
    rule80 = (
        alt.Chart(pd.DataFrame({"y": [80.0]}))
        .mark_rule(strokeDash=[4, 4], color="#888")
        .encode(y="y:Q")
    )
    label_df = pd.DataFrame(
        {
            "x": [n_for_80],
            "y": [80.0],
            "label": [f"Top {n_for_80} vendors = 80% of spend"],
        }
    )
    label = (
        alt.Chart(label_df)
        .mark_text(align="left", dx=6, dy=-6, fontSize=11, color="#555")
        .encode(x="x:Q", y="y:Q", text="label:N")
    )
    marker = (
        alt.Chart(label_df)
        .mark_point(filled=True, size=70, color=_BRAND_ACCENT)
        .encode(x="x:Q", y="y:Q")
    )
    return (line + rule80 + marker + label).properties(height=240)


def chart_dora_share(vendors: pd.DataFrame) -> Optional[alt.Chart]:
    """Donut: DORA ICT spend vs the rest."""
    if (
        vendors.empty
        or "DORA_ICT" not in vendors.columns
        or "Contract_Value_USD" not in vendors.columns
    ):
        return None
    df = _ensure_money_col(vendors)
    is_dora = (
        df["DORA_ICT"].astype(str).str.strip().str.upper().isin({"Y", "YES", "TRUE", "1"})
    )
    spend_dora = float(df.loc[is_dora, "Contract_Value_USD"].sum())
    spend_other = float(df.loc[~is_dora, "Contract_Value_USD"].sum())
    if spend_dora + spend_other <= 0:
        return None
    grouped = pd.DataFrame(
        {
            "Segment": ["DORA ICT", "Other"],
            "spend": [spend_dora, spend_other],
            "count": [int(is_dora.sum()), int((~is_dora).sum())],
        }
    )
    grouped["pct"] = grouped["spend"] / grouped["spend"].sum() * 100.0
    return (
        alt.Chart(grouped)
        .mark_arc(innerRadius=60)
        .encode(
            theta=alt.Theta("spend:Q", stack=True),
            color=alt.Color(
                "Segment:N",
                scale=alt.Scale(
                    domain=["DORA ICT", "Other"],
                    range=[_BRAND_ACCENT_DARK, "#94a3b8"],
                ),
                legend=alt.Legend(title=None, orient="bottom"),
            ),
            tooltip=[
                alt.Tooltip("Segment:N"),
                alt.Tooltip("spend:Q", title="Spend", format="$,.0f"),
                alt.Tooltip("pct:Q", title="Share", format=".1f"),
                alt.Tooltip("count:Q", title="Vendors"),
            ],
        )
        .properties(height=240)
    )


def chart_renewal_calendar(vendors: pd.DataFrame) -> Optional[alt.Chart]:
    """Bar per month: total renewal exposure in the next 12 months."""
    if (
        vendors.empty
        or "Renewal_Date" not in vendors.columns
        or "Contract_Value_USD" not in vendors.columns
    ):
        return None
    df = _ensure_money_col(vendors)
    df["Renewal_Date"] = pd.to_datetime(df["Renewal_Date"], errors="coerce")
    df = df.dropna(subset=["Renewal_Date"])
    if df.empty:
        return None
    today = pd.Timestamp.now().normalize()
    horizon = today + pd.Timedelta(days=365)
    df = df[(df["Renewal_Date"] >= today) & (df["Renewal_Date"] <= horizon)]
    if df.empty:
        return None
    df["Month"] = df["Renewal_Date"].dt.to_period("M").dt.to_timestamp()
    grouped = df.groupby("Month", as_index=False).agg(
        spend=("Contract_Value_USD", "sum"),
        count=("Master_ID", "count"),
    )
    return (
        alt.Chart(grouped)
        .mark_bar(color=_BRAND_ACCENT)
        .encode(
            x=alt.X(
                "Month:T",
                title="Renewal month",
                axis=alt.Axis(format="%b %Y", labelAngle=-30),
            ),
            y=alt.Y(
                "spend:Q",
                title="Spend up for renewal (USD)",
                axis=alt.Axis(format="$,.2s"),
            ),
            tooltip=[
                alt.Tooltip("Month:T", title="Month", format="%b %Y"),
                alt.Tooltip("spend:Q", title="Spend", format="$,.0f"),
                alt.Tooltip("count:Q", title="Vendors"),
            ],
        )
        .properties(height=220)
    )


__all__ = [
    "tier_chip",
    "status_chip",
    "fmt_money",
    "fmt_percent",
    "fmt_str",
    "progress_strip",
    "kpi_tiles",
    "money_column",
    "tier_column",
    "date_column",
    "inject_keyboard_shortcuts",
    "show_help_popover",
    "KEYBOARD_HELP_HTML",
    "chart_spend_by_tier",
    "chart_spend_by_category",
    "chart_spend_pareto",
    "chart_dora_share",
    "chart_renewal_calendar",
]
