"""
Chart helper — builds Apache ECharts option objects from LLM recommendations + query results.

Supports: bar, stacked_bar, line, area, pie, doughnut, nightingale, scatter, heatmap,
          treemap, funnel, gauge, radar, boxplot, waterfall, sankey, sunburst
"""

import json
import logging
import re
from decimal import Decimal
from typing import Any
from api.models import ChartData

logger = logging.getLogger(__name__)

# ── Color palette ──────────────────────────────────────────────────────
_COLORS = [
    '#5470c6', '#91cc75', '#fac858', '#ee6666', '#73c0de',
    '#3ba272', '#fc8452', '#9a60b4', '#ea7ccc', '#4e79a7',
    '#f28e2b', '#e15759', '#76b7b2', '#59a14f', '#edc948',
]

_VALID_CHART_TYPES = {
    "bar", "stacked_bar", "horizontal_bar",
    "line", "area",
    "pie", "doughnut", "nightingale",
    "scatter", "heatmap",
    "treemap", "funnel", "gauge",
    "radar", "boxplot", "waterfall",
    "sankey", "sunburst",
}

# ── Type normalization map ─────────────────────────────────────────────
_TYPE_ALIASES = {
    "stacked bar": "stacked_bar", "stacked": "stacked_bar", "grouped bar": "stacked_bar",
    "horizontal bar": "horizontal_bar", "horizontal": "horizontal_bar",
    "area chart": "area", "area": "area", "filled line": "area",
    "donut": "doughnut", "ring": "doughnut",
    "nightingale": "nightingale", "rose": "nightingale", "polar": "nightingale",
    "heat_map": "heatmap", "heat map": "heatmap", "matrix": "heatmap",
    "tree map": "treemap", "tree_map": "treemap",
    "box plot": "boxplot", "box_plot": "boxplot", "whisker": "boxplot",
    "water fall": "waterfall", "water_fall": "waterfall",
    "spider": "radar",
    "kpi": "gauge", "meter": "gauge",
    "flow": "sankey",
    "sun burst": "sunburst", "sun_burst": "sunburst",
    "histogram": "bar",
    "polararea": "nightingale", "polar area": "nightingale",
}


# ═══════════════════════════════════════════════════════════════════════
#  Utilities
# ═══════════════════════════════════════════════════════════════════════

def _is_numeric(val: Any) -> bool:
    return isinstance(val, (int, float, Decimal)) and not isinstance(val, bool)


