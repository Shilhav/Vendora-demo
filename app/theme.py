"""AI Faculty design-system theme for the Streamlit UI.

White + purple, no gradients, no dark backgrounds. Cards use the #eef0f7
surface tone, primary actions are accent purple (#6c63ff), and headings
use accent dark (#5b21b6) for h3-style labels. Lists render with arrow
bullets in accent purple.

Usage in main():
    st.set_page_config(...)
    apply_theme()
    ...
    render_footer()
"""

from __future__ import annotations

import streamlit as st


PALETTE: dict[str, str] = {
    "bg": "#ffffff",
    "surface": "#f5f6fa",
    "surface2": "#eef0f7",
    "accent": "#6c63ff",
    "accent2": "#5b21b6",
    "text": "#1a1d27",
    "muted": "#6b7280",
    "code_bg": "#f3f4f8",
    "border": "#dde1ef",
    "green": "#16a34a",
    "yellow_bg": "#fef9c3",
    "yellow_fg": "#854d0e",
    "red_bg": "#fee2e2",
    "red_fg": "#991b1b",
    "purple_tint": "#f5f3ff",
}


_CSS = """
<style>
:root {
  --vc-bg: #ffffff;
  --vc-surface: #f5f6fa;
  --vc-surface2: #eef0f7;
  --vc-accent: #6c63ff;
  --vc-accent2: #5b21b6;
  --vc-text: #1a1d27;
  --vc-muted: #6b7280;
  --vc-border: #dde1ef;
  --vc-green: #16a34a;
}

/* Global font + body */
html, body, [class*="css"], .stApp {
  font-family: 'Segoe UI', system-ui, -apple-system, sans-serif !important;
  color: var(--vc-text);
}
.stApp { background: var(--vc-bg); }

/* Sidebar */
section[data-testid="stSidebar"] {
  background: var(--vc-surface) !important;
  border-right: 1px solid var(--vc-border);
}
section[data-testid="stSidebar"] .stMarkdown p,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] .stCaption {
  color: var(--vc-text);
}

/* Top header strip */
[data-testid="stHeader"] {
  background: var(--vc-bg);
  border-bottom: 1px solid var(--vc-border);
}

/* Headings */
h1 { color: var(--vc-text); font-weight: 700; letter-spacing: -0.01em; }
h2 { color: var(--vc-text); font-weight: 700; }
h3 { color: var(--vc-accent2); font-weight: 600; }
h4 { color: var(--vc-accent2); font-weight: 600; }

/* Captions */
[data-testid="stCaptionContainer"],
.stApp small {
  color: var(--vc-muted) !important;
}

/* Bordered containers (st.container(border=True)) - cards */
[data-testid="stVerticalBlockBorderWrapper"] {
  background: var(--vc-surface2);
  border: 1px solid var(--vc-border) !important;
  border-radius: 12px !important;
  padding: 16px 18px !important;
}

/* Primary buttons - filled accent purple */
.stButton > button[kind="primary"],
[data-testid="baseButton-primary"] {
  background: var(--vc-accent) !important;
  color: #ffffff !important;
  border: 1px solid var(--vc-accent) !important;
  border-radius: 8px !important;
  font-weight: 600 !important;
}
.stButton > button[kind="primary"]:hover,
[data-testid="baseButton-primary"]:hover {
  background: var(--vc-accent2) !important;
  border-color: var(--vc-accent2) !important;
}

/* Secondary buttons - tinted with purple text */
.stButton > button[kind="secondary"],
[data-testid="baseButton-secondary"] {
  background: var(--vc-surface2) !important;
  color: var(--vc-accent2) !important;
  border: 1px solid var(--vc-border) !important;
  border-radius: 8px !important;
  font-weight: 600 !important;
}
.stButton > button[kind="secondary"]:hover,
[data-testid="baseButton-secondary"]:hover {
  background: var(--vc-accent) !important;
  color: #ffffff !important;
  border-color: var(--vc-accent) !important;
}

/* Download button + form-submit + generic buttons */
.stDownloadButton > button,
[data-testid="stFormSubmitButton"] > button {
  background: var(--vc-surface2) !important;
  color: var(--vc-accent2) !important;
  border: 1px solid var(--vc-border) !important;
  border-radius: 8px !important;
  font-weight: 600 !important;
}
.stDownloadButton > button:hover,
[data-testid="stFormSubmitButton"] > button:hover {
  background: var(--vc-accent) !important;
  color: #ffffff !important;
  border-color: var(--vc-accent) !important;
}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {
  gap: 6px;
  border-bottom: 1px solid var(--vc-border);
}
.stTabs [data-baseweb="tab"] {
  background: var(--vc-surface2);
  border: 1px solid var(--vc-border);
  border-radius: 8px 8px 0 0;
  color: var(--vc-muted);
  font-weight: 600;
  padding: 6px 14px;
}
.stTabs [data-baseweb="tab"][aria-selected="true"] {
  background: var(--vc-accent) !important;
  color: #ffffff !important;
  border-color: var(--vc-accent) !important;
}

/* Progress bars */
.stProgress > div > div > div > div {
  background-color: var(--vc-accent) !important;
}

/* Metrics */
[data-testid="stMetricLabel"] {
  color: var(--vc-muted) !important;
  font-weight: 500 !important;
}
[data-testid="stMetricValue"] {
  color: var(--vc-text) !important;
  font-weight: 700 !important;
}

/* Dataframe headers - accent purple */
[data-testid="stDataFrame"] thead th,
[data-testid="stDataFrameResizable"] thead th {
  background: var(--vc-accent) !important;
  color: #ffffff !important;
  font-weight: 600 !important;
}

/* Inputs */
.stTextInput input,
.stTextArea textarea {
  border-radius: 8px !important;
}

/* Code blocks */
.stCodeBlock pre, .stMarkdown code {
  background: var(--vc-surface) !important;
  border: 1px solid var(--vc-border);
  color: #2d3255;
  border-radius: 10px;
}

/* Markdown lists - arrow bullets */
.stMarkdown ul {
  list-style: none;
  padding-left: 0;
}
.stMarkdown ul li {
  position: relative;
  padding-left: 22px;
  margin: 4px 0;
}
.stMarkdown ul li::before {
  content: '\\2192'; /* right arrow */
  position: absolute;
  left: 0;
  color: var(--vc-accent);
  font-weight: 700;
}

/* Footer */
.vendora-footer {
  border-top: 2px solid var(--vc-accent);
  padding: 14px 4px 4px 4px;
  margin-top: 36px;
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: var(--vc-muted);
  font-family: 'Segoe UI', system-ui, sans-serif;
}
</style>
"""


def apply_theme() -> None:
    """Inject the AI Faculty design-system CSS into the page."""
    st.markdown(_CSS, unsafe_allow_html=True)


def render_footer(
    *,
    app_name: str = "Vendora",
    middle: str = "Vendor Classification Agent",
    owner: str = "Payoneer TPRM",
) -> None:
    """Standardized footer with the accent top-border."""
    st.markdown(
        f"""<div class="vendora-footer">
<span>{app_name}</span>
<span>{middle}</span>
<span>{owner}</span>
</div>""",
        unsafe_allow_html=True,
    )


__all__ = ["PALETTE", "apply_theme", "render_footer"]
