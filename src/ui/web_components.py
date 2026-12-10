"""Charts and tables shared by the dashboard pages."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

SERIES = "#257de0"      # main series colour (same as the PNG charts)
ACCENT = "#f47230"      # reference lines (e.g. the average)


def _tooltip(table: pd.DataFrame) -> list[alt.Tooltip]:
    return [alt.Tooltip(column, format=",.4~f" if pd.api.types.is_float_dtype(table[column])
                        else ",d" if pd.api.types.is_integer_dtype(table[column]) else "")
            for column in table.columns]


def bar_chart(table: pd.DataFrame, category: str, value: str, title: str,
              horizontal: bool = True, order: str | None = "descending") -> None:
    """Bar chart with tooltips. order: "descending", "ascending" or None (keep table order)."""
    if table.empty:
        st.info("No data to chart.")
        return
    axis = "x" if horizontal else "y"
    axis_sort = {"descending": f"-{axis}", "ascending": axis}.get(order or "")
    if horizontal:
        encoding = {"y": alt.Y(f"{category}:N", sort=axis_sort, title=None),
                    "x": alt.X(f"{value}:Q", title=value.replace("_", " "))}
    else:
        encoding = {"x": alt.X(f"{category}:O", sort=axis_sort, title=category.replace("_", " "),
                               axis=alt.Axis(labelAngle=0)),
                    "y": alt.Y(f"{value}:Q", title=value.replace("_", " "))}
    chart = (alt.Chart(table, title=title)
             .mark_bar(color=SERIES, cornerRadiusEnd=4)
             .encode(**encoding, tooltip=_tooltip(table)))
    labels = chart.mark_text(align="left" if horizontal else "center",
                             dx=4 if horizontal else 0, dy=0 if horizontal else -6,
                             color="#666666").encode(text=alt.Text(f"{value}:Q", format=",.4~f"))
    st.altair_chart(chart + labels, width="stretch")


def line_chart(table: pd.DataFrame, x: str, y: str, title: str) -> None:
    """Line over time with a dashed average line and hover points."""
    if table.empty:
        st.info("No data to chart.")
        return
    data = table.assign(**{x: pd.to_datetime(table[x])})
    base = alt.Chart(data, title=title)
    line = base.mark_line(color=SERIES, strokeWidth=2, point=alt.OverlayMarkDef(size=40)).encode(
        x=alt.X(f"{x}:T", title=None), y=alt.Y(f"{y}:Q", title=y.replace("_", " ")),
        tooltip=_tooltip(table))
    average = base.mark_rule(color=ACCENT, strokeDash=[6, 4]).encode(y=f"mean({y}):Q")
    st.altair_chart(line + average, width="stretch")
    st.caption(f"Dashed line: average of {data[y].mean():,.0f} {y.replace('_', ' ')} per period.")


def table(data: pd.DataFrame | list[dict[str, Any]], height: int | None = None) -> None:
    """Sortable table; identifier columns are shown without thousands separators."""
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
    """Headline numbers as bordered cards, `columns` per row."""
    items = list(values.items())
    for start in range(0, len(items), columns):
        cells = st.columns(columns)
        for cell, (label, value) in zip(cells, items[start:start + columns], strict=False):
            shown = f"{value:,}" if isinstance(value, int) else str(value)
            cell.metric(label.replace("_", " ").capitalize(), shown, border=True,
                        help=(help_text or {}).get(label))


def page_header(title: str, description: str) -> None:
    """Page title with a one-line explanation of what the page is for."""
    st.title(title)
    st.caption(description)


def insights(lines: list[str]) -> None:
    """Short, plain-language findings in a highlighted box."""
    if lines:
        st.info("\n".join(f"- {line}" for line in lines), icon=":material/lightbulb:")


STYLE = """
<style>
  .block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1300px;}
  [data-testid="stMetric"] {background: #ffffff; border-radius: 12px;}
  [data-testid="stMetricValue"] {font-weight: 600;}
  [data-testid="stSidebar"] {background: #ffffff; border-right: 1px solid #e6e6e6;}
  [data-testid="stForm"] {border-radius: 12px; background: #fafbfc;}
  h1 {font-weight: 700; letter-spacing: -0.02em;}

  /* sidebar links: icon + label rows */
  [class*="st-key-nav_"] {margin-bottom: -10px;}
  [class*="st-key-nav_"] button {padding: 0.6rem 0.8rem; border-radius: 10px; color: #191919;}
  [class*="st-key-nav_"] button:hover {background: #f2f4f7; color: #191919;}
  [class*="st-key-nav_"] button > div {width: 100%; justify-content: flex-start;}
  [class*="st-key-nav_"] button > div > span {gap: 0.9rem;}
  [class*="st-key-nav_"] button p {font-size: 1.05rem;}
  [class*="st-key-nav_"] [data-testid="stIconMaterial"] {font-size: 1.5rem;}
</style>
"""


def apply_style() -> None:
    st.markdown(STYLE, unsafe_allow_html=True)


def highlight_nav(key: str) -> None:
    """Mark the current page's sidebar link."""
    st.markdown(f"<style>.st-key-{key} button {{background: #e8f1fc; font-weight: 600;}}"
                f".st-key-{key} button p {{font-weight: 600;}}</style>", unsafe_allow_html=True)


def csv_download(frame: pd.DataFrame, file_name: str, label: str = "Download CSV",
                 on_click: Callable[[], None] | None = None) -> None:
    """Download button for a table as CSV; on_click runs when it is pressed (e.g. logging)."""
    st.download_button(label, frame.to_csv(index=False).encode("utf-8"), file_name=file_name,
                       mime="text/csv", disabled=frame.empty, on_click=on_click or "ignore",
                       icon=":material/download:")
