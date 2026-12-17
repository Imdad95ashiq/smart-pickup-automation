"""Checks every record and moves invalid ones to a rejected table with the reason."""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

log = logging.getLogger("depotflow.validator")


def valid_coordinates(lat: pd.Series, lon: pd.Series) -> pd.Series:
    return lat.between(-90, 90) & lon.between(-180, 180)


def _split(df: pd.DataFrame, reasons: pd.Series, name: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    bad = reasons != ""
    rejected = df[bad].assign(issue=reasons[bad].str.rstrip("; "), dataset=name)
    if bad.any():
        log.warning("%s: %d of %d records rejected", name, int(bad.sum()), len(df))
    return df[~bad].copy(), rejected


def _add(reasons: pd.Series, mask: pd.Series, text: str) -> pd.Series:
    return reasons.where(~mask, reasons + text + "; ")


def validate_requests(df: pd.DataFrame, config: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    r = pd.Series("", index=df.index)
    r = _add(r, df["request_id"].isna(), "Missing request ID")
    r = _add(r, df["latitude"].isna() | df["longitude"].isna(), "Missing coordinates")
    r = _add(r, df["latitude"].notna() & df["longitude"].notna()
             & ~valid_coordinates(df["latitude"], df["longitude"]), "Coordinates out of range")
    r = _add(r, ~df["container_type"].isin(config["container_types"]), "Unknown container type")
    r = _add(r, df["quantity"].isna() | (df["quantity"] <= 0) | (df["quantity"] % 1 != 0),
             "Quantity must be a whole number above 0")
    r = _add(r, df["pickup_date"].isna(), "Missing or invalid pickup date")
    r = _add(r, ~df["priority"].isin(config["priority_order"]), "Unknown priority")
    # same request ID twice with different content: keep the first, reject the rest
    r = _add(r, df["request_id"].notna() & df.duplicated("request_id", keep="first"),
             "Request ID already used by another row")
    valid, rejected = _split(df, r, "requests")
    valid["quantity"] = valid["quantity"].astype(int)
    return valid.reset_index(drop=True), rejected


def validate_depots(df: pd.DataFrame, config: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    r = pd.Series("", index=df.index)
    r = _add(r, df["depot_id"].isna(), "Missing depot ID")
    r = _add(r, df["latitude"].isna() | df["longitude"].isna(), "Missing coordinates")
    r = _add(r, df["latitude"].notna() & df["longitude"].notna()
             & ~valid_coordinates(df["latitude"], df["longitude"]), "Coordinates out of range")
    r = _add(r, df["max_capacity"].isna() | (df["max_capacity"] <= 0), "Invalid capacity")
    r = _add(r, df["depot_id"].notna() & df.duplicated("depot_id", keep="first"), "Duplicate depot ID")
    valid, rejected = _split(df, r, "depots")
    return valid.reset_index(drop=True), rejected


def validate_inventory(df: pd.DataFrame, depots: pd.DataFrame, config: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    r = pd.Series("", index=df.index)
    r = _add(r, ~df["depot_id"].isin(depots["depot_id"]), "Depot not in depot master (or rejected there)")
    r = _add(r, ~df["container_type"].isin(config["container_types"]), "Unknown container type")
    r = _add(r, df["available"].isna() | (df["available"] < 0), "Available stock missing or negative")
    r = _add(r, df["total_inventory"].notna() & df["available"].notna()
             & (df["available"] > df["total_inventory"]), "Available stock above total inventory")
    r = _add(r, df["handling_cost"].isna() | (df["handling_cost"] < 0), "Invalid handling cost")
    r = _add(r, ~df["currency"].isin(config["cost"]["fx_to_eur"]), "Currency without conversion rate")
    r = _add(r, df.duplicated(["depot_id", "container_type"], keep="first"),
             "Second stock line for the same depot and container type")
    valid, rejected = _split(df, r, "inventory")
    valid["available"] = valid["available"].astype(int)
    return valid.reset_index(drop=True), rejected


def quality_report(rejected: list[pd.DataFrame]) -> pd.DataFrame:
    """One table with every rejected or removed record, its source and the reason."""
    frames = [f for f in rejected if len(f)]
    if not frames:
        return pd.DataFrame(columns=["dataset", "source_file", "source_sheet", "source_row", "record_id", "issue"])
    out = []
    for f in frames:
        rid = f.get("request_id", f.get("depot_id", pd.Series(np.nan, index=f.index)))
        out.append(pd.DataFrame({
            "dataset": f["dataset"], "source_file": f["source_file"], "source_sheet": f["source_sheet"],
            "source_row": f["source_row"], "record_id": rid, "issue": f["issue"]}))
    return pd.concat(out, ignore_index=True)
