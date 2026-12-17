"""Chooses a depot (or several) for every pickup request.

Strategies
- nearest:  closest eligible depot with enough stock
- cost:     eligible depot with the lowest estimated total cost
- balanced: lowest weighted score of distance, cost and availability (all scaled 0-1)

A depot is eligible when it is active, supports the container type, has valid
coordinates and lies within the maximum distance. Requests are handled by priority,
then pickup date, then request ID, so the result is the same on every run.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .cost_calculator import handling_cost, transport_cost
from .inventory_manager import Inventory

log = logging.getLogger("depotflow.allocation")

STRATEGIES = ("nearest", "cost", "balanced")


@dataclass
class AllocationResult:
    strategy: str
    recommendations: pd.DataFrame   # one row per request
    allocations: pd.DataFrame       # one row per request x depot (split allocations have several)
    inventory: Inventory


def _order(requests: pd.DataFrame, config: dict) -> np.ndarray:
    prio = requests["priority"].map(config["priority_order"]).fillna(99)
    return np.lexsort((requests["request_id"].to_numpy(), requests["pickup_date"].to_numpy(), prio.to_numpy()))


def _scale(values: np.ndarray) -> np.ndarray:
    lo, hi = np.nanmin(values), np.nanmax(values)
    return np.zeros_like(values) if hi - lo < 1e-9 else (values - lo) / (hi - lo)


def _rank(strategy: str, dist: np.ndarray, cost: np.ndarray, avail: np.ndarray, qty: int,
          ids: np.ndarray, weights: dict) -> np.ndarray:
    """Candidate positions, best first. Ties: shorter distance, then depot ID."""
    if strategy == "nearest":
        key = dist
    elif strategy == "cost":
        key = cost
    else:
        shortage = 1 - np.minimum(avail / max(qty, 1), 3) / 3  # more spare stock = better
        key = (weights["distance"] * _scale(dist) + weights["cost"] * _scale(cost)
               + weights["availability"] * shortage)
    return np.lexsort((ids, dist, np.round(key, 9)))


def _reason(strategy: str, km: float, cost: float, score_note: str, qty: int, ctype: str, avail: int) -> str:
    if strategy == "nearest":
        return f"Nearest eligible depot ({km:.0f} km) with {avail} x {ctype} available for {qty}"
    if strategy == "cost":
        return f"Lowest estimated total cost (EUR {cost:,.2f}) among eligible depots"
    return f"Best balanced score ({score_note}) at {km:.0f} km and EUR {cost:,.2f}"


def allocate(requests: pd.DataFrame, depots: pd.DataFrame, matrix: np.ndarray,
             inventory: Inventory, strategy: str, config: dict) -> AllocationResult:
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy '{strategy}', use one of {STRATEGIES}")
    a = config["allocation"]
    max_km, allow_split, top_n = float(a["max_distance_km"]), bool(a["allow_split"]), int(a["top_alternatives"])
    weights = a["weights"]
    baseline = config["cost"].get("baseline", "average_eligible")

    inv = inventory
    ids = depots["depot_id"].to_numpy()
    countries = depots["country"].to_numpy()
    active = depots["status"].eq("Active").to_numpy()
    supports = {t: depots["supported_types"].map(lambda s, t=t: t in s).to_numpy() for t in inv.types}

    rec_rows, alloc_rows = [], []
    for pos in _order(requests, config):
        r = requests.iloc[pos]
        qty, ctype = int(r["quantity"]), r["container_type"]
        col = inv.column(ctype)
        dist = matrix[pos]
        base = {"request_id": r["request_id"], "customer_id": r["customer_id"], "customer": r["location"],
                "city": r["city"], "country": r["country"], "container_type": ctype, "quantity": qty,
                "priority": r["priority"], "pickup_date": r["pickup_date"].date()}

        in_range = np.isfinite(dist) & (dist <= max_km)
        eligible = active & supports[ctype] & in_range
        avail = inv.available[:, col]
        cand = np.flatnonzero(eligible & (avail > 0))

        if cand.size == 0:
            if not np.isfinite(dist).any():
                why = "No valid distance (check coordinates)"
            elif not in_range.any():
                why = f"No depot within {max_km:.0f} km"
            elif not (active & in_range).any():
                why = f"No active depot within {max_km:.0f} km"
            elif not eligible.any():
                why = f"No depot within {max_km:.0f} km supports {ctype}"
            else:
                why = f"No {ctype} stock left at depots within {max_km:.0f} km"
            rec_rows.append({**base, "recommended_depot": None, "distance_km": None, "available_before": 0,
                             "allocated_qty": 0, "transport_cost_eur": 0.0, "handling_cost_eur": 0.0,
                             "total_cost_eur": 0.0, "cost_per_container_eur": None, "baseline_cost_eur": None,
                             "est_saving_eur": None, "alternatives": "", "status": "Unfulfilled", "reason": why})
            continue

        c_dist, c_avail = dist[cand], avail[cand]
        c_cost = (transport_cost(c_dist, qty, ctype, countries[cand], config)
                  + handling_cost(inv.handling_eur[cand, col], qty))
        order = _rank(strategy, c_dist, c_cost, c_avail, qty, ids[cand], weights)
        full = order[c_avail[order] >= qty]

        if full.size:
            plan = [(int(full[0]), qty)]
            status = "Allocated"
        elif allow_split:
            plan, left = [], qty
            for k in order:
                take = int(min(left, c_avail[k]))
                plan.append((int(k), take))
                left -= take
                if left == 0:
                    break
            status = "Allocated (split)" if left == 0 else "Partially allocated"
        else:
            best = int(order[0])
            rec_rows.append({**base, "recommended_depot": ids[cand][best], "distance_km": round(float(c_dist[best]), 1),
                             "available_before": int(c_avail[best]), "allocated_qty": 0, "transport_cost_eur": 0.0,
                             "handling_cost_eur": 0.0, "total_cost_eur": 0.0, "cost_per_container_eur": None,
                             "baseline_cost_eur": None, "est_saving_eur": None,
                             "alternatives": "", "status": "Unfulfilled",
                             "reason": f"No single depot within {max_km:.0f} km has {qty} x {ctype} (split allocation is off)"})
            continue

        t_total = h_total = 0.0
        for k, take in plan:
            d = int(cand[k])
            t = float(transport_cost(np.array([c_dist[k]]), take, ctype, np.array([countries[d]]), config)[0])
            h = float(handling_cost(np.array([inv.handling_eur[d, col]]), take)[0])
            alloc_rows.append({"request_id": r["request_id"], "depot_id": ids[d], "container_type": ctype,
                               "allocated_qty": take, "distance_km": round(float(c_dist[k]), 1),
                               "transport_cost_eur": round(t, 2), "handling_cost_eur": round(h, 2),
                               "total_cost_eur": round(t + h, 2)})
            inv.take(d, col, take)
            t_total, h_total = t_total + t, h_total + h

        allocated = sum(take for _, take in plan)
        main = plan[0][0]
        # baseline: what the request would cost without this optimisation (only for single-depot cases)
        if full.size:
            base_cost = float(c_cost[full].mean()) if baseline == "average_eligible" else float(c_cost[full[np.argmin(c_dist[full])]])
            saving = base_cost - (t_total + h_total)
        else:
            base_cost, saving = None, None
        alt = [k for k in (full if full.size else order) if k != main][:top_n]
        score_note = f"weights d{weights['distance']}/c{weights['cost']}/a{weights['availability']}"
        reason = _reason(strategy, float(c_dist[main]), t_total + h_total, score_note, qty, ctype, int(c_avail[main]))
        if status != "Allocated":
            reason += f"; served from {len(plan)} depots" + ("" if status.endswith("(split)") else f", {qty - allocated} missing")
        rec_rows.append({**base, "recommended_depot": ids[cand][main], "distance_km": round(float(c_dist[main]), 1),
                         "available_before": int(c_avail[main]), "allocated_qty": allocated,
                         "transport_cost_eur": round(t_total, 2), "handling_cost_eur": round(h_total, 2),
                         "total_cost_eur": round(t_total + h_total, 2),
                         "cost_per_container_eur": round((t_total + h_total) / allocated, 2),
                         "baseline_cost_eur": None if base_cost is None else round(base_cost, 2),
                         "est_saving_eur": None if saving is None else round(saving, 2),
                         "alternatives": ", ".join(f"{ids[cand][k]} ({c_dist[k]:.0f} km)" for k in alt),
                         "status": status, "reason": reason})

    recs = pd.DataFrame(rec_rows)
    allocs = pd.DataFrame(alloc_rows, columns=["request_id", "depot_id", "container_type", "allocated_qty",
                                               "distance_km", "transport_cost_eur", "handling_cost_eur", "total_cost_eur"])
    counts = recs["status"].value_counts().to_dict()
    log.info("Strategy %s: %s", strategy, ", ".join(f"{k} {v}" for k, v in counts.items()))
    return AllocationResult(strategy, recs, allocs, inv)


def summarise(result: AllocationResult) -> dict:
    """Key figures for one strategy run."""
    r = result.recommendations
    served = r[r["allocated_qty"] > 0]
    weighted_km = (result.allocations["distance_km"] * result.allocations["allocated_qty"]).sum()
    units = result.allocations["allocated_qty"].sum()
    return {
        "strategy": result.strategy,
        "requests": len(r),
        "containers_requested": int(r["quantity"].sum()),
        "containers_allocated": int(r["allocated_qty"].sum()),
        "fully_allocated": int(r["status"].isin(["Allocated", "Allocated (split)"]).sum()),
        "split_allocations": int((r["status"] == "Allocated (split)").sum()),
        "partially_allocated": int((r["status"] == "Partially allocated").sum()),
        "unfulfilled": int((r["status"] == "Unfulfilled").sum()),
        "success_rate_pct": round(100 * r["status"].isin(["Allocated", "Allocated (split)"]).mean(), 1) if len(r) else 0.0,
        "avg_distance_km_per_container": round(weighted_km / units, 1) if units else 0.0,
        "total_cost_eur": round(float(served["total_cost_eur"].sum()), 2),
        "avg_cost_per_container_eur": round(float(served["total_cost_eur"].sum()) / units, 2) if units else 0.0,
        "est_saving_vs_baseline_eur": round(float(r["est_saving_eur"].fillna(0).sum()), 2),
    }
