import numpy as np
import pytest

from src.allocation_engine import allocate, summarise
from src.distance_matrix import build_matrix
from src.inventory_manager import Inventory

from .conftest import make_requests

HAMBURG = (53.55, 9.99)


def run(reqs, depots, inventory_df, config, strategy="nearest"):
    inv = Inventory(inventory_df, depots, config["container_types"], config["cost"]["fx_to_eur"])
    matrix = build_matrix(reqs, depots)
    return allocate(reqs, depots, matrix, inv, strategy, config)


def test_nearest_picks_closest_with_stock(depots, inventory_df, config):
    reqs = make_requests([("R1", *HAMBURG, "20GP", 3, "High")])
    rec = run(reqs, depots, inventory_df, config).recommendations.iloc[0]
    assert rec["recommended_depot"] == "DEP-A"
    assert rec["status"] == "Allocated"


def test_never_allocates_more_than_available(depots, inventory_df, config):
    reqs = make_requests([(f"R{i}", *HAMBURG, "20GP", 4, "Medium") for i in range(10)])
    res = run(reqs, depots, inventory_df, config)
    assert (res.inventory.available >= 0).all()
    assert res.allocations["allocated_qty"].sum() <= 15  # 5 at A + 10 at B


def test_inactive_depot_is_never_used(depots, inventory_df, config):
    # DEP-C (inactive) has 50 x 40HC; A and B have 12 together
    reqs = make_requests([(f"R{i}", 52.38, 9.73, "40HC", 4, "Low") for i in range(5)])
    res = run(reqs, depots, inventory_df, config)
    assert "DEP-C" not in set(res.allocations["depot_id"])


def test_incompatible_type_is_unfulfilled(depots, inventory_df, config):
    reqs = make_requests([("R1", *HAMBURG, "45HC", 1, "High")])
    rec = run(reqs, depots, inventory_df, config).recommendations.iloc[0]
    assert rec["status"] == "Unfulfilled"
    assert "supports 45HC" in rec["reason"]


def test_max_distance_respected(depots, inventory_df, config):
    config["allocation"]["max_distance_km"] = 50
    reqs = make_requests([("R1", 48.14, 11.58, "20GP", 1, "High")])  # Munich, far away
    rec = run(reqs, depots, inventory_df, config).recommendations.iloc[0]
    assert rec["status"] == "Unfulfilled"
    assert "No depot within 50 km" in rec["reason"]


def test_split_allocation(depots, inventory_df, config):
    # 40GP only at B (4), 40HC at A (2) + B (10): ask 12 x 40HC -> needs both
    reqs = make_requests([("R1", *HAMBURG, "40HC", 12, "High")])
    res = run(reqs, depots, inventory_df, config)
    rec = res.recommendations.iloc[0]
    assert rec["status"] == "Allocated (split)"
    assert rec["allocated_qty"] == 12
    assert set(res.allocations["depot_id"]) == {"DEP-A", "DEP-B"}


def test_split_off_gives_unfulfilled(depots, inventory_df, config):
    config["allocation"]["allow_split"] = False
    reqs = make_requests([("R1", *HAMBURG, "40HC", 12, "High")])
    rec = run(reqs, depots, inventory_df, config).recommendations.iloc[0]
    assert rec["status"] == "Unfulfilled"
    assert rec["allocated_qty"] == 0


def test_partial_when_total_stock_too_low(depots, inventory_df, config):
    reqs = make_requests([("R1", *HAMBURG, "40GP", 6, "High")])
    rec = run(reqs, depots, inventory_df, config).recommendations.iloc[0]
    assert rec["status"] == "Partially allocated"
    assert rec["allocated_qty"] == 4


def test_priority_order_is_deterministic(depots, inventory_df, config):
    # only 2 x 40HC at A within 20 km; the High request must get A even though it comes second
    config["allocation"]["max_distance_km"] = 20
    reqs = make_requests([("R1", *HAMBURG, "40HC", 2, "Low"), ("R2", *HAMBURG, "40HC", 2, "High")])
    rec = run(reqs, depots, inventory_df, config).recommendations.set_index("request_id")
    assert rec.loc["R2", "status"] == "Allocated"
    assert rec.loc["R1", "status"] == "Unfulfilled"


def test_strategies_use_independent_stock(depots, inventory_df, config):
    inv = Inventory(inventory_df, depots, config["container_types"], config["cost"]["fx_to_eur"])
    reqs = make_requests([("R1", *HAMBURG, "20GP", 5, "High")])
    m = build_matrix(reqs, depots)
    first = allocate(reqs, depots, m, inv.copy(), "nearest", config)
    second = allocate(reqs, depots, m, inv.copy(), "cost", config)
    assert first.recommendations.iloc[0]["allocated_qty"] == 5
    assert second.recommendations.iloc[0]["allocated_qty"] == 5
    assert inv.available.sum() == inv.initial.sum()


@pytest.mark.parametrize("strategy", ["nearest", "cost", "balanced"])
def test_every_strategy_runs_and_summarises(strategy, depots, inventory_df, config):
    reqs = make_requests([("R1", *HAMBURG, "20GP", 1, "High"), ("R2", 53.0, 8.8, "40HC", 3, "Low")])
    res = run(reqs, depots, inventory_df, config, strategy)
    s = summarise(res)
    assert s["requests"] == 2
    assert s["fully_allocated"] == 2
    assert s["total_cost_eur"] > 0


def test_unknown_strategy(depots, inventory_df, config):
    reqs = make_requests([("R1", *HAMBURG, "20GP", 1, "High")])
    with pytest.raises(ValueError):
        run(reqs, depots, inventory_df, config, "fastest")
