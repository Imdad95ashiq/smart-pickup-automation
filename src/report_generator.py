"""Writes the formatted Excel workbook."""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from .distance_matrix import matrix_frame, nearest_depots
from .utils import timestamp

log = logging.getLogger("depotflow.report")

EXCEL_MAX_ROWS = 1_048_576
STATUS_COLOURS = {"Allocated": "#C6EFCE", "Allocated (split)": "#DDEBF7",
                  "Partially allocated": "#FFEB9C", "Unfulfilled": "#FFC7CE"}


class _Book:
    def __init__(self, writer: pd.ExcelWriter):
        self.writer, self.wb = writer, writer.book
        self.header = self.wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                                          "border": 1, "text_wrap": True, "valign": "top"})
        self.eur = self.wb.add_format({"num_format": "#,##0.00 [$EUR]"})
        self.km = self.wb.add_format({"num_format": "#,##0.0"})
        self.title = self.wb.add_format({"bold": True, "font_size": 16, "font_color": "#1F3864"})
        self.bold = self.wb.add_format({"bold": True})
        self.note = self.wb.add_format({"italic": True, "font_color": "#595959"})

    def table(self, df: pd.DataFrame, sheet: str, startrow: int = 0, money: tuple[str, ...] = (),
              km: tuple[str, ...] = (), status_col: str | None = None, max_width: int = 45):
        df.to_excel(self.writer, sheet_name=sheet, index=False, startrow=startrow)
        ws = self.writer.sheets[sheet]
        for j, col in enumerate(df.columns):
            ws.write(startrow, j, col, self.header)
            sample = df[col].head(500).map(lambda v: "" if v is None or (isinstance(v, float) and v != v) else str(v))
            width = min(max_width, max(10, len(str(col)) + 2, int(sample.str.len().max()) + 2 if len(sample) else 0))
            fmt = self.eur if col in money else self.km if col in km else None
            ws.set_column(j, j, width, fmt)
        if len(df):
            ws.autofilter(startrow, 0, startrow + len(df), len(df.columns) - 1)
        ws.freeze_panes(startrow + 1, 0)
        if status_col and status_col in df and len(df):
            j = df.columns.get_loc(status_col)
            for status, colour in STATUS_COLOURS.items():
                ws.conditional_format(startrow + 1, j, startrow + len(df), j, {
                    "type": "cell", "criteria": "==", "value": f'"{status}"',
                    "format": self.wb.add_format({"bg_color": colour})})
        return ws


