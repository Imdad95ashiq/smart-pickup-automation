import copy
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.utils import load_config  # noqa: E402


@pytest.fixture
def config():
    return copy.deepcopy(load_config())


@pytest.fixture
def depots():
    # three depots on a line west of Hamburg; DEP-C inactive
    return pd.DataFrame({
        "depot_id": ["DEP-A", "DEP-B", "DEP-C"],
        "depot_name": ["A", "B", "C"],
        "country": ["DE", "DE", "DE"],
        "city": ["Hamburg", "Bremen", "Hannover"],
        "latitude": [53.55, 53.08, 52.38],
        "longitude": [9.99, 8.80, 9.73],
        "max_capacity": [500, 500, 500],
        "supported_types": [["20GP", "40HC"], ["20GP", "40GP", "40HC"], ["20GP", "40HC"]],
        "status": ["Active", "Active", "Inactive"],
    })


@pytest.fixture
def inventory_df():
    return pd.DataFrame({
        "depot_id": ["DEP-A", "DEP-A", "DEP-B", "DEP-B", "DEP-B", "DEP-C"],
        "container_type": ["20GP", "40HC", "20GP", "40GP", "40HC", "40HC"],
        "available": [5, 2, 10, 4, 10, 50],
        "handling_cost": [40.0, 50.0, 40.0, 45.0, 50.0, 10.0],
        "currency": ["EUR"] * 6,
    })


def make_requests(rows):
    df = pd.DataFrame(rows, columns=["request_id", "latitude", "longitude", "container_type", "quantity", "priority"])
    df["customer_id"] = "CUST-1"
    df["location"] = "Test Customer GmbH"
    df["city"] = "Hamburg"
    df["country"] = "DE"
    df["pickup_date"] = pd.Timestamp("2026-12-20")
    return df
