"""Builds the customer-to-depot distance matrix and the ranked depot lists."""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from .distance_calculator import haversine_matrix

log = logging.getLogger("depotflow.distance")


def build_matrix(requests: pd.DataFrame, depots: pd.DataFrame) -> np.ndarray:
    m = haversine_matrix(requests["latitude"].to_numpy(), requests["longitude"].to_numpy(),
                         depots["latitude"].to_numpy(), depots["longitude"].to_numpy())
    log.info("Distance matrix %d x %d calculated (%.1f MB)", m.shape[0], m.shape[1], m.nbytes / 1e6)
    return m


def matrix_frame(matrix: np.ndarray, requests: pd.DataFrame, depots: pd.DataFrame) -> pd.DataFrame:
    df = pd.DataFrame(np.round(matrix, 1), columns=depots["depot_id"].tolist())
    df.insert(0, "request_id", requests["request_id"].to_numpy())
    return df


def nearest_depots(matrix: np.ndarray, depots: pd.DataFrame, k: int = 5) -> pd.DataFrame:
    """The k nearest depots per request, by straight-line distance only (no stock check)."""
    k = min(k, matrix.shape[1])
    filled = np.where(np.isnan(matrix), np.inf, matrix)
    idx = np.argpartition(filled, k - 1, axis=1)[:, :k] if k < matrix.shape[1] else np.tile(np.arange(k), (len(matrix), 1))
    order = np.take_along_axis(filled, idx, axis=1).argsort(axis=1)
    idx = np.take_along_axis(idx, order, axis=1)
    ids = depots["depot_id"].to_numpy()
    out = {}
    for rank in range(k):
        out[f"depot_{rank + 1}"] = ids[idx[:, rank]]
        out[f"km_{rank + 1}"] = np.round(np.take_along_axis(filled, idx[:, rank:rank + 1], axis=1)[:, 0], 1)
    return pd.DataFrame(out)
