# Small building blocks shared by the dashboard pages.

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd
import streamlit as st


def table(data: pd.DataFrame | list[dict[str, Any]], height: int | None = None) -> None:
    frame = data if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
    if frame.empty:
        st.info("No rows.")
        return
    config: dict[str, Any] = {
        column: st.column_config.NumberColumn(format="%d")
        for column in frame.columns if str(column).endswith("id") or column == "year"}
    config.update({column: st.column_config.DateColumn(format="YYYY-MM-DD")
                   for column in frame.columns
                   if pd.api.types.is_datetime64_any_dtype(frame[column])})
    st.dataframe(frame, hide_index=True, width="stretch", height=height or "auto",
                 column_config=config)


def metrics(values: dict[str, Any], columns: int = 4,
            help_text: dict[str, str] | None = None) -> None:
    items = list(values.items())
    for start in range(0, len(items), columns):
        cells = st.columns(columns)
        for cell, (label, value) in zip(cells, items[start:start + columns], strict=False):
            shown = f"{value:,}" if isinstance(value, int) else str(value)
            cell.metric(label.replace("_", " ").capitalize(), shown, border=True,
                        help=(help_text or {}).get(label))


def page_header(title: str, description: str) -> None:
    st.title(title)
    st.caption(description)


def insights(lines: list[str]) -> None:
    if lines:
        st.info("\n".join(f"- {line}" for line in lines), icon=":material/lightbulb:")


STYLE = """
<style>
  .block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1400px;}
  [data-testid="stMetric"] {background: #ffffff; border-radius: 14px;}
  [data-testid="stMetricValue"] {font-weight: 600; color: #3D3A4B;}
  [data-testid="stSidebar"] {background: #FBFAFE; border-right: 1px solid #ECE9F5;}
  [data-testid="stVerticalBlockBorderWrapper"] {border-radius: 14px;}
  [data-testid="stForm"] {border-radius: 14px; background: #FBFAFE;}
  [data-testid="stAlertContainer"] {border-radius: 12px;}
  h1 {font-weight: 700; letter-spacing: -0.02em; color: #3D3A4B;}
  .stTabs [data-baseweb="tab"] {font-size: 1rem;}

  [class*="st-key-nav_"] {margin-bottom: -10px;}
  [class*="st-key-nav_"] button {padding: 0.6rem 0.8rem; border-radius: 10px; color: #3D3A4B;}
  [class*="st-key-nav_"] button:hover {background: #F1EFFC; color: #3D3A4B;}
  [class*="st-key-nav_"] button > div {width: 100%; justify-content: flex-start;}
  [class*="st-key-nav_"] button > div > span {gap: 0.9rem;}
  [class*="st-key-nav_"] button p {font-size: 1.05rem;}
  [class*="st-key-nav_"] [data-testid="stIconMaterial"] {font-size: 1.5rem;}
</style>
"""


def apply_style() -> None:
    st.markdown(STYLE, unsafe_allow_html=True)


def highlight_nav(key: str) -> None:
    st.markdown(f"<style>.st-key-{key} button {{background: #E9E5FA;}}"
                f".st-key-{key} button p {{font-weight: 600;}}</style>", unsafe_allow_html=True)


def csv_download(frame: pd.DataFrame, file_name: str, label: str = "Download CSV",
                 on_click: Callable[[], None] | None = None) -> None:
    st.download_button(label, frame.to_csv(index=False).encode("utf-8"), file_name=file_name,
                       mime="text/csv", disabled=frame.empty, on_click=on_click or "ignore",
                       icon=":material/download:", width="stretch")