def _to_float(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


def _find_col(cols: list[str], key: str) -> str | None:
    if not key:
        return None
    low = key.lower()
    for c in cols:
        if c.lower() == low:
            return c
    for c in cols:
        if low in c.lower() or c.lower() in low:
            return c
    return None


def _classify_columns(results: list[dict]) -> tuple[list[str], list[str]]:
    cols = list(results[0].keys())
    str_cols, num_cols = [], []
    for c in cols:
        for row in results[:10]:
            val = row.get(c)
            if val is None:
                continue
            (num_cols if _is_numeric(val) else str_cols).append(c)
            break
        else:
            str_cols.append(c)
    return str_cols, num_cols


def _base_option(title: str) -> dict:
    """Common ECharts option skeleton with dark theme."""
    return {
        "backgroundColor": "transparent",
        "title": {
            "text": title,
            "left": "center",
            "textStyle": {"color": "#e6edf3", "fontSize": 14, "fontWeight": 600},
        },
        "tooltip": {"trigger": "item", "backgroundColor": "#1c2333",
                     "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}},
        "toolbox": {
            "feature": {
                "saveAsImage": {"title": "Save", "pixelRatio": 2},
                "dataView": {"title": "Data", "readOnly": True,
                              "textAreaColor": "#0d1117", "textColor": "#e6edf3",
                              "buttonColor": "#2f81f7"},
                "restore": {"title": "Reset"},
            },
            "iconStyle": {"borderColor": "#8b949e"},
            "right": 16, "top": 4,
        },
        "color": _COLORS,
    }


# ═══════════════════════════════════════════════════════════════════════
#  Chart builders — each returns a full ECharts option dict
# ═══════════════════════════════════════════════════════════════════════

def _build_bar(title, labels, values, value_key, horizontal=False):
    opt = _base_option(title)
    cat_axis = {"type": "category", "data": labels,
                "axisLabel": {"color": "#8b949e", "rotate": 0 if horizontal else 30},
                "axisLine": {"lineStyle": {"color": "#30363d"}}}
    val_axis = {"type": "value",
                "axisLabel": {"color": "#8b949e"},
                "splitLine": {"lineStyle": {"color": "#30363d"}}}
    if horizontal:
        opt["yAxis"] = cat_axis
        opt["xAxis"] = val_axis
    else:
        opt["xAxis"] = cat_axis
        opt["yAxis"] = val_axis
    opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333",
                      "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
    opt["series"] = [{"type": "bar", "data": values, "name": value_key,
                      "itemStyle": {"borderRadius": [3, 3, 0, 0] if not horizontal else [0, 3, 3, 0]}}]
    opt["grid"] = {"left": 60, "right": 30, "bottom": 60, "top": 50, "containLabel": True}
    opt["toolbox"]["feature"]["dataZoom"] = {"title": {"zoom": "Zoom", "back": "Reset"}}
    return opt


def _build_stacked_bar(title, results, str_cols, num_cols):
    """Build stacked/grouped bar from multi-column data."""
    opt = _base_option(title)
    labels = sorted(set(str(r.get(str_cols[0], "")) for r in results))

    if len(str_cols) >= 2 and len(num_cols) >= 1:
        # Pivot: str_cols[0]=x-axis, str_cols[1]=series, num_cols[0]=value
        series_key = str_cols[1]
        val_key = num_cols[0]
        series_names = sorted(set(str(r.get(series_key, "")) for r in results))
        series_data = {s: {l: 0 for l in labels} for s in series_names}
        for r in results:
            s = str(r.get(series_key, ""))
            l = str(r.get(str_cols[0], ""))
            series_data[s][l] = _to_float(r.get(val_key, 0))
        opt["legend"] = {"data": series_names, "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["series"] = [{"type": "bar", "name": s, "stack": "total",
                          "data": [series_data[s].get(l, 0) for l in labels],
                          "emphasis": {"focus": "series"}} for s in series_names]
    else:
        # Multiple numeric columns as series
        opt["legend"] = {"data": num_cols, "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["series"] = [{"type": "bar", "name": nc, "stack": "total",
                          "data": [_to_float(r.get(nc, 0)) for r in results]}
                         for nc in num_cols]

    opt["xAxis"] = {"type": "category", "data": labels,
                    "axisLabel": {"color": "#8b949e", "rotate": 30},
                    "axisLine": {"lineStyle": {"color": "#30363d"}}}
    opt["yAxis"] = {"type": "value", "axisLabel": {"color": "#8b949e"},
                    "splitLine": {"lineStyle": {"color": "#30363d"}}}
    opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333",
                      "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
    opt["grid"] = {"left": 60, "right": 30, "bottom": 60, "top": 60, "containLabel": True}
    return opt


def _build_line(title, labels, values, value_key, area=False):
    opt = _base_option(title)
    opt["xAxis"] = {"type": "category", "data": labels, "boundaryGap": False,
                    "axisLabel": {"color": "#8b949e", "rotate": 30},
                    "axisLine": {"lineStyle": {"color": "#30363d"}}}
    opt["yAxis"] = {"type": "value", "axisLabel": {"color": "#8b949e"},
                    "splitLine": {"lineStyle": {"color": "#30363d"}}}
    opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333",
                      "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
    series = {"type": "line", "data": values, "name": value_key, "smooth": True,
              "symbol": "circle", "symbolSize": 6,
              "lineStyle": {"width": 2.5}}
    if area:
        series["areaStyle"] = {"opacity": 0.15}
    opt["series"] = [series]
    opt["grid"] = {"left": 60, "right": 30, "bottom": 60, "top": 50, "containLabel": True}
    opt["toolbox"]["feature"]["dataZoom"] = {"title": {"zoom": "Zoom", "back": "Reset"}}
    return opt


