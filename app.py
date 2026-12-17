"""DepotFlow dashboard. Start with:  streamlit run app.py

The dashboard only calls the same pipeline as main.py; all business logic lives in src/.
"""
from __future__ import annotations

import copy
import tempfile
from pathlib import Path

import pandas as pd
import plotly.express as px
import pydeck as pdk
import streamlit as st

from src.allocation_engine import STRATEGIES
from src.pipeline import run
from src.report_generator import write_report
from src.utils import load_config, setup_logging

st.set_page_config(page_title="DepotFlow", page_icon="📦", layout="wide")
st.markdown("""<style>
    [data-testid="stMetricValue"] {font-size: 1.6rem;}
    .block-container {padding-top: 1.5rem;}
</style>""", unsafe_allow_html=True)

BASE = load_config()
STATUS_COLOURS = {"Allocated": "#2E75B6", "Allocated (split)": "#5B9BD5",
                  "Partially allocated": "#ED7D31", "Unfulfilled": "#C00000"}


# ---------- sidebar: inputs and settings ----------
st.sidebar.title("📦 DepotFlow")
st.sidebar.caption("Container depot allocation · synthetic demo data")

with st.sidebar.expander("Input files", expanded=False):
    st.write("Leave empty to use the sample data.")
    up_req = st.file_uploader("Pickup requests", type="xlsx")
    up_dep = st.file_uploader("Depot master", type="xlsx")
    up_inv = st.file_uploader("Container inventory", type="xlsx")

strategy = st.sidebar.selectbox("Allocation strategy", STRATEGIES, index=STRATEGIES.index(BASE["allocation"]["strategy"]),
                                format_func={"nearest": "Nearest depot", "cost": "Lowest cost", "balanced": "Balanced score"}.get)
max_km = st.sidebar.slider("Max pickup distance (km, straight line)", 50, 1000, int(BASE["allocation"]["max_distance_km"]), 25)
split = st.sidebar.toggle("Allow split allocation", value=BASE["allocation"]["allow_split"])
compare = st.sidebar.toggle("Compare all strategies", value=True)

with st.sidebar.expander("Cost assumptions (fictional)"):
    cost_km = st.number_input("Cost per km (EUR)", 0.1, 10.0, float(BASE["cost"]["cost_per_km"]), 0.1)
    min_charge = st.number_input("Minimum charge per truck (EUR)", 0.0, 1000.0, float(BASE["cost"]["min_transport_charge"]), 10.0)
    round_trip = st.checkbox("Round trip", value=BASE["cost"]["round_trip"])

with st.sidebar.expander("Balanced score weights"):
    w_d = st.slider("Distance", 0.0, 1.0, float(BASE["allocation"]["weights"]["distance"]), 0.05)
    w_c = st.slider("Cost", 0.0, 1.0, float(BASE["allocation"]["weights"]["cost"]), 0.05)
    w_a = st.slider("Availability", 0.0, 1.0, float(BASE["allocation"]["weights"]["availability"]), 0.05)

run_clicked = st.sidebar.button("Run allocation", type="primary", use_container_width=True)


def build_config() -> dict:
    cfg = copy.deepcopy(BASE)
    cfg["allocation"].update(strategy=strategy, max_distance_km=max_km, allow_split=split)
    total = (w_d + w_c + w_a) or 1.0
    cfg["allocation"]["weights"] = {"distance": w_d / total, "cost": w_c / total, "availability": w_a / total}
    cfg["cost"].update(cost_per_km=cost_km, min_transport_charge=min_charge, round_trip=round_trip)
    return cfg


def uploaded_paths(tmp: Path) -> dict | None:
    files = {"requests": up_req, "depots": up_dep, "inventory": up_inv}
    if not any(files.values()):
        return None
    if not all(files.values()):
        st.error("Upload all three files, or none to use the sample data.")
        st.stop()
    paths = {}
    for name, f in files.items():
        p = tmp / f"{name}.xlsx"
        p.write_bytes(f.getvalue())
        paths[name] = p
    return paths


