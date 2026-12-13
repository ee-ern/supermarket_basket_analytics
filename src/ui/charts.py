# Interactive Altair charts in macaron colours. Each takes an analytics table.

from __future__ import annotations

import altair as alt
import networkx as nx
import pandas as pd

from src.algorithms.cooccurrence_graph import ItemCooccurrenceGraph

LAVENDER = "#8E80D8"
PEACH = "#F29A6B"
SKY = "#5FB3DE"
ROSE = "#E37C9A"
HONEY = "#CDAA3A"
MINT = "#5FBF9E"
PALETTE = [LAVENDER, PEACH, SKY, ROSE, HONEY]     # fixed order, checked for colour blindness
ROSE_RAMP = ["#FDEEF2", "#F5C2CF", "#E37C9A", "#B24D6E"]
LAVENDER_RAMP = ["#F1EFFC", "#C9C2F0", "#8E80D8", "#5B4DAE"]
INK = "#3D3A4B"
MUTED = "#8A8797"
GRID = "#EFEDF3"


def _style(chart: alt.Chart, title: str, height: int) -> alt.Chart:
    # height is the plot area; title, legend and axes are added around it
    return (chart.properties(title=title, height=height,
                             autosize=alt.AutoSizeParams(type="fit-x", contains="padding"))
            .configure_view(stroke=None)
            .configure_axis(gridColor=GRID, domainColor=GRID, tickColor=GRID,
                            labelColor=MUTED, titleColor=MUTED, labelFontSize=11)
            .configure_title(anchor="start", color=INK, fontSize=15, fontWeight=600)
            .configure_legend(labelColor=INK, titleColor=MUTED, orient="top"))


def _heat_text(base: alt.Chart, value: str, cut: float) -> alt.Chart:
    # numbers inside heatmap cells: white on dark cells, dark on light ones
    return base.mark_text(fontSize=11).encode(
        text=alt.Text(f"{value}:Q", format=","),
        color=alt.condition(f"datum.{value} > {cut}", alt.value("white"), alt.value(INK)))


def monthly_trend(monthly: pd.DataFrame) -> alt.Chart:
    data = monthly.assign(month=pd.to_datetime(monthly["month"]))
    average = float(data["baskets"].mean())
    base = alt.Chart(data).encode(
        x=alt.X("month:T", title=None, axis=alt.Axis(format="%b %y", labelAngle=0)))
    area = base.mark_area(
        line={"color": ROSE, "strokeWidth": 2.5},
        color=alt.Gradient(gradient="linear", x1=1, x2=1, y1=1, y2=0,
                           stops=[alt.GradientStop(color="#FFFFFF", offset=0),
                                  alt.GradientStop(color="#F5C2CF", offset=1)])).encode(
        y=alt.Y("baskets:Q", title="Baskets"),
        tooltip=[alt.Tooltip("month:T", format="%B %Y"), alt.Tooltip("baskets:Q", format=","),
                 alt.Tooltip("members:Q", format=","),
                 alt.Tooltip("total_quantity:Q", title="units", format=",")])
    points = base.mark_circle(color=ROSE, size=45, opacity=1).encode(y="baskets:Q")
    rule = alt.Chart(pd.DataFrame({"y": [average]})).mark_rule(
        color=LAVENDER, strokeDash=[6, 4], strokeWidth=1.5).encode(y="y:Q")
    note = alt.Chart(pd.DataFrame({"y": [average], "x": [data["month"].max()],
                                   "t": [f"average {average:,.0f}"]})).mark_text(
        align="right", dy=-10, color=LAVENDER, fontWeight=600).encode(x="x:T", y="y:Q", text="t:N")
    peak = alt.Chart(data.loc[[data["baskets"].idxmax()]]).mark_text(
        dy=-14, color=INK, fontWeight=600).encode(
        x="month:T", y="baskets:Q", text=alt.Text("baskets:Q", format=","))
    return _style(area + points + rule + note + peak, "Baskets per month", 260)


def year_comparison(monthly: pd.DataFrame) -> alt.Chart:
    dates = pd.to_datetime(monthly["month"])
    data = monthly.assign(year=dates.dt.year.astype(str), month_name=dates.dt.strftime("%b"),
                          order=dates.dt.month)
    years = sorted(data["year"].unique())
    return _style(alt.Chart(data).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=alt.X("month_name:N", sort=alt.SortField("order"), title=None,
                axis=alt.Axis(labelAngle=0)),
        xOffset=alt.XOffset("year:N"),
        y=alt.Y("baskets:Q", title="Baskets"),
        color=alt.Color("year:N", title=None,
                        scale=alt.Scale(domain=years, range=PALETTE[:len(years)])),
        tooltip=["year:N", "month_name:N", alt.Tooltip("baskets:Q", format=",")]),
        "Same month, year on year", 300)