def _build_pie(title, data_pairs, chart_type="pie"):
    opt = _base_option(title)
    radius = {"pie": [0, "65%"], "doughnut": ["40%", "65%"], "nightingale": [20, "65%"]}
    series = {
        "type": "pie",
        "radius": radius.get(chart_type, [0, "65%"]),
        "data": data_pairs,
        "emphasis": {"itemStyle": {"shadowBlur": 10, "shadowOffsetX": 0, "shadowColor": "rgba(0,0,0,0.5)"}},
        "label": {"color": "#e6edf3", "fontSize": 12},
        "itemStyle": {"borderRadius": 6, "borderColor": "#1c2333", "borderWidth": 2},
    }
    if chart_type == "nightingale":
        series["roseType"] = "area"
    opt["legend"] = {"orient": "vertical", "right": 10, "top": "middle",
                     "textStyle": {"color": "#8b949e"}}
    opt["tooltip"]["trigger"] = "item"
    opt["series"] = [series]
    return opt


def _build_scatter(title, data_points, x_name, y_name):
    opt = _base_option(title)
    opt["xAxis"] = {"type": "value", "name": x_name,
                    "nameTextStyle": {"color": "#8b949e"},
                    "axisLabel": {"color": "#8b949e"},
                    "splitLine": {"lineStyle": {"color": "#30363d"}}}
    opt["yAxis"] = {"type": "value", "name": y_name,
                    "nameTextStyle": {"color": "#8b949e"},
                    "axisLabel": {"color": "#8b949e"},
                    "splitLine": {"lineStyle": {"color": "#30363d"}}}
    opt["series"] = [{"type": "scatter", "data": data_points, "symbolSize": 10,
                      "emphasis": {"focus": "self"}}]
    opt["tooltip"]["trigger"] = "item"
    opt["grid"] = {"left": 60, "right": 30, "bottom": 50, "top": 50, "containLabel": True}
    opt["toolbox"]["feature"]["dataZoom"] = {"title": {"zoom": "Zoom", "back": "Reset"}}
    opt["toolbox"]["feature"]["brush"] = {"title": {"lineX": "X Select", "lineY": "Y Select",
                                                     "rect": "Box Select", "clear": "Clear"}}
    return opt


def _build_heatmap(title, results, x_key, y_key, v_key):
    x_cats = list(dict.fromkeys(str(r.get(x_key, "")) for r in results))
    y_cats = list(dict.fromkeys(str(r.get(y_key, "")) for r in results))
    data = []
    all_v = []
    for r in results:
        xi = x_cats.index(str(r.get(x_key, "")))
        yi = y_cats.index(str(r.get(y_key, "")))
        v = _to_float(r.get(v_key, 0))
        data.append([xi, yi, v])
        all_v.append(v)

    opt = _base_option(title)
    opt["xAxis"] = {"type": "category", "data": x_cats, "splitArea": {"show": True},
                    "axisLabel": {"color": "#8b949e", "rotate": 30},
                    "axisLine": {"lineStyle": {"color": "#30363d"}}}
    opt["yAxis"] = {"type": "category", "data": y_cats, "splitArea": {"show": True},
                    "axisLabel": {"color": "#8b949e"},
                    "axisLine": {"lineStyle": {"color": "#30363d"}}}
    opt["visualMap"] = {"min": min(all_v) if all_v else 0, "max": max(all_v) if all_v else 1,
                        "calculable": True, "orient": "horizontal", "left": "center", "bottom": 5,
                        "inRange": {"color": ["#313695", "#4575b4", "#74add1", "#abd9e9",
                                              "#fee090", "#fdae61", "#f46d43", "#d73027"]},
                        "textStyle": {"color": "#8b949e"}}
    opt["series"] = [{"type": "heatmap", "data": data,
                      "label": {"show": len(data) < 100, "color": "#e6edf3"},
                      "emphasis": {"itemStyle": {"shadowBlur": 10, "shadowColor": "rgba(0,0,0,0.5)"}}}]
    opt["grid"] = {"left": 80, "right": 30, "bottom": 80, "top": 50, "containLabel": True}
    opt["tooltip"]["formatter"] = None  # handled by ECharts default for heatmap
    return opt


