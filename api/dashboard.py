"""
Dynamic dashboard data provider — fully parameterized with filter support.

Every KPI and chart respects the active filters (date range, status, equipment, etc.)
so the entire dashboard updates as a single coherent view.
"""

from typing import Any
from api.database import execute_dashboard_query
from api.models import DashboardResponse, DashboardKPI, DashboardChart
from api.chart_helper import _base_option, _COLORS


# ═══════════════════════════════════════════════════════════════════════
#  FILTER OPTIONS — returns distinct values for each filter dimension
# ═══════════════════════════════════════════════════════════════════════

def get_filter_options(module: str) -> dict[str, list[str]]:
    """Return available filter values for the given module."""
    opts = {}

    if module == "batch":
        for col, tbl in [
            ("BatchStatus", "PharmaBatches"), ("QCStatus", "PharmaBatches"),
            ("ProductName", "PharmaBatches"), ("DrugClass", "PharmaBatches"),
            ("DosageForm", "PharmaBatches"), ("Manufacturer", "PharmaBatches"),
            ("ManufacturerCountry", "PharmaBatches"),
            ("StepName", "BatchProcessSteps"),
        ]:
            rows, _ = execute_dashboard_query(f"SELECT DISTINCT [{col}] FROM dbo.[{tbl}] ORDER BY [{col}]")
            opts[col] = [str(r[col]) for r in rows if r[col] is not None]

    elif module == "mes":
        for col, tbl in [
            ("Status", "MESProductionOrders"), ("ProductionLine", "MESProductionOrders"),
            ("Area", "MESProductionOrders"), ("Priority", "MESProductionOrders"),
            ("ProductName", "MESProductionOrders"), ("ScheduledBy", "MESProductionOrders"),
            ("EquipmentType", "MESEquipmentLogs"), ("State", "MESEquipmentLogs"),
            ("ReasonCategory", "MESDowntimeEvents"), ("Category", "MESDowntimeEvents"),
            ("Impact", "MESDowntimeEvents"),
        ]:
            rows, _ = execute_dashboard_query(f"SELECT DISTINCT [{col}] FROM dbo.[{tbl}] ORDER BY [{col}]")
            opts[col] = [str(r[col]) for r in rows if r[col] is not None]

    elif module == "cip":
        for col, tbl in [
            ("Result", "CIPCycles"), ("RecipeName", "CIPCycles"),
            ("EquipmentType", "CIPCycles"), ("EquipmentName", "CIPCycles"),
            ("OperatorID", "CIPCycles"),
            ("StepName", "CIPStepDetails"),
        ]:
            rows, _ = execute_dashboard_query(f"SELECT DISTINCT [{col}] FROM dbo.[{tbl}] ORDER BY [{col}]")
            opts[col] = [str(r[col]) for r in rows if r[col] is not None]

    return opts


# ═══════════════════════════════════════════════════════════════════════
#  SQL filter builder — safe parameterized WHERE clauses
# ═══════════════════════════════════════════════════════════════════════

def _build_where(filters: dict[str, Any], table_alias: str = "",
                 date_col: str = "", extra_conditions: list[str] | None = None) -> tuple[str, list]:
    """Build a WHERE clause from filters. Returns (clause_str, params_list).

    Supports:
      - from_date / to_date  → date range on date_col
      - Any column name      → single value or comma-separated multi-value
    """
    conditions = list(extra_conditions or [])
    params = []
    prefix = f"{table_alias}." if table_alias else ""

    from_date = filters.get("from_date")
    to_date = filters.get("to_date")

    if from_date and date_col:
        conditions.append(f"{prefix}[{date_col}] >= ?")
        params.append(from_date)
    if to_date and date_col:
        conditions.append(f"{prefix}[{date_col}] <= ?")
        params.append(to_date)

    # Column-value filters
    skip_keys = {"from_date", "to_date", "module"}
    for key, val in filters.items():
        if key in skip_keys or not val:
            continue
        # Multi-value: "Released,Pending" → IN clause
        values = [v.strip() for v in val.split(",") if v.strip()]
        if len(values) == 1:
            conditions.append(f"{prefix}[{key}] = ?")
            params.append(values[0])
        elif len(values) > 1:
            placeholders = ",".join(["?"] * len(values))
            conditions.append(f"{prefix}[{key}] IN ({placeholders})")
            params.extend(values)

    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    return where, params


def _query_with_filters(sql_template: str, params: list) -> tuple[list[dict], str | None]:
    """Execute parameterized query."""
    from api.database import get_connection, release_connection
    from decimal import Decimal
    import pyodbc

    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(sql_template, params)
        columns = [col[0] for col in cursor.description]
        rows = []
        for row in cursor.fetchall():
            rows.append({col: (val.isoformat() if hasattr(val, "isoformat")
                               else float(val) if isinstance(val, Decimal)
                               else val)
                         for col, val in zip(columns, row)})
        return rows, None
    except Exception as e:
        return [], str(e)
    finally:
        if conn:
            release_connection(conn)


# ═══════════════════════════════════════════════════════════════════════
#  BATCH DASHBOARD
# ═══════════════════════════════════════════════════════════════════════