def daily_trend(daily: pd.DataFrame) -> alt.Chart:
    data = daily.assign(date=pd.to_datetime(daily["date"])).rename(
        columns={"baskets": "Daily baskets", "rolling_7_day": "7-day average"})
    series = ["Daily baskets", "7-day average"]
    chart = alt.Chart(data).transform_fold(series, as_=["series", "value"]).mark_line().encode(
        x=alt.X("date:T", title=None),
        y=alt.Y("value:Q", title="Baskets"),
        color=alt.Color("series:N", title=None,
                        scale=alt.Scale(domain=series, range=["#BFE3F3", LAVENDER])),
        strokeWidth=alt.condition("datum.series == '7-day average'", alt.value(2.5),
                                  alt.value(1)),
        tooltip=[alt.Tooltip("date:T", format="%a %d %b %Y"), "series:N",
                 alt.Tooltip("value:Q", format=",.1f")]).interactive(bind_y=False)
    return _style(chart, "Baskets per day (scroll to zoom)", 280)


def activity_heatmap(table: pd.DataFrame) -> alt.Chart:
    base = alt.Chart(table).encode(
        x=alt.X("month:O", title=None, sort=alt.SortField("month_number"),
                axis=alt.Axis(labelAngle=0, orient="top")),
        y=alt.Y("weekday:O", title=None, sort=alt.SortField("weekday_number")))
    cells = base.mark_rect(cornerRadius=4, stroke="white", strokeWidth=2).encode(
        color=alt.Color("baskets:Q", title="Baskets", scale=alt.Scale(range=ROSE_RAMP),
                        legend=alt.Legend(orient="right", gradientLength=180)),
        tooltip=["weekday:N", "month:N", alt.Tooltip("baskets:Q", format=",")])
    cut = float(table["baskets"].quantile(0.85)) if not table.empty else 0
    return _style(cells + _heat_text(base, "baskets", cut), "When people shop: weekday × month",
                  260)


def weekday_columns(weekdays: pd.DataFrame) -> alt.Chart:
    data = weekdays.assign(day=weekdays["weekday"].str[:3])
    base = alt.Chart(data).encode(x=alt.X("day:N", sort=None, title=None,
                                          axis=alt.Axis(labelAngle=0)),
                                  y=alt.Y("baskets:Q", title="Baskets"))
    bars = base.mark_bar(color=MINT, cornerRadiusTopLeft=5, cornerRadiusTopRight=5).encode(
        tooltip=["weekday:N", alt.Tooltip("baskets:Q", format=",")])
    labels = base.mark_text(dy=-8, color=INK).encode(text=alt.Text("baskets:Q", format=","))
    return _style(bars + labels, "Baskets by day of the week", 270)


def basket_size_donut(distribution: pd.DataFrame) -> alt.Chart:
    labels = [f"{s} item" if s == 1 else f"{s} items" if s < 5 else "5+ items"
              for s in distribution["basket_size"]]
    data = (distribution.assign(size=labels).groupby("size", sort=False)
            [["baskets", "share_pct"]].sum().reset_index())
    data["slice"] = range(len(data))  # same stacking order for the arcs and their labels
    base = alt.Chart(data).encode(
        theta=alt.Theta("baskets:Q", stack=True), order=alt.Order("slice:Q"),
        color=alt.Color("size:N", title="Basket size", sort=list(data["size"]),
                        scale=alt.Scale(domain=list(data["size"]), range=PALETTE[:len(data)]),
                        legend=alt.Legend(orient="right")))
    # radii follow the plot size, so the outer labels stay inside a narrow column
    outer = "min(width, height) / 2 - 30"
    arcs = base.mark_arc(innerRadius=alt.expr(f"({outer}) * 0.56"), outerRadius=alt.expr(outer),
                         stroke="white", strokeWidth=3,
                         cornerRadius=4).encode(
        tooltip=["size:N", alt.Tooltip("baskets:Q", format=","),
                 alt.Tooltip("share_pct:Q", title="% of baskets", format=".1f")])
    pct = base.transform_calculate(pct="format(datum.share_pct, '.0f') + '%'").mark_text(
        radius=alt.expr(f"{outer} + 18"), fontSize=12).encode(text="pct:N", color=alt.value(INK))
    total = alt.Chart(pd.DataFrame({"t": [f"{int(data['baskets'].sum()):,}"]})).mark_text(
        fontSize=22, fontWeight=600, color=INK).encode(text="t:N")
    return _style(arcs + pct + total, "Basket sizes (share of baskets)", 290)