def _build_treemap(title, results, cat_key, val_key, group_key=None):
    opt = _base_option(title)
    if group_key:
        groups = {}
        for r in results:
            g = str(r.get(group_key, "Other"))
            if g not in groups:
                groups[g] = []
            groups[g].append({"name": str(r.get(cat_key, "")), "value": _to_float(r.get(val_key, 0))})
        tree_data = [{"name": g, "children": children} for g, children in groups.items()]
    else:
        tree_data = [{"name": str(r.get(cat_key, "")), "value": _to_float(r.get(val_key, 0))} for r in results]

    opt["series"] = [{
        "type": "treemap", "data": tree_data, "roam": False,
        "breadcrumb": {"show": True, "itemStyle": {"color": "#1c2333", "borderColor": "#30363d",
                                                    "textStyle": {"color": "#e6edf3"}}},
        "label": {"show": True, "color": "#e6edf3", "fontSize": 12},
        "upperLabel": {"show": True, "color": "#e6edf3", "height": 24},
        "levels": [
            {"itemStyle": {"borderColor": "#30363d", "borderWidth": 2, "gapWidth": 2}},
            {"itemStyle": {"borderColor": "#30363d", "borderWidth": 1, "gapWidth": 1},
             "upperLabel": {"show": True}},
        ],
    }]
    return opt


def _build_funnel(title, data_pairs):
    opt = _base_option(title)
    sorted_data = sorted(data_pairs, key=lambda x: x["value"], reverse=True)
    opt["legend"] = {"data": [d["name"] for d in sorted_data], "orient": "vertical",
                     "right": 10, "top": "middle", "textStyle": {"color": "#8b949e"}}
    opt["series"] = [{"type": "funnel", "left": 60, "right": 100, "top": 50, "bottom": 30,
                      "width": "70%", "sort": "descending", "gap": 2,
                      "data": sorted_data,
                      "label": {"show": True, "color": "#e6edf3", "position": "inside"},
                      "emphasis": {"label": {"fontSize": 16}},
                      "itemStyle": {"borderColor": "#1c2333", "borderWidth": 1}}]
    return opt


def _build_gauge(title, value, max_val=None, label=""):
    opt = _base_option(title)
    if max_val is None:
        max_val = value * 1.5 if value > 0 else 100
    opt["series"] = [{
        "type": "gauge",
        "startAngle": 210, "endAngle": -30,
        "min": 0, "max": max_val,
        "detail": {"valueAnimation": True, "color": "#e6edf3", "fontSize": 28,
                   "formatter": "{value}"},
        "data": [{"value": value, "name": label}],
        "axisLine": {"lineStyle": {"width": 20,
                     "color": [[0.3, "#ee6666"], [0.7, "#fac858"], [1, "#91cc75"]]}},
        "axisTick": {"lineStyle": {"color": "#8b949e"}},
        "axisLabel": {"color": "#8b949e", "distance": 25},
        "splitLine": {"lineStyle": {"color": "#8b949e"}},
        "pointer": {"itemStyle": {"color": "#e6edf3"}},
        "title": {"color": "#8b949e", "offsetCenter": [0, "80%"]},
    }]
    return opt


def _build_radar(title, indicators, values, value_key):
    opt = _base_option(title)
    max_val = max(values) * 1.2 if values else 100
    opt["radar"] = {"indicator": [{"name": ind, "max": max_val} for ind in indicators],
                    "axisName": {"color": "#e6edf3"},
                    "splitLine": {"lineStyle": {"color": "#30363d"}},
                    "splitArea": {"areaStyle": {"color": ["rgba(255,255,255,0.02)", "rgba(255,255,255,0.05)"]}},
                    "axisLine": {"lineStyle": {"color": "#30363d"}}}
    opt["series"] = [{"type": "radar", "data": [{"value": values, "name": value_key,
                      "areaStyle": {"opacity": 0.15}}]}]
    opt["legend"] = {"data": [value_key], "textStyle": {"color": "#8b949e"}, "bottom": 10}
    return opt


