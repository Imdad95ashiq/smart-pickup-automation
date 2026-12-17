"""Great-circle (straight-line) distances with the Haversine formula, vectorised with NumPy.

These are not road distances. Road distance is usually 20-40 % longer; a routing API can be
plugged in through `RoadDistanceProvider` without changing the rest of the pipeline.
"""
from __future__ import annotations

from typing import Protocol

import numpy as np

EARTH_RADIUS_KM = 6371.0088  # mean Earth radius


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance in km between two points."""
    return float(haversine_matrix(np.array([lat1]), np.array([lon1]), np.array([lat2]), np.array([lon2]))[0, 0])


def haversine_matrix(lat_a: np.ndarray, lon_a: np.ndarray, lat_b: np.ndarray, lon_b: np.ndarray) -> np.ndarray:
    """Distance in km from every point in A to every point in B, shape (len(A), len(B)).

    Invalid or missing coordinates give NaN in their row or column.
    """
    lat_a, lon_a, lat_b, lon_b = (np.asarray(x, dtype=np.float64) for x in (lat_a, lon_a, lat_b, lon_b))
    bad_a = ~((np.abs(lat_a) <= 90) & (np.abs(lon_a) <= 180))
    bad_b = ~((np.abs(lat_b) <= 90) & (np.abs(lon_b) <= 180))

    phi_a, phi_b = np.radians(lat_a)[:, None], np.radians(lat_b)[None, :]
    d_phi = phi_b - phi_a
    d_lambda = np.radians(lon_b)[None, :] - np.radians(lon_a)[:, None]
    h = np.sin(d_phi / 2) ** 2 + np.cos(phi_a) * np.cos(phi_b) * np.sin(d_lambda / 2) ** 2
    dist = 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))

    dist[bad_a, :] = np.nan
    dist[:, bad_b] = np.nan
    return dist


class RoadDistanceProvider(Protocol):
    """Optional extension point for a routing service (OSRM, GraphHopper, ...)."""

    def distance_km(self, lat_a: np.ndarray, lon_a: np.ndarray, lat_b: np.ndarray, lon_b: np.ndarray) -> np.ndarray:
        ...