def get_batch_dashboard(filters: dict[str, Any] | None = None) -> DashboardResponse:
    f = filters or {}
    kpis = []
    charts = []

    # Build base WHERE for PharmaBatches
    pb_where, pb_params = _build_where(
        {k: v for k, v in f.items() if k not in ("StepName",)},
        date_col="ManufactureDate"
    )
    # Build WHERE for BatchProcessSteps (join with PB filters)
    step_filters = {k: v for k, v in f.items() if k in ("StepName", "from_date", "to_date")}
    bps_where, bps_params = _build_where(step_filters, date_col="StartTime")

    # Also need a combined WHERE for joins
    join_conditions = []
    join_params = []
    if f.get("from_date"):
        join_conditions.append("pb.ManufactureDate >= ?")
        join_params.append(f["from_date"])
    if f.get("to_date"):
        join_conditions.append("pb.ManufactureDate <= ?")
        join_params.append(f["to_date"])
    for key in ("BatchStatus", "QCStatus", "ProductName", "DrugClass", "DosageForm", "Manufacturer", "ManufacturerCountry"):
        if f.get(key):
            vals = [v.strip() for v in f[key].split(",") if v.strip()]
            if len(vals) == 1:
                join_conditions.append(f"pb.[{key}] = ?")
                join_params.append(vals[0])
            elif len(vals) > 1:
                join_conditions.append(f"pb.[{key}] IN ({','.join(['?']*len(vals))})")
                join_params.extend(vals)
    if f.get("StepName"):
        vals = [v.strip() for v in f["StepName"].split(",") if v.strip()]
        if len(vals) == 1:
            join_conditions.append("bps.StepName = ?")
            join_params.append(vals[0])
        elif len(vals) > 1:
            join_conditions.append(f"bps.StepName IN ({','.join(['?']*len(vals))})")
            join_params.extend(vals)
    join_where = " WHERE " + " AND ".join(join_conditions) if join_conditions else ""

    # ── KPIs ──
    rows, _ = _query_with_filters(f"SELECT COUNT(*) AS cnt FROM dbo.PharmaBatches{pb_where}", pb_params)
    total = rows[0]["cnt"] if rows else 0
    kpis.append(DashboardKPI(label="Total Batches", value=f"{total:,}"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(SUM(CASE WHEN BatchStatus='Released' THEN 1 ELSE 0 END)*100.0/NULLIF(COUNT(*),0) AS DECIMAL(5,1)) AS pct FROM dbo.PharmaBatches{pb_where}",
        pb_params
    )
    pct = rows[0]["pct"] if rows and rows[0]["pct"] else 0
    kpis.append(DashboardKPI(label="Release Rate", value=f"{pct}%", trend="up"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(SUM(CASE WHEN QCStatus='Passed' THEN 1 ELSE 0 END)*100.0/NULLIF(COUNT(*),0) AS DECIMAL(5,1)) AS pct FROM dbo.PharmaBatches{pb_where}",
        pb_params
    )
    pct = rows[0]["pct"] if rows and rows[0]["pct"] else 0
    kpis.append(DashboardKPI(label="QC Pass Rate", value=f"{pct}%", trend="up"))

    rows, _ = _query_with_filters(
        f"SELECT COUNT(*) AS cnt FROM dbo.PharmaBatches{pb_where}{' AND ' if pb_where else ' WHERE '}RecallFlag=1",
        pb_params
    )
    kpis.append(DashboardKPI(label="Active Recalls", value=str(rows[0]["cnt"] if rows else 0), trend="down"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(AVG(bps.YieldPercent) AS DECIMAL(5,2)) AS avg_yield FROM dbo.BatchProcessSteps bps INNER JOIN dbo.PharmaBatches pb ON pb.BatchID=bps.BatchID{join_where}{' AND ' if join_where else ' WHERE '}bps.YieldPercent IS NOT NULL",
        join_params
    )
    avg_y = rows[0]["avg_yield"] if rows and rows[0]["avg_yield"] else 0
    kpis.append(DashboardKPI(label="Avg Process Yield", value=f"{avg_y}%"))

    # KPI: Deviation Rate
    rows, _ = _query_with_filters(
        f"SELECT CAST(SUM(CASE WHEN bps.Deviation=1 THEN 1 ELSE 0 END)*100.0/NULLIF(COUNT(*),0) AS DECIMAL(5,2)) AS pct FROM dbo.BatchProcessSteps bps INNER JOIN dbo.PharmaBatches pb ON pb.BatchID=bps.BatchID{join_where}",
        join_params
    )
    dev_pct = rows[0]["pct"] if rows and rows[0]["pct"] else 0
    kpis.append(DashboardKPI(label="Deviation Rate", value=f"{dev_pct}%", trend="down"))

    # ── Chart 1: Batch Status Distribution ──
    rows, _ = _query_with_filters(
        f"SELECT BatchStatus, COUNT(*) AS Count FROM dbo.PharmaBatches{pb_where} GROUP BY BatchStatus ORDER BY Count DESC",
        pb_params
    )
    if rows:
        status_colors = {"Released": "#91cc75", "QC Hold": "#fac858", "Recalled": "#ee6666", "Pending": "#73c0de"}
        opt = _base_option("Batch Status Distribution")
        opt["series"] = [{"type": "pie", "radius": ["40%", "70%"],
            "data": [{"name": r["BatchStatus"], "value": r["Count"],
                      "itemStyle": {"color": status_colors.get(r["BatchStatus"], _COLORS[0])}} for r in rows],
            "label": {"color": "#e6edf3", "fontSize": 12, "formatter": "{b}: {c} ({d}%)"},
            "emphasis": {"itemStyle": {"shadowBlur": 10}},
            "itemStyle": {"borderRadius": 6, "borderColor": "#1c2333", "borderWidth": 2}}]
        opt["tooltip"] = {"trigger": "item", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        opt["legend"] = {"orient": "vertical", "right": 10, "top": "middle", "textStyle": {"color": "#8b949e"}}
        charts.append(DashboardChart(chart_type="doughnut", title="Batch Status Distribution", option=opt))

    # ── Chart 2: Monthly Production Trend ──
    rows, _ = _query_with_filters(
        f"SELECT FORMAT(ManufactureDate, 'yyyy-MM') AS Month, COUNT(*) AS Batches, "
        f"SUM(CASE WHEN BatchStatus='Released' THEN 1 ELSE 0 END) AS Released, "
        f"SUM(CASE WHEN QCStatus='Failed' THEN 1 ELSE 0 END) AS Failed "
        f"FROM dbo.PharmaBatches{pb_where} GROUP BY FORMAT(ManufactureDate, 'yyyy-MM') ORDER BY Month",
        pb_params
    )
    if rows:
        opt = _base_option("Monthly Batch Production")
        opt["xAxis"] = {"type": "category", "data": [r["Month"] for r in rows],
                        "axisLabel": {"color": "#8b949e", "rotate": 45}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = {"type": "value", "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}}
        opt["series"] = [
            {"type": "bar", "name": "Total", "data": [r["Batches"] for r in rows],
             "itemStyle": {"color": "#5470c6", "borderRadius": [3,3,0,0]}},
            {"type": "line", "name": "Released", "data": [r["Released"] for r in rows],
             "smooth": True, "symbol": "circle", "symbolSize": 5, "lineStyle": {"width": 2}, "itemStyle": {"color": "#91cc75"}},
            {"type": "line", "name": "QC Failed", "data": [r["Failed"] for r in rows],
             "smooth": True, "symbol": "diamond", "symbolSize": 5, "lineStyle": {"width": 2, "type": "dashed"}, "itemStyle": {"color": "#ee6666"}},
        ]
        opt["legend"] = {"data": ["Total", "Released", "QC Failed"], "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 50, "right": 20, "bottom": 60, "top": 60}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        opt["dataZoom"] = [{"type": "inside"}, {"type": "slider", "height": 20, "bottom": 5, "borderColor": "#30363d",
                           "backgroundColor": "#161b22", "fillerColor": "rgba(47,129,247,0.15)", "handleStyle": {"color": "#2f81f7"}}]
        charts.append(DashboardChart(chart_type="bar_line", title="Monthly Batch Production", option=opt))

    # ── Chart 3: Top Products ──
    rows, _ = _query_with_filters(
        f"SELECT TOP 10 ProductName, COUNT(*) AS Batches, "
        f"CAST(AVG(CASE WHEN QCStatus='Passed' THEN 100.0 ELSE 0 END) AS DECIMAL(5,1)) AS PassRate "
        f"FROM dbo.PharmaBatches{pb_where} GROUP BY ProductName ORDER BY Batches DESC",
        pb_params
    )
    if rows:
        opt = _base_option("Top 10 Products")
        names = [r["ProductName"] for r in rows][::-1]
        opt["yAxis"] = {"type": "category", "data": names,
                        "axisLabel": {"color": "#8b949e", "width": 140, "overflow": "truncate"}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["xAxis"] = [
            {"type": "value", "name": "Batches", "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}},
            {"type": "value", "name": "QC Pass %", "min": 0, "max": 100, "axisLabel": {"color": "#8b949e"}, "splitLine": {"show": False}},
        ]
        opt["series"] = [
            {"type": "bar", "name": "Batches", "data": [r["Batches"] for r in rows][::-1],
             "itemStyle": {"borderRadius": [0,3,3,0], "color": "#5470c6"}},
            {"type": "line", "name": "QC Pass %", "xAxisIndex": 1, "data": [float(r["PassRate"]) for r in rows][::-1],
             "symbol": "circle", "symbolSize": 6, "itemStyle": {"color": "#91cc75"}, "lineStyle": {"width": 2}},
        ]
        opt["legend"] = {"data": ["Batches", "QC Pass %"], "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 150, "right": 60, "bottom": 30, "top": 55}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="horizontal_bar", title="Top 10 Products", option=opt))

    # ── Chart 4: Yield by Process Step ──
    rows, _ = _query_with_filters(
        f"SELECT bps.StepName, "
        f"CAST(AVG(bps.YieldPercent) AS DECIMAL(5,2)) AS AvgYield, "
        f"CAST(MIN(bps.YieldPercent) AS DECIMAL(5,2)) AS MinYield, "
        f"CAST(MAX(bps.YieldPercent) AS DECIMAL(5,2)) AS MaxYield, "
        f"COUNT(*) AS StepCount "
        f"FROM dbo.BatchProcessSteps bps INNER JOIN dbo.PharmaBatches pb ON pb.BatchID=bps.BatchID"
        f"{join_where}{' AND ' if join_where else ' WHERE '}bps.YieldPercent IS NOT NULL "
        f"GROUP BY bps.StepName ORDER BY AvgYield",
        join_params
    )
    if rows:
        opt = _base_option("Process Yield by Step")
        opt["xAxis"] = {"type": "category", "data": [r["StepName"] for r in rows],
                        "axisLabel": {"color": "#8b949e", "rotate": 30}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = {"type": "value", "min": 80, "max": 100, "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}}
        opt["series"] = [
            {"type": "bar", "name": "Avg Yield %", "data": [float(r["AvgYield"]) for r in rows],
             "itemStyle": {"borderRadius": [3,3,0,0], "color": "#5470c6"}},
            {"type": "line", "name": "Min Yield %", "data": [float(r["MinYield"]) for r in rows],
             "lineStyle": {"type": "dashed", "width": 1.5}, "symbol": "triangle", "symbolSize": 6, "itemStyle": {"color": "#ee6666"}},
            {"type": "line", "name": "Max Yield %", "data": [float(r["MaxYield"]) for r in rows],
             "lineStyle": {"type": "dashed", "width": 1.5}, "symbol": "triangle", "symbolSize": 6, "itemStyle": {"color": "#91cc75"}},
        ]
        opt["legend"] = {"data": ["Avg Yield %", "Min Yield %", "Max Yield %"], "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 50, "right": 20, "bottom": 60, "top": 55}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="bar", title="Process Yield by Step", option=opt))

    # ── Chart 5: Manufacturer Comparison ──
    rows, _ = _query_with_filters(
        f"SELECT TOP 8 Manufacturer, COUNT(*) AS Batches, "
        f"CAST(SUM(CASE WHEN RecallFlag=1 THEN 1 ELSE 0 END)*100.0/NULLIF(COUNT(*),0) AS DECIMAL(5,1)) AS RecallRate, "
        f"CAST(SUM(CASE WHEN QCStatus='Passed' THEN 1 ELSE 0 END)*100.0/NULLIF(COUNT(*),0) AS DECIMAL(5,1)) AS QCPassRate "
        f"FROM dbo.PharmaBatches{pb_where} GROUP BY Manufacturer ORDER BY Batches DESC",
        pb_params
    )
    if rows:
        opt = _base_option("Manufacturer Performance")
        opt["radar"] = {
            "indicator": [{"name": r["Manufacturer"][:20], "max": max(r["Batches"] for r in rows) * 1.2} for r in rows],
            "axisName": {"color": "#8b949e", "fontSize": 10},
            "splitLine": {"lineStyle": {"color": "#21262d"}},
            "splitArea": {"areaStyle": {"color": ["rgba(255,255,255,0.02)", "rgba(255,255,255,0.04)"]}},
            "axisLine": {"lineStyle": {"color": "#30363d"}},
        }
        opt["series"] = [{"type": "radar", "data": [
            {"value": [r["Batches"] for r in rows], "name": "Batch Count", "areaStyle": {"opacity": 0.15}},
        ]}]
        opt["legend"] = {"data": ["Batch Count"], "textStyle": {"color": "#8b949e"}, "bottom": 5}
        charts.append(DashboardChart(chart_type="radar", title="Manufacturer Performance", option=opt))

    # ── Chart 6: Drug Class × Status Heatmap ──
    rows, _ = _query_with_filters(
        f"SELECT DrugClass, BatchStatus, COUNT(*) AS Count "
        f"FROM dbo.PharmaBatches{pb_where} GROUP BY DrugClass, BatchStatus ORDER BY DrugClass, BatchStatus",
        pb_params
    )
    if rows:
        x_cats = sorted(set(r["DrugClass"] for r in rows))
        y_cats = sorted(set(r["BatchStatus"] for r in rows))
        data = []
        vals = []
        for r in rows:
            xi = x_cats.index(r["DrugClass"])
            yi = y_cats.index(r["BatchStatus"])
            data.append([xi, yi, r["Count"]])
            vals.append(r["Count"])
        opt = _base_option("Drug Class vs Status")
        opt["xAxis"] = {"type": "category", "data": x_cats, "splitArea": {"show": True},
                        "axisLabel": {"color": "#8b949e", "rotate": 35, "fontSize": 10}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = {"type": "category", "data": y_cats, "splitArea": {"show": True},
                        "axisLabel": {"color": "#8b949e"}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["visualMap"] = {"min": min(vals) if vals else 0, "max": max(vals) if vals else 1,
                            "calculable": True, "orient": "horizontal", "left": "center", "bottom": 5,
                            "inRange": {"color": ["#161b22", "#2f81f7", "#91cc75", "#fac858", "#ee6666"]},
                            "textStyle": {"color": "#8b949e"}}
        opt["series"] = [{"type": "heatmap", "data": data,
                          "label": {"show": len(data) < 60, "color": "#e6edf3", "fontSize": 11},
                          "emphasis": {"itemStyle": {"shadowBlur": 10}}}]
        opt["grid"] = {"left": 80, "right": 30, "bottom": 70, "top": 40}
        opt["tooltip"] = {"backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="heatmap", title="Drug Class vs Status", option=opt))

    return DashboardResponse(kpis=kpis, charts=charts)


# ═══════════════════════════════════════════════════════════════════════
#  MES DASHBOARD
# ═══════════════════════════════════════════════════════════════════════

def get_mes_dashboard(filters: dict[str, Any] | None = None) -> DashboardResponse:
    f = filters or {}
    kpis = []
    charts = []

    # Separate filters per table
    order_keys = {"Status", "ProductionLine", "Area", "Priority", "ProductName", "ScheduledBy"}
    equip_keys = {"EquipmentType", "State"}
    dt_keys = {"ReasonCategory", "Category", "Impact"}

    order_f = {k: v for k, v in f.items() if k in order_keys or k in ("from_date", "to_date")}
    equip_f = {k: v for k, v in f.items() if k in equip_keys or k in ("from_date", "to_date")}
    dt_f = {k: v for k, v in f.items() if k in dt_keys or k in ("from_date", "to_date")}

    # Also pass ProductionLine to equipment and downtime tables
    if f.get("ProductionLine"):
        equip_f["ProductionLine"] = f["ProductionLine"]
        dt_f["ProductionLine"] = f["ProductionLine"]

    order_where, order_params = _build_where(order_f, date_col="PlannedStartDate")
    equip_where, equip_params = _build_where(equip_f, date_col="StartTime")
    dt_where, dt_params = _build_where(dt_f, date_col="StartTime")

    # ── KPIs ──
    rows, _ = _query_with_filters(f"SELECT COUNT(*) AS cnt FROM dbo.MESProductionOrders{order_where}", order_params)
    kpis.append(DashboardKPI(label="Total Work Orders", value=f"{rows[0]['cnt']:,}" if rows else "0"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(SUM(CASE WHEN Status='Completed' THEN 1 ELSE 0 END)*100.0/NULLIF(COUNT(*),0) AS DECIMAL(5,1)) AS pct FROM dbo.MESProductionOrders{order_where}",
        order_params
    )
    kpis.append(DashboardKPI(label="Completion Rate", value=f"{rows[0]['pct'] or 0}%", trend="up"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(AVG(OEE_Overall) AS DECIMAL(5,1)) AS avg_oee FROM dbo.MESProductionOrders{order_where}{' AND ' if order_where else ' WHERE '}OEE_Overall IS NOT NULL",
        order_params
    )
    kpis.append(DashboardKPI(label="Avg OEE", value=f"{rows[0]['avg_oee'] or 0}%"))

    rows, _ = _query_with_filters(f"SELECT SUM(DurationMinutes)/60 AS hours FROM dbo.MESDowntimeEvents{dt_where}", dt_params)
    kpis.append(DashboardKPI(label="Total Downtime", value=f"{rows[0]['hours'] or 0:,}h", trend="down"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(SUM(CASE WHEN Category='Unplanned' THEN DurationMinutes ELSE 0 END)*100.0/NULLIF(SUM(DurationMinutes),0) AS DECIMAL(5,1)) AS pct FROM dbo.MESDowntimeEvents{dt_where}",
        dt_params
    )
    kpis.append(DashboardKPI(label="Unplanned %", value=f"{rows[0]['pct'] or 0}%", trend="down"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(SUM(RejectQuantity)*100.0/NULLIF(SUM(ActualQuantity),0) AS DECIMAL(5,2)) AS pct FROM dbo.MESProductionOrders{order_where}{' AND ' if order_where else ' WHERE '}ActualQuantity IS NOT NULL",
        order_params
    )
    kpis.append(DashboardKPI(label="Reject Rate", value=f"{rows[0]['pct'] or 0}%", trend="down"))

    # ── Chart 1: OEE Gauge ──
    rows, _ = _query_with_filters(
        f"SELECT CAST(AVG(OEE_Availability) AS DECIMAL(5,1)) AS A, CAST(AVG(OEE_Performance) AS DECIMAL(5,1)) AS P, "
        f"CAST(AVG(OEE_Quality) AS DECIMAL(5,1)) AS Q, CAST(AVG(OEE_Overall) AS DECIMAL(5,1)) AS O "
        f"FROM dbo.MESProductionOrders{order_where}{' AND ' if order_where else ' WHERE '}OEE_Overall IS NOT NULL",
        order_params
    )
    if rows and rows[0]["O"]:
        r = rows[0]
        opt = _base_option("OEE Breakdown")
        opt["series"] = [
            {"type": "gauge", "startAngle": 210, "endAngle": -30, "min": 0, "max": 100, "center": ["50%", "55%"],
             "detail": {"valueAnimation": True, "color": "#e6edf3", "fontSize": 30, "formatter": "{value}%", "offsetCenter": [0, "70%"]},
             "data": [{"value": float(r["O"]), "name": "OEE"}],
             "axisLine": {"lineStyle": {"width": 22, "color": [[0.5, "#ee6666"], [0.75, "#fac858"], [1, "#91cc75"]]}},
             "axisTick": {"lineStyle": {"color": "#8b949e"}}, "axisLabel": {"color": "#8b949e", "distance": 28},
             "splitLine": {"lineStyle": {"color": "#8b949e"}}, "pointer": {"itemStyle": {"color": "#e6edf3"}},
             "title": {"color": "#8b949e", "offsetCenter": [0, "90%"], "fontSize": 12}},
        ]
        # Add mini indicators for A, P, Q
        opt["graphic"] = [
            {"type": "text", "left": "10%", "bottom": 10, "style": {"text": f"A: {r['A']}%", "fill": "#73c0de", "fontSize": 13, "fontWeight": "bold"}},
            {"type": "text", "left": "40%", "bottom": 10, "style": {"text": f"P: {r['P']}%", "fill": "#fac858", "fontSize": 13, "fontWeight": "bold"}},
            {"type": "text", "left": "70%", "bottom": 10, "style": {"text": f"Q: {r['Q']}%", "fill": "#91cc75", "fontSize": 13, "fontWeight": "bold"}},
        ]
        charts.append(DashboardChart(chart_type="gauge", title="OEE Breakdown", option=opt))

    # ── Chart 2: Orders by Status ──
    rows, _ = _query_with_filters(
        f"SELECT Status, COUNT(*) AS Count FROM dbo.MESProductionOrders{order_where} GROUP BY Status ORDER BY Count DESC",
        order_params
    )
    if rows:
        sc = {"Completed": "#91cc75", "In Progress": "#5470c6", "On Hold": "#fac858", "Scheduled": "#73c0de", "Cancelled": "#ee6666"}
        opt = _base_option("Production Order Status")
        opt["series"] = [{"type": "pie", "radius": ["40%", "70%"],
            "data": [{"name": r["Status"], "value": r["Count"], "itemStyle": {"color": sc.get(r["Status"], _COLORS[0])}} for r in rows],
            "label": {"color": "#e6edf3", "formatter": "{b}: {c} ({d}%)"}, "itemStyle": {"borderRadius": 6, "borderColor": "#1c2333", "borderWidth": 2}}]
        opt["legend"] = {"orient": "vertical", "right": 10, "top": "middle", "textStyle": {"color": "#8b949e"}}
        opt["tooltip"] = {"trigger": "item", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="doughnut", title="Production Order Status", option=opt))

    # ── Chart 3: Downtime Pareto ──
    rows, _ = _query_with_filters(
        f"SELECT ReasonCategory, SUM(DurationMinutes) AS TotalMinutes, COUNT(*) AS Events "
        f"FROM dbo.MESDowntimeEvents{dt_where} GROUP BY ReasonCategory ORDER BY TotalMinutes DESC",
        dt_params
    )
    if rows:
        total_min = sum(r["TotalMinutes"] for r in rows)
        cumulative = []
        running = 0
        for r in rows:
            running += r["TotalMinutes"]
            cumulative.append(round(running * 100 / total_min, 1) if total_min else 0)

        opt = _base_option("Downtime Pareto Analysis")
        opt["xAxis"] = {"type": "category", "data": [r["ReasonCategory"] for r in rows],
                        "axisLabel": {"color": "#8b949e", "rotate": 25}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = [
            {"type": "value", "name": "Hours", "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}},
            {"type": "value", "name": "Cumulative %", "min": 0, "max": 100, "axisLabel": {"color": "#8b949e"}, "splitLine": {"show": False}},
        ]
        opt["series"] = [
            {"type": "bar", "name": "Downtime (hrs)", "data": [round(r["TotalMinutes"]/60, 1) for r in rows],
             "itemStyle": {"borderRadius": [3,3,0,0], "color": "#ee6666"}},
            {"type": "line", "name": "Cumulative %", "yAxisIndex": 1, "data": cumulative,
             "smooth": True, "symbol": "circle", "symbolSize": 6, "lineStyle": {"width": 2.5}, "itemStyle": {"color": "#fac858"}},
        ]
        opt["legend"] = {"data": ["Downtime (hrs)", "Cumulative %"], "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 60, "right": 60, "bottom": 55, "top": 60}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="bar", title="Downtime Pareto", option=opt))

    # ── Chart 4: Equipment State Distribution ──
    rows, _ = _query_with_filters(
        f"SELECT State, CAST(SUM(DurationMinutes)/60.0 AS DECIMAL(10,1)) AS Hours "
        f"FROM dbo.MESEquipmentLogs{equip_where} GROUP BY State ORDER BY Hours DESC",
        equip_params
    )
    if rows:
        state_colors = {"Running": "#91cc75", "Idle": "#73c0de", "Maintenance": "#fac858",
                        "Changeover": "#5470c6", "Cleaning": "#a371f7", "Breakdown": "#ee6666"}
        opt = _base_option("Equipment State Distribution (Hours)")
        opt["series"] = [{"type": "pie", "radius": [20, "65%"], "roseType": "area",
            "data": [{"name": r["State"], "value": float(r["Hours"]),
                      "itemStyle": {"color": state_colors.get(r["State"], _COLORS[0])}} for r in rows],
            "label": {"color": "#e6edf3", "formatter": "{b}\n{d}%"}, "itemStyle": {"borderRadius": 6, "borderColor": "#1c2333", "borderWidth": 2}}]
        opt["legend"] = {"orient": "vertical", "right": 10, "top": "middle", "textStyle": {"color": "#8b949e"}}
        opt["tooltip"] = {"trigger": "item", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"},
                          "formatter": "{b}: {c} hrs ({d}%)"}
        charts.append(DashboardChart(chart_type="nightingale", title="Equipment States", option=opt))

    # ── Chart 5: OEE by Production Line ──
    rows, _ = _query_with_filters(
        f"SELECT ProductionLine, "
        f"CAST(AVG(OEE_Availability) AS DECIMAL(5,1)) AS Availability, "
        f"CAST(AVG(OEE_Performance) AS DECIMAL(5,1)) AS Performance, "
        f"CAST(AVG(OEE_Quality) AS DECIMAL(5,1)) AS Quality, "
        f"CAST(AVG(OEE_Overall) AS DECIMAL(5,1)) AS OEE "
        f"FROM dbo.MESProductionOrders{order_where}{' AND ' if order_where else ' WHERE '}OEE_Overall IS NOT NULL "
        f"GROUP BY ProductionLine ORDER BY ProductionLine",
        order_params
    )
    if rows:
        opt = _base_option("OEE by Production Line")
        opt["xAxis"] = {"type": "category", "data": [r["ProductionLine"] for r in rows],
                        "axisLabel": {"color": "#8b949e"}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = {"type": "value", "min": 50, "max": 100, "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}}
        opt["series"] = [
            {"type": "bar", "name": "Availability", "data": [float(r["Availability"] or 0) for r in rows], "stack": "oee", "itemStyle": {"color": "#73c0de"}},
            {"type": "bar", "name": "Performance", "data": [float(r["Performance"] or 0) for r in rows], "stack": "oee2", "itemStyle": {"color": "#fac858"}},
            {"type": "bar", "name": "Quality", "data": [float(r["Quality"] or 0) for r in rows], "stack": "oee3", "itemStyle": {"color": "#91cc75"}},
            {"type": "line", "name": "OEE", "data": [float(r["OEE"] or 0) for r in rows],
             "symbol": "circle", "symbolSize": 8, "lineStyle": {"width": 3}, "itemStyle": {"color": "#ee6666"}},
        ]
        opt["legend"] = {"data": ["Availability", "Performance", "Quality", "OEE"], "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 50, "right": 20, "bottom": 30, "top": 60}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="stacked_bar", title="OEE by Line", option=opt))

    # ── Chart 6: Downtime Impact Breakdown ──
    rows, _ = _query_with_filters(
        f"SELECT Impact, Category, COUNT(*) AS Events, SUM(DurationMinutes) AS Minutes "
        f"FROM dbo.MESDowntimeEvents{dt_where} GROUP BY Impact, Category ORDER BY Impact, Category",
        dt_params
    )
    if rows:
        impacts = sorted(set(r["Impact"] for r in rows))
        categories = sorted(set(r["Category"] for r in rows))
        data_map = {(r["Impact"], r["Category"]): r["Events"] for r in rows}
        opt = _base_option("Downtime: Impact vs Category")
        opt["xAxis"] = {"type": "category", "data": impacts, "axisLabel": {"color": "#8b949e"}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = {"type": "value", "name": "Events", "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}}
        cat_colors = {"Planned": "#73c0de", "Unplanned": "#ee6666"}
        opt["series"] = [
            {"type": "bar", "name": cat, "stack": "total",
             "data": [data_map.get((imp, cat), 0) for imp in impacts],
             "itemStyle": {"color": cat_colors.get(cat, _COLORS[0]), "borderRadius": [3,3,0,0]}}
            for cat in categories
        ]
        opt["legend"] = {"data": categories, "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 50, "right": 20, "bottom": 30, "top": 55}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="stacked_bar", title="Downtime Impact", option=opt))

    return DashboardResponse(kpis=kpis, charts=charts)


# ═══════════════════════════════════════════════════════════════════════
#  CIP DASHBOARD
# ═══════════════════════════════════════════════════════════════════════

def get_cip_dashboard(filters: dict[str, Any] | None = None) -> DashboardResponse:
    f = filters or {}
    kpis = []
    charts = []

    cycle_keys = {"Result", "RecipeName", "EquipmentType", "EquipmentName", "OperatorID"}
    step_keys = {"StepName"}

    cycle_f = {k: v for k, v in f.items() if k in cycle_keys or k in ("from_date", "to_date")}
    step_f = {k: v for k, v in f.items() if k in step_keys or k in ("from_date", "to_date")}

    cc_where, cc_params = _build_where(cycle_f, date_col="StartTime")
    # Join filters for step queries
    join_conds = []
    join_params = []
    if f.get("from_date"):
        join_conds.append("cc.StartTime >= ?"); join_params.append(f["from_date"])
    if f.get("to_date"):
        join_conds.append("cc.StartTime <= ?"); join_params.append(f["to_date"])
    for key in cycle_keys:
        if f.get(key):
            vals = [v.strip() for v in f[key].split(",") if v.strip()]
            if len(vals) == 1:
                join_conds.append(f"cc.[{key}] = ?"); join_params.append(vals[0])
            elif len(vals) > 1:
                join_conds.append(f"cc.[{key}] IN ({','.join(['?']*len(vals))})"); join_params.extend(vals)
    if f.get("StepName"):
        vals = [v.strip() for v in f["StepName"].split(",") if v.strip()]
        if len(vals) == 1:
            join_conds.append("cs.StepName = ?"); join_params.append(vals[0])
        elif len(vals) > 1:
            join_conds.append(f"cs.StepName IN ({','.join(['?']*len(vals))})"); join_params.extend(vals)
    join_where = " WHERE " + " AND ".join(join_conds) if join_conds else ""

    # ── KPIs ──
    rows, _ = _query_with_filters(f"SELECT COUNT(*) AS cnt FROM dbo.CIPCycles{cc_where}", cc_params)
    kpis.append(DashboardKPI(label="Total CIP Cycles", value=f"{rows[0]['cnt']:,}" if rows else "0"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(SUM(CASE WHEN Result='Pass' THEN 1 ELSE 0 END)*100.0/NULLIF(COUNT(*),0) AS DECIMAL(5,1)) AS pct FROM dbo.CIPCycles{cc_where}",
        cc_params
    )
    kpis.append(DashboardKPI(label="Pass Rate", value=f"{rows[0]['pct'] or 0}%", trend="up"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(AVG(TotalDurationMinutes) AS INT) AS avg_dur FROM dbo.CIPCycles{cc_where}", cc_params
    )
    kpis.append(DashboardKPI(label="Avg Duration", value=f"{rows[0]['avg_dur'] or 0} min"))

    rows, _ = _query_with_filters(
        f"SELECT COUNT(*) AS cnt FROM dbo.CIPCycles{cc_where}{' AND ' if cc_where else ' WHERE '}Result='Fail'",
        cc_params
    )
    kpis.append(DashboardKPI(label="Failed Cycles", value=str(rows[0]["cnt"] if rows else 0), trend="down"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(AVG(FinalConductivity) AS DECIMAL(5,2)) AS v FROM dbo.CIPCycles{cc_where}{' AND ' if cc_where else ' WHERE '}Result='Pass'",
        cc_params
    )
    kpis.append(DashboardKPI(label="Avg Conductivity", value=f"{rows[0]['v'] or 0} uS/cm"))

    rows, _ = _query_with_filters(
        f"SELECT CAST(AVG(FinalTOC) AS DECIMAL(5,1)) AS v FROM dbo.CIPCycles{cc_where}{' AND ' if cc_where else ' WHERE '}Result='Pass'",
        cc_params
    )
    kpis.append(DashboardKPI(label="Avg TOC", value=f"{rows[0]['v'] or 0} ppb"))

    # ── Chart 1: Pass/Fail ──
    rows, _ = _query_with_filters(
        f"SELECT Result, COUNT(*) AS Count FROM dbo.CIPCycles{cc_where} GROUP BY Result",
        cc_params
    )
    if rows:
        pf_c = {"Pass": "#91cc75", "Fail": "#ee6666"}
        opt = _base_option("CIP Cycle Results")
        opt["series"] = [{"type": "pie", "radius": ["45%", "70%"],
            "data": [{"name": r["Result"], "value": r["Count"], "itemStyle": {"color": pf_c.get(r["Result"])}} for r in rows],
            "label": {"color": "#e6edf3", "fontSize": 14, "formatter": "{b}\n{c} ({d}%)"},
            "itemStyle": {"borderRadius": 6, "borderColor": "#1c2333", "borderWidth": 2}}]
        opt["legend"] = {"orient": "vertical", "right": 10, "top": "middle", "textStyle": {"color": "#8b949e"}}
        opt["tooltip"] = {"trigger": "item", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="doughnut", title="CIP Results", option=opt))

    # ── Chart 2: Duration by Recipe ──
    rows, _ = _query_with_filters(
        f"SELECT RecipeName, CAST(AVG(TotalDurationMinutes) AS INT) AS AvgDur, "
        f"CAST(MIN(TotalDurationMinutes) AS INT) AS MinDur, CAST(MAX(TotalDurationMinutes) AS INT) AS MaxDur, "
        f"COUNT(*) AS Cycles FROM dbo.CIPCycles{cc_where} GROUP BY RecipeName ORDER BY AvgDur DESC",
        cc_params
    )
    if rows:
        opt = _base_option("CIP Duration by Recipe")
        opt["xAxis"] = {"type": "category", "data": [r["RecipeName"] for r in rows],
                        "axisLabel": {"color": "#8b949e", "rotate": 15}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = {"type": "value", "name": "Minutes", "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}}
        opt["series"] = [
            {"type": "bar", "name": "Avg Duration", "data": [r["AvgDur"] for r in rows], "itemStyle": {"borderRadius": [3,3,0,0], "color": "#5470c6"}},
            {"type": "scatter", "name": "Min", "data": [r["MinDur"] for r in rows], "symbolSize": 8, "itemStyle": {"color": "#91cc75"}},
            {"type": "scatter", "name": "Max", "data": [r["MaxDur"] for r in rows], "symbolSize": 8, "itemStyle": {"color": "#ee6666"}},
        ]
        opt["legend"] = {"data": ["Avg Duration", "Min", "Max"], "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 55, "right": 20, "bottom": 45, "top": 55}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="bar", title="Duration by Recipe", option=opt))

    # ── Chart 3: Equipment Cleaning Frequency ──
    rows, _ = _query_with_filters(
        f"SELECT TOP 12 EquipmentName, COUNT(*) AS Cycles, "
        f"SUM(CASE WHEN Result='Fail' THEN 1 ELSE 0 END) AS Failures "
        f"FROM dbo.CIPCycles{cc_where} GROUP BY EquipmentName ORDER BY Cycles DESC",
        cc_params
    )
    if rows:
        opt = _base_option("Equipment CIP Frequency")
        names = [r["EquipmentName"] for r in rows][::-1]
        opt["yAxis"] = {"type": "category", "data": names,
                        "axisLabel": {"color": "#8b949e"}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["xAxis"] = {"type": "value", "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}}
        opt["series"] = [
            {"type": "bar", "name": "Pass", "stack": "total",
             "data": [r["Cycles"] - r["Failures"] for r in rows][::-1], "itemStyle": {"color": "#91cc75", "borderRadius": [0,0,0,0]}},
            {"type": "bar", "name": "Fail", "stack": "total",
             "data": [r["Failures"] for r in rows][::-1], "itemStyle": {"color": "#ee6666", "borderRadius": [0,3,3,0]}},
        ]
        opt["legend"] = {"data": ["Pass", "Fail"], "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 150, "right": 30, "bottom": 30, "top": 55}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="stacked_bar", title="Equipment CIP Frequency", option=opt))

    # ── Chart 4: Monthly Trend ──
    rows, _ = _query_with_filters(
        f"SELECT FORMAT(StartTime, 'yyyy-MM') AS Month, "
        f"SUM(CASE WHEN Result='Pass' THEN 1 ELSE 0 END) AS Passed, "
        f"SUM(CASE WHEN Result='Fail' THEN 1 ELSE 0 END) AS Failed "
        f"FROM dbo.CIPCycles{cc_where} GROUP BY FORMAT(StartTime, 'yyyy-MM') ORDER BY Month",
        cc_params
    )
    if rows:
        opt = _base_option("Monthly CIP Trend")
        opt["xAxis"] = {"type": "category", "data": [r["Month"] for r in rows],
                        "axisLabel": {"color": "#8b949e", "rotate": 45}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = {"type": "value", "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}}
        opt["series"] = [
            {"type": "bar", "name": "Passed", "stack": "t", "data": [r["Passed"] for r in rows], "itemStyle": {"color": "#91cc75"}},
            {"type": "bar", "name": "Failed", "stack": "t", "data": [r["Failed"] for r in rows], "itemStyle": {"color": "#ee6666"}},
        ]
        opt["legend"] = {"data": ["Passed", "Failed"], "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 50, "right": 20, "bottom": 60, "top": 55}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        opt["dataZoom"] = [{"type": "inside"}, {"type": "slider", "height": 20, "bottom": 5, "borderColor": "#30363d",
                           "backgroundColor": "#161b22", "fillerColor": "rgba(47,129,247,0.15)", "handleStyle": {"color": "#2f81f7"}}]
        charts.append(DashboardChart(chart_type="stacked_bar", title="Monthly CIP Trend", option=opt))

    # ── Chart 5: Temp Deviation by Step ──
    rows, _ = _query_with_filters(
        f"SELECT cs.StepName, "
        f"CAST(AVG(ABS(cs.ActualTemp - cs.SetpointTemp)) AS DECIMAL(5,2)) AS AvgDeviation, "
        f"CAST(MAX(ABS(cs.ActualTemp - cs.SetpointTemp)) AS DECIMAL(5,2)) AS MaxDeviation "
        f"FROM dbo.CIPStepDetails cs INNER JOIN dbo.CIPCycles cc ON cc.CycleID=cs.CycleID"
        f"{join_where} GROUP BY cs.StepName ORDER BY AvgDeviation DESC",
        join_params
    )
    if rows:
        opt = _base_option("Temperature Deviation from Setpoint")
        opt["xAxis"] = {"type": "category", "data": [r["StepName"] for r in rows],
                        "axisLabel": {"color": "#8b949e", "rotate": 20}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = {"type": "value", "name": "Deviation (°C)", "axisLabel": {"color": "#8b949e"}, "splitLine": {"lineStyle": {"color": "#21262d"}}}
        opt["series"] = [
            {"type": "bar", "name": "Avg Deviation", "data": [float(r["AvgDeviation"]) for r in rows], "itemStyle": {"borderRadius": [3,3,0,0], "color": "#fac858"}},
            {"type": "scatter", "name": "Max Deviation", "data": [float(r["MaxDeviation"]) for r in rows], "symbolSize": 10, "itemStyle": {"color": "#ee6666"}},
        ]
        opt["legend"] = {"data": ["Avg Deviation", "Max Deviation"], "textStyle": {"color": "#8b949e"}, "top": 28}
        opt["grid"] = {"left": 55, "right": 20, "bottom": 45, "top": 55}
        opt["tooltip"] = {"trigger": "axis", "backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="bar", title="Temp Deviation by Step", option=opt))

    # ── Chart 6: Recipe × Equipment Type Heatmap ──
    rows, _ = _query_with_filters(
        f"SELECT RecipeName, EquipmentType, COUNT(*) AS Cycles "
        f"FROM dbo.CIPCycles{cc_where} GROUP BY RecipeName, EquipmentType",
        cc_params
    )
    if rows:
        x_cats = sorted(set(r["RecipeName"] for r in rows))
        y_cats = sorted(set(r["EquipmentType"] for r in rows))
        data = []
        vals = []
        for r in rows:
            data.append([x_cats.index(r["RecipeName"]), y_cats.index(r["EquipmentType"]), r["Cycles"]])
            vals.append(r["Cycles"])
        opt = _base_option("Recipe vs Equipment Type")
        opt["xAxis"] = {"type": "category", "data": x_cats, "splitArea": {"show": True},
                        "axisLabel": {"color": "#8b949e", "rotate": 20, "fontSize": 10}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["yAxis"] = {"type": "category", "data": y_cats, "splitArea": {"show": True},
                        "axisLabel": {"color": "#8b949e"}, "axisLine": {"lineStyle": {"color": "#30363d"}}}
        opt["visualMap"] = {"min": min(vals) if vals else 0, "max": max(vals) if vals else 1,
                            "calculable": True, "orient": "horizontal", "left": "center", "bottom": 5,
                            "inRange": {"color": ["#161b22", "#2f81f7", "#91cc75", "#fac858", "#ee6666"]},
                            "textStyle": {"color": "#8b949e"}}
        opt["series"] = [{"type": "heatmap", "data": data,
                          "label": {"show": True, "color": "#e6edf3", "fontSize": 12},
                          "emphasis": {"itemStyle": {"shadowBlur": 10}}}]
        opt["grid"] = {"left": 110, "right": 30, "bottom": 65, "top": 40}
        opt["tooltip"] = {"backgroundColor": "#1c2333", "borderColor": "#30363d", "textStyle": {"color": "#e6edf3"}}
        charts.append(DashboardChart(chart_type="heatmap", title="Recipe vs Equipment", option=opt))

    return DashboardResponse(kpis=kpis, charts=charts)
