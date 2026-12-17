import numpy as np
import pandas as pd
import pytest

from src.data_cleaner import clean_requests, normalise_container_type
from src.data_loader import find_header_row, map_columns
from src.data_validator import validate_requests


def raw_requests(rows):
    cols = ["request_id", "customer_id", "location", "country", "city", "postal_code", "latitude", "longitude",
            "container_type", "quantity", "pickup_date", "priority"]
    df = pd.DataFrame(rows, columns=cols)
    df["source_file"], df["source_sheet"], df["source_row"] = "x.xlsx", "S1", range(5, 5 + len(df))
    return df


GOOD = ["R1", "C1", "Cust", "de", "  hamburg ", "20095", 53.5, 10.0, "40hq", 2, "2026-12-20", "high"]


@pytest.mark.parametrize("raw,expected", [("40HQ", "40HC"), (" 40 hc", "40HC"), ("20'GP", "20GP"),
                                          ("20DV", "20GP"), ("45HC", "45HC"), (None, None)])
def test_container_type_normalisation(raw, expected, config):
    assert normalise_container_type(raw, config) == expected


def test_cleaning_normalises_text(config):
    df, _ = clean_requests(raw_requests([GOOD]), config)
    row = df.iloc[0]
    assert row["city"] == "Hamburg" and row["country"] == "DE" and row["priority"] == "High"
    assert row["container_type"] == "40HC"


def test_exact_duplicates_removed_and_reported(config):
    df, removed = clean_requests(raw_requests([GOOD, GOOD]), config)
    assert len(df) == 1 and len(removed) == 1


@pytest.mark.parametrize("field,value,reason", [
    ("latitude", np.nan, "Missing coordinates"),
    ("longitude", 250.0, "Coordinates out of range"),
    ("container_type", "53HC", "Unknown container type"),
    ("quantity", 0, "Quantity"),
    ("pickup_date", "not a date", "pickup date"),
])
def test_invalid_records_rejected_with_reason(field, value, reason, config):
    row = dict(zip(["request_id", "customer_id", "location", "country", "city", "postal_code", "latitude",
                    "longitude", "container_type", "quantity", "pickup_date", "priority"], GOOD))
    row[field] = value
    df, _ = clean_requests(raw_requests([list(row.values())]), config)
    valid, rejected = validate_requests(df, config)
    assert len(valid) == 0
    assert reason in rejected.iloc[0]["issue"]
    assert rejected.iloc[0]["source_row"] == 5


def test_conflicting_request_id_rejected(config):
    other = GOOD.copy()
    other[9] = 5  # same ID, different quantity
    df, _ = clean_requests(raw_requests([GOOD, other]), config)
    valid, rejected = validate_requests(df, config)
    assert len(valid) == 1 and "already used" in rejected.iloc[0]["issue"]


def test_header_row_found_below_intro_rows(config):
    raw = pd.DataFrame([["Customer pickup requests", None, None],
                        [None, None, None],
                        ["Request ID", "Latitude", "Longitude"],
                        ["R1", 53.5, 10.0]])
    aliases = {k: config["column_mappings"]["requests"][k] for k in ("request_id", "latitude", "longitude")}
    assert find_header_row(raw, aliases) == 2


def test_missing_column_raises(config):
    aliases = {"request_id": ["request id"], "quantity": ["quantity"]}
    with pytest.raises(ValueError, match="quantity"):
        map_columns(pd.DataFrame(columns=["Request ID", "Other"]), aliases)