def top_items_bars(top: pd.DataFrame) -> alt.Chart:
    data = top.assign(label=[f"{b:,} · {s:.1f}%" for b, s in
                             zip(top["baskets"], top["basket_share_pct"], strict=True)])
    base = alt.Chart(data).encode(y=alt.Y("item_name:N", sort="-x", title=None,
                                          axis=alt.Axis(labelLimit=220)),
                                  x=alt.X("baskets:Q", title="Baskets containing the item"))
    bars = base.mark_bar(color=ROSE, cornerRadiusEnd=5, height={"band": 0.7}).encode(
        tooltip=["item_name:N", alt.Tooltip("baskets:Q", format=","),
                 alt.Tooltip("total_quantity:Q", title="units", format=","),
                 alt.Tooltip("basket_share_pct:Q", title="% of baskets")])
    labels = base.mark_text(align="left", dx=5, color=INK).encode(text="label:N")
    return _style(bars + labels, f"Top {len(top)} items", max(200, 30 * len(top)))


def bottom_items_lollipop(bottom: pd.DataFrame) -> alt.Chart:
    base = alt.Chart(bottom).encode(y=alt.Y("item_name:N", sort="x", title=None,
                                            axis=alt.Axis(labelLimit=220)),
                                    x=alt.X("baskets:Q", title="Baskets containing the item",
                                            axis=alt.Axis(format="d", tickMinStep=1)))
    stems = base.mark_rule(color="#D8D5E0", strokeWidth=2).encode(x2=alt.datum(0))
    dots = base.mark_circle(color=PEACH, size=140, opacity=1).encode(
        tooltip=["item_name:N", alt.Tooltip("baskets:Q", format=","),
                 alt.Tooltip("total_quantity:Q", title="units", format=",")])
    labels = base.mark_text(align="left", dx=10, color=INK).encode(text="baskets:Q")
    return _style(stems + dots + labels, f"Bottom {len(bottom)} items (slow sellers)",
                  max(200, 30 * len(bottom)))


def item_concentration(table: pd.DataFrame) -> alt.Chart:
    scale = alt.Scale(domain=[1, max(len(table), 2)], nice=False)
    base = alt.Chart(table).encode(x=alt.X("rank:Q", title="Items, best seller first", scale=scale))
    curve = base.mark_area(line={"color": LAVENDER, "strokeWidth": 2.5},
                           color="#E4E0F7", opacity=0.8).encode(
        y=alt.Y("cumulative_share_pct:Q", title="% of all purchases",
                scale=alt.Scale(domain=[0, 100])),
        tooltip=["rank:Q", "item_name:N",
                 alt.Tooltip("cumulative_share_pct:Q", title="cumulative %", format=".1f")])
    marks = table[table["rank"].isin([10, 20, 50])]
    dots = alt.Chart(marks).mark_circle(color=PEACH, size=80, opacity=1).encode(
        x="rank:Q", y="cumulative_share_pct:Q")
    notes = alt.Chart(marks).transform_calculate(
        t="'top ' + datum.rank + ': ' + format(datum.cumulative_share_pct, '.0f') + '%'"
    ).mark_text(align="left", dx=8, dy=12, color=INK).encode(
        x="rank:Q", y="cumulative_share_pct:Q", text="t:N")
    return _style(curve + dots + notes, "How concentrated sales are", 260)


def pair_heatmap(matrix: pd.DataFrame) -> alt.Chart:
    order = list(dict.fromkeys(matrix["item_a"]))
    base = alt.Chart(matrix).encode(
        x=alt.X("item_b:N", sort=order, title=None,
                axis=alt.Axis(labelAngle=-40, labelOverlap=False, labelLimit=160)),
        y=alt.Y("item_a:N", sort=order, title=None, axis=alt.Axis(labelOverlap=False)))
    cells = base.mark_rect(cornerRadius=3, stroke="white", strokeWidth=1.5).encode(
        color=alt.Color("baskets:Q", title="Baskets together",
                        scale=alt.Scale(range=LAVENDER_RAMP),
                        legend=alt.Legend(orient="right", gradientLength=200)),
        tooltip=[alt.Tooltip("item_a:N", title="item"), alt.Tooltip("item_b:N", title="with"),
                 alt.Tooltip("baskets:Q", title="baskets together", format=",")])
    cut = float(matrix["baskets"].quantile(0.8)) if not matrix.empty else 0
    return _style(cells + _heat_text(base, "baskets", cut), "Bought together: top items", 380)


