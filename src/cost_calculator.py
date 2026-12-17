"""Estimated pickup cost: trucking plus depot handling. All figures are estimates in EUR.

transport = max(min_charge, distance_km x trip_factor x cost_per_km x regional_factor) x trucks
trip_factor = 2 if round_trip else 1
trucks = ceil(quantity / containers_per_truck)
handling = handling cost per container (converted to EUR) x quantity
"""
from __future__ import annotations

import numpy as np


def trucks_needed(quantity: int, container_type: str, config: dict) -> int:
    per_truck = config["cost"]["containers_per_truck"].get(container_type, 1)
    return int(np.ceil(quantity / per_truck))


def regional_factor(country: str, config: dict) -> float:
    factors = config["cost"]["regional_factor"]
    return float(factors.get(country, factors.get("default", 1.0)))


def transport_cost(distance_km: np.ndarray, quantity: int, container_type: str,
                   depot_countries: np.ndarray, config: dict) -> np.ndarray:
    """Transport cost in EUR for each candidate depot (vectorised over depots)."""
    c = config["cost"]
    trip_factor = 2.0 if c["round_trip"] else 1.0
    factors = np.array([regional_factor(cc, config) for cc in depot_countries])
    per_truck = np.maximum(c["min_transport_charge"], distance_km * trip_factor * c["cost_per_km"] * factors)
    return per_truck * trucks_needed(quantity, container_type, config)


def handling_cost(handling_eur_per_container: np.ndarray, quantity: int) -> np.ndarray:
    return np.nan_to_num(handling_eur_per_container, nan=0.0) * quantity
