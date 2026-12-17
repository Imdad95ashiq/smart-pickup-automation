"""Keeps track of available stock per depot and container type during allocation."""
from __future__ import annotations

import numpy as np
import pandas as pd


class Inventory:
    """Stock as a (depots x container types) array so a whole row can be checked at once."""

    def __init__(self, inventory: pd.DataFrame, depots: pd.DataFrame, types: list[str], fx: dict[str, float]):
        self.depot_ids = depots["depot_id"].tolist()
        self.types = list(types)
        d_index = {d: i for i, d in enumerate(self.depot_ids)}
        t_index = {t: j for j, t in enumerate(self.types)}
        self.available = np.zeros((len(self.depot_ids), len(self.types)), dtype=np.int64)
        self.handling_eur = np.full((len(self.depot_ids), len(self.types)), np.nan)
        for row in inventory.itertuples(index=False):
            i, j = d_index.get(row.depot_id), t_index.get(row.container_type)
            if i is None or j is None:
                continue
            self.available[i, j] = int(row.available)
            self.handling_eur[i, j] = float(row.handling_cost) * fx[row.currency]
        self.initial = self.available.copy()

    def copy(self) -> "Inventory":
        clone = object.__new__(Inventory)
        clone.depot_ids, clone.types = self.depot_ids, self.types
        clone.available, clone.initial = self.initial.copy(), self.initial.copy()
        clone.handling_eur = self.handling_eur
        return clone

    def column(self, container_type: str) -> int:
        return self.types.index(container_type)

    def take(self, depot: int, type_col: int, qty: int) -> None:
        if qty > self.available[depot, type_col]:
            raise ValueError("Allocation would exceed available stock")
        self.available[depot, type_col] -= qty

    def overview(self) -> pd.DataFrame:
        rows = []
        for i, d in enumerate(self.depot_ids):
            for j, t in enumerate(self.types):
                if self.initial[i, j] == 0 and np.isnan(self.handling_eur[i, j]):
                    continue
                start, left = int(self.initial[i, j]), int(self.available[i, j])
                rows.append({"depot_id": d, "container_type": t, "available_start": start,
                             "allocated": start - left, "available_end": left,
                             "utilisation_pct": round(100 * (start - left) / start, 1) if start else 0.0})
        return pd.DataFrame(rows)