def common_pairs_bars(pairs: pd.DataFrame) -> alt.Chart:
    data = pairs.assign(pair=pairs["item_a"] + " + " + pairs["item_b"])
    base = alt.Chart(data).encode(y=alt.Y("pair:N", sort="-x", title=None,
                                          axis=alt.Axis(labelLimit=260)),
                                  x=alt.X("baskets:Q", title="Baskets with both items"))
    bars = base.mark_bar(color=SKY, cornerRadiusEnd=5, height={"band": 0.7}).encode(
        tooltip=["item_a:N", "item_b:N", alt.Tooltip("baskets:Q", format=",")])
    labels = base.mark_text(align="left", dx=5, color=INK).encode(
        text=alt.Text("baskets:Q", format=","))
    return _style(bars + labels, "Most common pairs", max(200, 30 * len(data)))


def member_histogram(frequency: pd.DataFrame) -> alt.Chart:
    base = alt.Chart(frequency).encode(
        x=alt.X("baskets_per_member:O", title="Baskets per member", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("members:Q", title="Members"))
    bars = base.mark_bar(color=SKY, cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        tooltip=["baskets_per_member:O", alt.Tooltip("members:Q", format=","),
                 alt.Tooltip("share_pct:Q", title="% of members")])
    labels = base.mark_text(dy=-8, color=INK, fontSize=10).encode(
        text=alt.Text("members:Q", format=","))
    return _style(bars + labels, "How often members shop", 280)


def member_bubbles(per_member: pd.DataFrame) -> alt.Chart:
    data = (per_member.groupby(["baskets", "distinct_items"]).size()
            .rename("members").reset_index())
    chart = alt.Chart(data).mark_circle(color=LAVENDER, opacity=0.6, stroke="white",
                                        strokeWidth=1).encode(
        x=alt.X("baskets:Q", title="Baskets (shopping trips)",
                axis=alt.Axis(format="d", tickMinStep=1)),
        y=alt.Y("distinct_items:Q", title="Different items bought"),
        size=alt.Size("members:Q", title="Members", scale=alt.Scale(range=[25, 900])),
        tooltip=[alt.Tooltip("baskets:Q"), alt.Tooltip("distinct_items:Q", title="different items"),
                 alt.Tooltip("members:Q", format=",")])
    return _style(chart, "Visits vs variety (bubble size = members)", 280)


def top_members_bars(members: pd.DataFrame) -> alt.Chart:
    data = members.assign(member=[f"Member {m}" for m in members["member_id"]])
    base = alt.Chart(data).encode(y=alt.Y("member:N", sort=None, title=None),
                                  x=alt.X("baskets:Q", title="Baskets",
                                          axis=alt.Axis(format="d", tickMinStep=1)))
    bars = base.mark_bar(color=PEACH, cornerRadiusEnd=5, height={"band": 0.7}).encode(
        tooltip=["member:N", "baskets:Q", alt.Tooltip("distinct_items:Q", title="different items"),
                 alt.Tooltip("total_quantity:Q", title="units")])
    labels = base.mark_text(align="left", dx=5, color=INK).encode(text="baskets:Q")
    return _style(bars + labels, f"Top {len(members)} most active members",
                  max(200, 30 * len(members)))


def recommendation_bars(frame: pd.DataFrame, value: str, item: str) -> alt.Chart:
    data = frame.assign(label=frame[value].round(2 if value != "baskets_together" else 0))
    tooltip = ["also_bought:N", alt.Tooltip("baskets_together:Q", format=","),
               alt.Tooltip("confidence:Q", format=".1%"), alt.Tooltip("lift:Q", format=".2f")]
    y = alt.Y("also_bought:N", sort=alt.EncodingSortField(value, order="descending"), title=None,
              axis=alt.Axis(labelLimit=280))
    height = max(200, 32 * len(frame))
    if value != "lift":
        base = alt.Chart(data).encode(y=y, x=alt.X(f"{value}:Q", title=value.replace("_", " ")))
        chart = (base.mark_bar(color=LAVENDER, cornerRadiusEnd=5).encode(tooltip=tooltip)
                 + base.mark_text(align="left", dx=5, color=INK).encode(text="label:Q"))
        return _style(chart, f"Bought with {item}", height)
    # lift bars start at 1 (chance): right = more often than chance, left = less often
    data["direction"] = ["more than chance" if v >= 1 else "less than chance"
                         for v in data["lift"]]
    lifts = [*data["lift"], 1.0]
    pad = (max(lifts) - min(lifts)) * 0.15 or 0.1       # room for the value labels
    low, high = min(lifts) - pad, max(lifts) + pad
    base = alt.Chart(data).encode(y=y)
    bars = base.mark_bar(cornerRadiusEnd=5).encode(
        x=alt.X("lift:Q", title="Lift (1 = chance)", scale=alt.Scale(domain=[low, high])),
        x2=alt.datum(1),
        color=alt.Color("direction:N", title=None,
                        scale=alt.Scale(domain=["more than chance", "less than chance"],
                                        range=[LAVENDER, PEACH])),
        tooltip=tooltip)
    above = base.transform_filter("datum.lift >= 1").mark_text(
        align="left", dx=5, color=INK).encode(x="lift:Q", text="label:Q")
    below = base.transform_filter("datum.lift < 1").mark_text(
        align="right", dx=-5, color=INK).encode(x="lift:Q", text="label:Q")
    one = alt.Chart(pd.DataFrame({"x": [1]})).mark_rule(color=INK).encode(x="x:Q")
    return _style(bars + above + below + one, f"Bought with {item}", height)


def central_items_bars(central: pd.DataFrame) -> alt.Chart:
    base = alt.Chart(central).encode(y=alt.Y("item_name:N", sort="-x", title=None),
                                     x=alt.X("degree:Q", title="Different items bought with it"))
    bars = base.mark_bar(color=MINT, cornerRadiusEnd=5, height={"band": 0.7}).encode(
        tooltip=["item_name:N", "degree:Q", alt.Tooltip("degree_centrality:Q", format=".2f"),
                 alt.Tooltip("strength:Q", format=","), alt.Tooltip("baskets:Q", format=",")])
    labels = base.mark_text(align="left", dx=5, color=INK).encode(text="degree:Q")
    return _style(bars + labels, "Most connected items", max(200, 30 * len(central)))


def network(graph: ItemCooccurrenceGraph, top_items: int = 20, max_edges: int = 40) -> alt.Chart:
    g = graph.to_networkx(top_items=top_items)
    strongest = sorted(g.edges(data="weight"), key=lambda e: e[2], reverse=True)[:max_edges]
    positions = nx.spring_layout(g, seed=42, weight="weight", k=1.5 / max(len(g), 1) ** 0.5)
    nodes = pd.DataFrame([{"item": n, "x": positions[n][0], "y": positions[n][1],
                           "baskets": g.nodes[n]["baskets"]} for n in g.nodes])
    edges = pd.DataFrame([{"a": a, "b": b, "x": positions[a][0], "y": positions[a][1],
                           "x2": positions[b][0], "y2": positions[b][1], "baskets": w}
                          for a, b, w in strongest],
                         columns=["a", "b", "x", "y", "x2", "y2", "baskets"])
    hidden = alt.Axis(title=None, labels=False, ticks=False, grid=False, domain=False)
    lines = alt.Chart(edges).mark_rule(color="#C9C2F0", opacity=0.8).encode(
        x=alt.X("x:Q", axis=hidden), y=alt.Y("y:Q", axis=hidden), x2="x2:Q", y2="y2:Q",
        strokeWidth=alt.StrokeWidth("baskets:Q", scale=alt.Scale(range=[0.5, 7]), legend=None),
        tooltip=[alt.Tooltip("a:N", title="item"), alt.Tooltip("b:N", title="with"),
                 alt.Tooltip("baskets:Q", title="baskets together", format=",")])
    dots = alt.Chart(nodes).mark_circle(color=ROSE, opacity=0.9, stroke="white",
                                        strokeWidth=2).encode(
        x="x:Q", y="y:Q",
        size=alt.Size("baskets:Q", scale=alt.Scale(range=[80, 1600]), legend=None),
        tooltip=["item:N", alt.Tooltip("baskets:Q", format=",")])
    names = alt.Chart(nodes).mark_text(dy=17, fontSize=11, color=INK).encode(
        x="x:Q", y="y:Q", text="item:N")
    return _style(lines + dots + names,
                  f"Item network: {len(g)} most bought items, strongest {len(edges)} links", 520)
