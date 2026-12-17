"""Normalises text, container types, numbers and dates. Does not drop rows except exact duplicates."""
from __future__ import annotations

import logging

import pandas as pd

log = logging.getLogger("depotflow.cleaner")

TEXT_COLUMNS = ["request_id", "customer_id", "location", "country", "city", "postal_code",
                "depot_id", "depot_name", "status", "currency", "priority", "supported_types"]


def normalise_container_type(value: object, config: dict) -> str | None:
    if pd.isna(value):
        return None
    text = str(value).strip().upper().replace("’", "'")
    aliases = {str(k).upper(): v for k, v in config["container_type_aliases"].items()}
    text = aliases.get(text, text)
    compact = text.replace(" ", "").replace("'", "")
    return aliases.get(compact, compact)


def _clean_text(df: pd.DataFrame) -> pd.DataFrame:
    for col in TEXT_COLUMNS:
        if col in df:
            df[col] = df[col].map(lambda v: " ".join(str(v).split()) if pd.notna(v) else None)
    if "city" in df:
        df["city"] = df["city"].map(lambda v: v.title() if isinstance(v, str) else v)
    if "country" in df:
        df["country"] = df["country"].str.upper()
    return df


def _drop_exact_duplicates(df: pd.DataFrame, name: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    data_cols = [c for c in df.columns if not c.startswith("source_")]
    dup_mask = df.duplicated(subset=data_cols, keep="first")
    removed = df[dup_mask].assign(issue="Exact duplicate row (kept the first one)", dataset=name)
    if len(removed):
        log.info("%s: removed %d exact duplicate rows", name, len(removed))
    return df[~dup_mask].copy(), removed


def clean_requests(df: pd.DataFrame, config: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = _clean_text(df.copy())
    df["container_type"] = df["container_type"].map(lambda v: normalise_container_type(v, config))
    for col in ("latitude", "longitude", "quantity"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["pickup_date"] = pd.to_datetime(df["pickup_date"], errors="coerce")
    df["priority"] = df["priority"].map(lambda v: v.title() if isinstance(v, str) else v)
    return _drop_exact_duplicates(df, "requests")


def clean_depots(df: pd.DataFrame, config: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = _clean_text(df.copy())
    for col in ("latitude", "longitude", "max_capacity"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["supported_types"] = df["supported_types"].map(
        lambda v: sorted({normalise_container_type(t, config) for t in str(v).split(",") if t.strip()})
        if pd.notna(v) else [])
    df["status"] = df["status"].map(lambda v: v.title() if isinstance(v, str) else v)
    df_hashable = df.assign(supported_types=df["supported_types"].map(tuple))
    _, removed = _drop_exact_duplicates(df_hashable, "depots")
    return df.loc[~df.index.isin(removed.index)].copy(), removed


def clean_inventory(df: pd.DataFrame, config: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = _clean_text(df.copy())
    df["container_type"] = df["container_type"].map(lambda v: normalise_container_type(v, config))
    for col in ("total_inventory", "available", "reserved", "handling_cost"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["currency"] = df["currency"].str.upper()
    df["updated_at"] = pd.to_datetime(df["updated_at"], errors="coerce")
    return _drop_exact_duplicates(df, "inventory")