if run_clicked or "result" not in st.session_state:
    cfg = build_config()
    plog = setup_logging()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            with st.spinner("Reading files, calculating distances and allocating containers..."):
                res = run(cfg, uploaded_paths(Path(tmp)), strategies=list(STRATEGIES) if compare else None)
                report = write_report(res, cfg, plog.records, Path(tmp) / "out")
                st.session_state.report_bytes = report.read_bytes()
                st.session_state.report_name = report.name
        except ValueError as exc:
            st.error(f"Could not process the files: {exc}")
            st.stop()
    st.session_state.result, st.session_state.config = res, cfg

res = st.session_state.result
cfg = st.session_state.config
main = res.main
recs = main.recommendations
summary = res.comparison().set_index("strategy").loc[res.main_strategy]

# ---------- header and KPIs ----------
st.title("Container Pickup Allocation")
st.caption(f"Strategy **{res.main_strategy}** · max {cfg['allocation']['max_distance_km']} km straight-line · "
           f"split {'on' if cfg['allocation']['allow_split'] else 'off'} · costs are fictional estimates in EUR")

k = st.columns(6)
k[0].metric("Pickup requests", f"{int(summary['requests']):,}")
k[1].metric("Containers requested", f"{int(summary['containers_requested']):,}")
k[2].metric("Success rate", f"{summary['success_rate_pct']} %")
k[3].metric("Unfulfilled", f"{int(summary['unfulfilled']):,}")
k[4].metric("Avg distance / container", f"{summary['avg_distance_km_per_container']} km")
k[5].metric("Est. cost", f"€ {summary['total_cost_eur'] / 1e6:,.2f} M",
            delta=f"€ {summary['est_saving_vs_baseline_eur']:,.0f} vs {cfg['cost']['baseline']}", delta_color="normal")

tab_map, tab_alloc, tab_depots, tab_compare, tab_quality = st.tabs(
    ["🗺️ Map", "📋 Allocations", "🏭 Depots", "⚖️ Strategy comparison", "🧹 Data quality"])

with tab_map:
    req_geo = res.requests[["request_id", "latitude", "longitude"]].merge(
        recs[["request_id", "status", "recommended_depot", "quantity", "container_type"]], on="request_id")
    dep = res.depots.copy()
    stock = main.inventory.overview().groupby("depot_id", as_index=False)[["available_start", "available_end"]].sum()
    dep = dep.merge(stock, on="depot_id", how="left").fillna({"available_start": 0, "available_end": 0})
    lines = req_geo.dropna(subset=["recommended_depot"]).merge(
        dep[["depot_id", "latitude", "longitude"]].rename(columns={"latitude": "d_lat", "longitude": "d_lon"}),
        left_on="recommended_depot", right_on="depot_id")
    show_lines = st.checkbox("Show assignment lines (sample of 600)", value=True)
    rgb = {k: [int(v[i:i + 2], 16) for i in (1, 3, 5)] for k, v in STATUS_COLOURS.items()}
    req_geo["color"] = req_geo["status"].map(rgb)
    dep["color"] = dep["status"].map({"Active": [31, 56, 100]}).apply(lambda c: c if isinstance(c, list) else [150, 150, 150])
    layers = [
        pdk.Layer("ScatterplotLayer", req_geo, get_position=["longitude", "latitude"], get_fill_color="color",
                  get_radius=3500, opacity=0.6, pickable=True),
        pdk.Layer("ScatterplotLayer", dep, get_position=["longitude", "latitude"], get_fill_color="color",
                  get_radius="5000 + available_start * 40", opacity=0.85, stroked=True,
                  get_line_color=[255, 255, 255], line_width_min_pixels=1, pickable=True),
    ]
    if show_lines:
        layers.insert(0, pdk.Layer("LineLayer", lines.sample(min(600, len(lines)), random_state=1),
                                   get_source_position=["longitude", "latitude"],
                                   get_target_position=["d_lon", "d_lat"], get_color=[46, 117, 182, 90], get_width=1))
    st.pydeck_chart(pdk.Deck(layers=layers, map_style="light",
                             initial_view_state=pdk.ViewState(latitude=50.5, longitude=10, zoom=3.6),
                             tooltip={"text": "{request_id}{depot_id}\n{status}\n{container_type} {city}"}))
    st.caption("Small dots: customers, coloured by status. Large dark dots: active depots, sized by stock. Grey: inactive.")