def _build_waterfall(title, labels, values, value_key):
    """Waterfall: cumulative additions/subtractions."""
    opt = _base_option(title)
    # Build helper (invisible base) and visible bars
    total = 0
    base_data = []
    bar_data = []
    for i, v in enumerate(values):
        if v >= 0:
            base_data.append(total)
            bar_data.append(v)
            total += v
        else:
            total += v
            base_data.append(total)
            bar_data.append(abs(v))

    opt["xAxis"] = {"type": "category", "data": labels,
                    "axisLabel": {"color": "#8b949e", "rotate": 30},
                    "axisLine": {"lineStyle": {"color": "#30363d"}}}
    opt["yAxis"] = {"type": "value", "axisLabel": {"color": "#8b949e"},
                    "splitLine": {"lineStyle": {"color": "#30363d"}}}
    opt["series"] = [
        {"type": "bar", "stack": "wf", "data": base_data, "itemStyle": {"color": "transparent"},
         "emphasis": {"itemStyle": {"color": "transparent"}}},
        {"type": "bar", "stack": "wf", "name": value_key, "data": bar_data,
         "label": {"show": True, "position": "top", "color": "#8b949e"}},
    ]
    opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333",
                      "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
    opt["grid"] = {"left": 60, "right": 30, "bottom": 60, "top": 50}
    return opt


