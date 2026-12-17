"""Runs the whole workflow. Used by the CLI (main.py) and the dashboard (app.py)."""
from __future__ import annotations

import copy
import logging
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import data_cleaner as cleaner
from . import data_validator as validator
from .allocation_engine import STRATEGIES, AllocationResult, allocate, summarise
from .data_loader import load_inputs
from .distance_matrix import build_matrix
from .inventory_manager import Inventory

log = logging.getLogger("depotflow.pipeline")


@dataclass
class PipelineResult:
    requests: pd.DataFrame
    depots: pd.DataFrame
    inventory: pd.DataFrame
    matrix: np.ndarray
    quality: pd.DataFrame
    results: dict[str, AllocationResult] = field(default_factory=dict)
    main_strategy: str = "balanced"

    @property
    def main(self) -> AllocationResult:
        return self.results[self.main_strategy]

    def comparison(self) -> pd.DataFrame:
        return pd.DataFrame([summarise(r) for r in self.results.values()])


def prepare(config: dict, paths: dict[str, str | Path] | None = None):
    """Load, clean and validate the three inputs."""
    raw = load_inputs(config, paths)
    req, req_dups = cleaner.clean_requests(raw["requests"], config)
    dep, dep_dups = cleaner.clean_depots(raw["depots"], config)
    inv, inv_dups = cleaner.clean_inventory(raw["inventory"], config)

    req, req_bad = validator.validate_requests(req, config)
    dep, dep_bad = validator.validate_depots(dep, config)
    inv, inv_bad = validator.validate_inventory(inv, dep, config)
    quality = validator.quality_report([req_dups, req_bad, dep_dups, dep_bad, inv_dups, inv_bad])
    log.info("Valid records: %d requests, %d depots, %d inventory lines; %d issues",
             len(req), len(dep), len(inv), len(quality))
    return req, dep, inv, quality


def run(config: dict, paths: dict[str, str | Path] | None = None,
        strategies: list[str] | None = None) -> PipelineResult:
    config = copy.deepcopy(config)
    main_strategy = config["allocation"]["strategy"]
    strategies = list(dict.fromkeys([main_strategy] + list(strategies or [])))
    for s in strategies:
        if s not in STRATEGIES:
            raise ValueError(f"Unknown strategy '{s}'")

    req, dep, inv, quality = prepare(config, paths)
    matrix = build_matrix(req, dep)
    start_stock = Inventory(inv, dep, config["container_types"], config["cost"]["fx_to_eur"])

    out = PipelineResult(req, dep, inv, matrix, quality, main_strategy=main_strategy)
    for s in strategies:
        # every strategy starts from its own copy of the original stock
        out.results[s] = allocate(req, dep, matrix, start_stock.copy(), s, config)
    return out