def write_report(result, config: dict, processing_log: list[dict], out_dir: str | Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"depotflow_report_{result.main_strategy}_{timestamp()}.xlsx"
    main = result.main
    recs = main.recommendations
    comparison = result.comparison()

    with pd.ExcelWriter(path, engine="xlsxwriter") as writer:
        b = _Book(writer)

        # 1 Executive Summary
        ws = writer.book.add_worksheet("Executive Summary")
        writer.sheets["Executive Summary"] = ws
        ws.write(0, 0, "DepotFlow – Container Pickup Allocation", b.title)
        ws.write(1, 0, f"Strategy: {result.main_strategy} · max distance {config['allocation']['max_distance_km']} km "
                       f"(straight line) · split allocation {'on' if config['allocation']['allow_split'] else 'off'}", b.note)
        s = comparison.set_index("strategy").loc[result.main_strategy]
        kpis = [("Pickup requests (valid)", s["requests"]), ("Containers requested", s["containers_requested"]),
                ("Containers allocated", s["containers_allocated"]), ("Fully allocated requests", s["fully_allocated"]),
                ("Partially allocated", s["partially_allocated"]), ("Unfulfilled requests", s["unfulfilled"]),
                ("Success rate %", s["success_rate_pct"]), ("Avg distance per container (km)", s["avg_distance_km_per_container"]),
                ("Estimated total cost (EUR)", s["total_cost_eur"]), ("Avg cost per container (EUR)", s["avg_cost_per_container_eur"]),
                ("Estimated saving vs. baseline (EUR)", s["est_saving_vs_baseline_eur"]),
                ("Active depots", int(result.depots["status"].eq("Active").sum())),
                ("Data quality issues", len(result.quality))]
        ws.write(3, 0, "Key figures", b.bold)
        for i, (label, value) in enumerate(kpis, start=4):
            ws.write(i, 0, label)
            ws.write(i, 1, float(value) if isinstance(value, (np.floating, float)) else int(value))
        ws.set_column(0, 0, 38)
        ws.set_column(1, 1, 16)
        ws.write(4 + len(kpis) + 1, 0, "Estimates only: straight-line distances and fictional cost assumptions. "
                 f"Savings are compared with the '{config['cost']['baseline']}' baseline.", b.note)
        start = 4 + len(kpis) + 3
        ws.write(start - 1, 0, "Strategy comparison (each run starts from the same stock)", b.bold)
        b.table(comparison, "Executive Summary", startrow=start, money=("total_cost_eur", "avg_cost_per_container_eur",
                                                                          "est_saving_vs_baseline_eur"))
        ws.freeze_panes(0, 0)
        chart = writer.book.add_chart({"type": "column"})
        n = len(comparison)
        for col_name, colour in (("fully_allocated", "#2E75B6"), ("unfulfilled", "#C00000")):
            j = comparison.columns.get_loc(col_name)
            chart.add_series({"name": col_name.replace("_", " "), "fill": {"color": colour},
                              "categories": ["Executive Summary", start + 1, 0, start + n, 0],
                              "values": ["Executive Summary", start + 1, j, start + n, j]})
        chart.set_title({"name": "Requests by strategy"})
        chart.set_size({"width": 520, "height": 300})
        ws.insert_chart(3, 3, chart)

        # 2 Pickup Recommendations
        money = ("transport_cost_eur", "handling_cost_eur", "total_cost_eur", "cost_per_container_eur",
                 "baseline_cost_eur", "est_saving_eur")
        b.table(recs, "Pickup Recommendations", money=money, km=("distance_km",), status_col="status")

        # 3 Distance matrix (split into several sheets if wider or longer than Excel allows)
        mf = matrix_frame(result.matrix, result.requests, result.depots)
        max_cols = int(config["output"]["max_matrix_columns_per_sheet"])
        depot_cols = list(mf.columns[1:])
        rows_per = EXCEL_MAX_ROWS - 1
        part = 0
        for c0 in range(0, max(1, len(depot_cols)), max_cols):
            for r0 in range(0, max(1, len(mf)), rows_per):
                part += 1
                name = "Distance Matrix" if part == 1 else f"Distance Matrix {part}"
                chunk = mf.iloc[r0:r0 + rows_per][["request_id"] + depot_cols[c0:c0 + max_cols]]
                chunk.to_excel(writer, sheet_name=name, index=False)
                w = writer.sheets[name]
                w.freeze_panes(1, 1)
                w.set_column(0, 0, 14)
                w.set_column(1, len(chunk.columns), 9, b.km)
                w.set_row(0, None, b.header)
                if len(chunk) > 1:
                    w.conditional_format(1, 1, len(chunk), len(chunk.columns) - 1,
                                         {"type": "3_color_scale", "min_color": "#63BE7B",
                                          "mid_color": "#FFEB84", "max_color": "#F8696B"})

        # 4 Top alternatives (pure distance ranking, before stock checks)
        near = pd.concat([result.requests[["request_id", "city", "container_type"]].reset_index(drop=True),
                          nearest_depots(result.matrix, result.depots, k=5)], axis=1)
        b.table(near, "Top Alternative Depots", km=tuple(c for c in near if c.startswith("km_")))

        # 5-7 Allocation lines, unfulfilled, inventory
        b.table(main.allocations, "Allocation Results", money=money, km=("distance_km",))
        b.table(recs[recs["status"].isin(["Unfulfilled", "Partially allocated"])], "Unfulfilled Requests",
                status_col="status")
        b.table(main.inventory.overview(), "Depot Inventory Overview")

        # 8 Cost analysis
        a = main.allocations.merge(result.depots[["depot_id", "country"]], on="depot_id", how="left")
        by_country = (a.groupby("country", as_index=False)
                       .agg(containers=("allocated_qty", "sum"), avg_km=("distance_km", "mean"),
                            transport_eur=("transport_cost_eur", "sum"), handling_eur=("handling_cost_eur", "sum"),
                            total_eur=("total_cost_eur", "sum"))
                       .sort_values("total_eur", ascending=False))
        by_country["eur_per_container"] = (by_country["total_eur"] / by_country["containers"]).round(2)
        by_country["avg_km"] = by_country["avg_km"].round(1)
        b.table(by_country, "Transportation Cost Analysis",
                money=("transport_eur", "handling_eur", "total_eur", "eur_per_container"), km=("avg_km",))
        cw = writer.sheets["Transportation Cost Analysis"]
        if len(by_country):
            pie = writer.book.add_chart({"type": "bar"})
            k = min(len(by_country), 15)
            j = by_country.columns.get_loc("total_eur")
            pie.add_series({"name": "Total cost (EUR)", "categories": ["Transportation Cost Analysis", 1, 0, k, 0],
                            "values": ["Transportation Cost Analysis", 1, j, k, j], "fill": {"color": "#2E75B6"}})
            pie.set_title({"name": "Estimated cost by depot country"})
            pie.set_legend({"none": True})
            cw.insert_chart(1, len(by_country.columns) + 1, pie)

        # 9-10 Data quality and log
        b.table(result.quality, "Data Quality Issues", max_width=60)
        b.table(pd.DataFrame(processing_log or [{"time": "", "level": "", "step": "", "message": ""}]),
                "Processing Log", max_width=90)

    log.info("Excel report written: %s", path)
    return path