def _build_boxplot(title, results, cat_key, val_key):
    """Box plot from grouped data."""
    groups = {}
    for r in results:
        cat = str(r.get(cat_key, ""))
        if cat not in groups:
            groups[cat] = []
        groups[cat].append(_to_float(r.get(val_key, 0)))

    categories = list(groups.keys())
    box_data = []
    for cat in categories:
        vals = sorted(groups[cat])
        n = len(vals)
        if n < 5:
            box_data.append(vals + [0] * (5 - n))
        else:
            q1_i, q3_i = n // 4, 3 * n // 4
            box_data.append([vals[0], vals[q1_i], vals[n // 2], vals[q3_i], vals[-1]])

    opt = _base_option(title)
    opt["xAxis"] = {"type": "category", "data": categories,
                    "axisLabel": {"color": "#8b949e"},
                    "axisLine": {"lineStyle": {"color": "#30363d"}}}
    opt["yAxis"] = {"type": "value", "axisLabel": {"color": "#8b949e"},
                    "splitLine": {"lineStyle": {"color": "#30363d"}}}
    opt["series"] = [{"type": "boxplot", "data": box_data,
                      "itemStyle": {"borderColor": "#5470c6", "color": "rgba(84,112,198,0.2)"}}]
    opt["grid"] = {"left": 60, "right": 30, "bottom": 50, "top": 50}
    return opt


# ═══════════════════════════════════════════════════════════════════════
#  Main entry point
# ═══════════════════════════════════════════════════════════════════════

def parse_chart_recommendation(llm_response: str, results: list[dict[str, Any]]) -> ChartData | None:
    if not results:
        return None

    text = llm_response.strip()
    if text.upper().startswith("TABLE"):
        return None

    # Extract JSON
    json_match = re.search(r"\{[^{}]*\}", text)
    if not json_match:
        json_match = re.search(r"\{.*\}", text, re.DOTALL)
    if not json_match:
        logger.warning(f"No JSON in chart rec: {text[:200]}")
        return None

    try:
        spec = json.loads(json_match.group())
    except json.JSONDecodeError as e:
        logger.warning(f"Bad JSON in chart rec: {e}")
        return None

    # Normalize chart type
    raw_type = spec.get("chart_type", "bar").lower().strip()
    chart_type = _TYPE_ALIASES.get(raw_type, raw_type)
    if chart_type not in _VALID_CHART_TYPES:
        chart_type = "bar"

    title = spec.get("title", "Query Results")
    cols = list(results[0].keys())
    str_cols, num_cols = _classify_columns(results)

    # Resolve column keys
    label_key = _find_col(cols, spec.get("label_key", ""))
    value_key = _find_col(cols, spec.get("value_key", ""))

    try:
        option = _build_chart(chart_type, spec, title, results, cols, str_cols, num_cols, label_key, value_key)
    except Exception as e:
        logger.error(f"Chart build failed for {chart_type}: {e}", exc_info=True)
        return None

    if option is None:
        return None

    return ChartData(chart_type=chart_type, title=title, option=option)


def _build_chart(chart_type, spec, title, results, cols, str_cols, num_cols, label_key, value_key):
    """Route to the appropriate builder."""

    # ── Gauge (special: single value) ──────────────────────────────
    if chart_type == "gauge":
        vk = value_key or (num_cols[0] if num_cols else None)
        if not vk:
            return None
        val = _to_float(results[0].get(vk, 0))
        label = str(results[0].get(str_cols[0], "")) if str_cols else vk
        return _build_gauge(title, val, label=label)

    # ── Heatmap ────────────────────────────────────────────────────
    if chart_type == "heatmap":
        x_key = _find_col(cols, spec.get("x_key", "")) or _find_col(cols, spec.get("label_key", ""))
        y_key = _find_col(cols, spec.get("y_key", ""))
        v_key = _find_col(cols, spec.get("value_key", ""))
        if not x_key or not y_key or not v_key:
            if len(cols) >= 3 and num_cols:
                non_val = [c for c in cols if c != num_cols[-1]]
                x_key = x_key or non_val[0]
                y_key = y_key or (non_val[1] if len(non_val) > 1 else non_val[0])
                v_key = v_key or num_cols[-1]
            else:
                return None
        return _build_heatmap(title, results, x_key, y_key, v_key)

    # ── Scatter ────────────────────────────────────────────────────
    if chart_type == "scatter":
        xk = _find_col(cols, spec.get("x_key", "")) or (num_cols[0] if len(num_cols) >= 2 else None)
        yk = _find_col(cols, spec.get("y_key", "")) or (num_cols[1] if len(num_cols) >= 2 else None)
        if not xk or not yk:
            return None
        points = [[_to_float(r.get(xk, 0)), _to_float(r.get(yk, 0))] for r in results[:500]]
        return _build_scatter(title, points, xk, yk)

    # ── Boxplot ────────────────────────────────────────────────────
    if chart_type == "boxplot":
        ck = label_key or (str_cols[0] if str_cols else None)
        vk = value_key or (num_cols[0] if num_cols else None)
        if not ck or not vk:
            return None
        return _build_boxplot(title, results, ck, vk)

    # ── Treemap ────────────────────────────────────────────────────
    if chart_type == "treemap":
        ck = label_key or (str_cols[0] if str_cols else None)
        vk = value_key or (num_cols[0] if num_cols else None)
        gk = _find_col(cols, spec.get("group_key", "")) or (str_cols[1] if len(str_cols) >= 2 else None)
        if not ck or not vk:
            return None
        return _build_treemap(title, results, ck, vk, gk)

    # ── Sunburst ───────────────────────────────────────────────────
    if chart_type == "sunburst":
        ck = label_key or (str_cols[0] if str_cols else None)
        vk = value_key or (num_cols[0] if num_cols else None)
        gk = _find_col(cols, spec.get("group_key", "")) or (str_cols[1] if len(str_cols) >= 2 else None)
        if not ck or not vk:
            return None
        # Reuse treemap structure but render as sunburst
        opt = _base_option(title)
        if gk:
            groups = {}
            for r in results:
                g = str(r.get(gk, "Other"))
                if g not in groups:
                    groups[g] = []
                groups[g].append({"name": str(r.get(ck, "")), "value": _to_float(r.get(vk, 0))})
            sun_data = [{"name": g, "children": ch} for g, ch in groups.items()]
        else:
            sun_data = [{"name": str(r.get(ck, "")), "value": _to_float(r.get(vk, 0))} for r in results]
        opt["series"] = [{"type": "sunburst", "data": sun_data, "radius": [0, "90%"],
                          "label": {"color": "#e6edf3", "fontSize": 11},
                          "itemStyle": {"borderColor": "#1c2333", "borderWidth": 2}}]
        return opt

    # ── Sankey ─────────────────────────────────────────────────────
    if chart_type == "sankey":
        if len(str_cols) >= 2 and num_cols:
            src_key, tgt_key = str_cols[0], str_cols[1]
            vk = value_key or num_cols[0]
            nodes_set = set()
            links = []
            for r in results:
                s, t = str(r.get(src_key, "")), str(r.get(tgt_key, ""))
                nodes_set.add(s)
                nodes_set.add(t)
                links.append({"source": s, "target": t, "value": _to_float(r.get(vk, 0))})
            opt = _base_option(title)
            opt["series"] = [{"type": "sankey", "data": [{"name": n} for n in nodes_set],
                              "links": links, "emphasis": {"focus": "adjacency"},
                              "lineStyle": {"color": "gradient", "curveness": 0.5},
                              "label": {"color": "#e6edf3"}}]
            return opt
        return None

    # ── Funnel ─────────────────────────────────────────────────────
    if chart_type == "funnel":
        lk = label_key or (str_cols[0] if str_cols else None)
        vk = value_key or (num_cols[0] if num_cols else None)
        if not lk or not vk:
            return None
        pairs = [{"name": str(r.get(lk, "")), "value": _to_float(r.get(vk, 0))} for r in results[:20]]
        return _build_funnel(title, pairs)

    # ── Radar ──────────────────────────────────────────────────────
    if chart_type == "radar":
        lk = label_key or (str_cols[0] if str_cols else None)
        vk = value_key or (num_cols[0] if num_cols else None)
        if not lk or not vk:
            return None
        indicators = [str(r.get(lk, "")) for r in results[:15]]
        values = [_to_float(r.get(vk, 0)) for r in results[:15]]
        return _build_radar(title, indicators, values, vk)

    # ── Stacked bar ────────────────────────────────────────────────
    if chart_type == "stacked_bar":
        return _build_stacked_bar(title, results, str_cols, num_cols)

    # ── Waterfall ──────────────────────────────────────────────────
    if chart_type == "waterfall":
        lk = label_key or (str_cols[0] if str_cols else None)
        vk = value_key or (num_cols[0] if num_cols else None)
        if not lk or not vk:
            return None
        labels = [str(r.get(lk, "")) for r in results[:30]]
        values = [_to_float(r.get(vk, 0)) for r in results[:30]]
        return _build_waterfall(title, labels, values, vk)

    # ── Resolve label/value for standard charts ────────────────────
    lk = label_key
    vk = value_key
    if not lk or not vk:
        if str_cols and num_cols:
            lk = lk or str_cols[0]
            vk = vk or num_cols[0]
        elif len(cols) >= 2:
            lk = cols[0]
            vk = cols[1]
        else:
            return None
    if lk not in cols:
        lk = str_cols[0] if str_cols else cols[0]
    if vk not in cols:
        vk = num_cols[0] if num_cols else cols[-1]

    max_items = 15 if chart_type in ("pie", "doughnut", "nightingale") else 50
    labels = [str(r.get(lk, "")) for r in results[:max_items]]
    values = [_to_float(r.get(vk, 0)) for r in results[:max_items]]

    # ── Pie / Doughnut / Nightingale ───────────────────────────────
    if chart_type in ("pie", "doughnut", "nightingale"):
        pairs = [{"name": l, "value": v} for l, v in zip(labels, values)]
        return _build_pie(title, pairs, chart_type)

    # ── Line / Area ────────────────────────────────────────────────
    if chart_type in ("line", "area"):
        return _build_line(title, labels, values, vk, area=(chart_type == "area"))

    # ── Horizontal bar ─────────────────────────────────────────────
    if chart_type == "horizontal_bar":
        return _build_bar(title, labels, values, vk, horizontal=True)

    # ── Default: bar ───────────────────────────────────────────────
    return _build_bar(title, labels, values, vk)