with tab_alloc:
    c1, c2, c3 = st.columns(3)
    f_status = c1.multiselect("Status", sorted(recs["status"].unique()))
    f_type = c2.multiselect("Container type", sorted(recs["container_type"].unique()))
    f_text = c3.text_input("Search request, customer or depot")
    view = recs
    if f_status:
        view = view[view["status"].isin(f_status)]
    if f_type:
        view = view[view["container_type"].isin(f_type)]
    if f_text:
        t = f_text.lower()
        view = view[view[["request_id", "customer", "recommended_depot"]].astype(str)
                    .apply(lambda col: col.str.lower().str.contains(t, regex=False)).any(axis=1)]
    st.dataframe(view, use_container_width=True, height=460, hide_index=True)
    left, right = st.columns(2)
    left.plotly_chart(px.pie(recs, names="status", color="status", color_discrete_map=STATUS_COLOURS,
                             title="Requests by status", hole=0.5), use_container_width=True)
    unf = recs[recs["status"] == "Unfulfilled"]["reason"].str.replace(r"\d+", "N", regex=True).value_counts().reset_index()
    right.plotly_chart(px.bar(unf, x="count", y="reason", orientation="h", title="Why requests were not served",
                              color_discrete_sequence=["#C00000"]).update_layout(yaxis_title=None),
                       use_container_width=True)

with tab_depots:
    ov = main.inventory.overview()
    by_depot = ov.groupby("depot_id", as_index=False)[["available_start", "allocated", "available_end"]].sum()
    by_depot["utilisation_pct"] = (100 * by_depot["allocated"] / by_depot["available_start"].replace(0, pd.NA)).round(1)
    top = by_depot.sort_values("allocated", ascending=False).head(20)
    a, b = st.columns(2)
    a.plotly_chart(px.bar(top, x="depot_id", y="allocated", title="Most used depots (containers allocated)",
                          color_discrete_sequence=["#2E75B6"]), use_container_width=True)
    b.plotly_chart(px.bar(ov.groupby("container_type", as_index=False)[["available_start", "allocated"]].sum(),
                          x="container_type", y=["available_start", "allocated"], barmode="group",
                          title="Stock vs allocated by container type"), use_container_width=True)
    short = (recs[recs["status"] != "Allocated"].groupby(["country", "container_type"], as_index=False)
             .agg(requests=("request_id", "count")).sort_values("requests", ascending=False))
    st.plotly_chart(px.bar(short.head(25), x="country", y="requests", color="container_type",
                           title="Where demand was not fully served"), use_container_width=True)
    st.dataframe(by_depot.merge(res.depots[["depot_id", "depot_name", "city", "status"]], on="depot_id"),
                 use_container_width=True, hide_index=True)

with tab_compare:
    comp = res.comparison()
    if len(comp) == 1:
        st.info("Turn on 'Compare all strategies' in the sidebar to see all three side by side.")
    st.dataframe(comp, use_container_width=True, hide_index=True)
    c1, c2 = st.columns(2)
    c1.plotly_chart(px.bar(comp, x="strategy", y="est_saving_vs_baseline_eur", text_auto=",.0f",
                           title=f"Estimated saving vs '{cfg['cost']['baseline']}' baseline (EUR)",
                           color_discrete_sequence=["#2E75B6"]), use_container_width=True)
    c2.plotly_chart(px.bar(comp, x="strategy", y="avg_cost_per_container_eur", text_auto=".2f",
                           title="Average cost per allocated container (EUR)",
                           color_discrete_sequence=["#ED7D31"]).update_yaxes(
                               range=[comp["avg_cost_per_container_eur"].min() * 0.97,
                                      comp["avg_cost_per_container_eur"].max() * 1.01]),
                    use_container_width=True)
    st.caption("The right chart does not start at zero, so small differences stay visible.")

with tab_quality:
    q = res.quality
    st.write(f"**{len(q)}** records were removed or rejected. Nothing is dropped silently: each row shows file, sheet, row and reason.")
    if len(q):
        st.plotly_chart(px.bar(q["issue"].value_counts().reset_index(), x="count", y="issue", orientation="h",
                               title="Issues by type").update_layout(yaxis_title=None), use_container_width=True)
    st.dataframe(q, use_container_width=True, hide_index=True)

st.sidebar.download_button("⬇️ Download Excel report", st.session_state.report_bytes,
                           file_name=st.session_state.report_name, use_container_width=True,
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
