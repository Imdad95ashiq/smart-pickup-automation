"""Reads Excel workbooks, finds the header row and maps columns to the internal names."""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger("depotflow.loader")


def _norm(text: object) -> str:
    return " ".join(str(text).strip().lower().replace("_", " ").split())


def find_header_row(raw: pd.DataFrame, aliases: dict[str, list[str]], scan_rows: int = 25) -> int:
    """Returns the index of the row that matches the most known column names."""
    wanted = {_norm(a) for names in aliases.values() for a in names}
    best_row, best_hits = -1, 0
    for i in range(min(scan_rows, len(raw))):
        hits = sum(_norm(v) in wanted for v in raw.iloc[i].tolist() if pd.notna(v))
        if hits > best_hits:
            best_row, best_hits = i, hits
    if best_hits < max(2, len(aliases) // 2):
        raise ValueError(f"No header row found (best match: {best_hits} known columns)")
    return best_row


def map_columns(df: pd.DataFrame, aliases: dict[str, list[str]]) -> pd.DataFrame:
    """Renames columns to internal names and keeps only the mapped ones."""
    lookup = {_norm(a): field for field, names in aliases.items() for a in names}
    rename = {}
    for col in df.columns:
        field = lookup.get(_norm(col))
        if field and field not in rename.values():
            rename[col] = field
    missing = [f for f in aliases if f not in rename.values()]
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(missing)}")
    return df[list(rename)].rename(columns=rename)


def load_workbook(path: str | Path, aliases: dict[str, list[str]], sheets: list[str] | None = None) -> pd.DataFrame:
    """Reads every (or the chosen) worksheet and stacks them.

    Adds source_file, source_sheet and source_row so every record can be traced back.
    """
    path = Path(path)
    book = pd.read_excel(path, sheet_name=sheets if sheets else None, header=None, dtype=object)
    if isinstance(book, pd.DataFrame):
        book = {sheets[0] if sheets else "Sheet1": book}
    frames = []
    for sheet, raw in book.items():
        if raw.dropna(how="all").empty:
            log.info("%s / %s: empty sheet skipped", path.name, sheet)
            continue
        try:
            header = find_header_row(raw, aliases)
        except ValueError as exc:
            log.warning("%s / %s: skipped (%s)", path.name, sheet, exc)
            continue
        body = raw.iloc[header + 1:].copy()
        body.columns = raw.iloc[header].tolist()
        body = body.dropna(how="all")
        mapped = map_columns(body, aliases)
        mapped["source_file"] = path.name
        mapped["source_sheet"] = sheet
        mapped["source_row"] = body.index + 1  # Excel row number (1-based)
        frames.append(mapped)
        log.info("%s / %s: header in row %d, %d data rows", path.name, sheet, header + 1, len(mapped))
    if not frames:
        raise ValueError(f"{path.name}: no usable worksheet")
    return pd.concat(frames, ignore_index=True)


def load_inputs(config: dict, paths: dict[str, str | Path] | None = None) -> dict[str, pd.DataFrame]:
    """Loads requests, depots and inventory. `paths` overrides the files from the config."""
    from .utils import resolve

    maps = config["column_mappings"]
    files = paths or {
        "requests": resolve(config["input"]["pickup_requests"]),
        "depots": resolve(config["input"]["depot_master"]),
        "inventory": resolve(config["input"]["container_inventory"]),
    }
    return {name: load_workbook(files[name], maps[name]) for name in ("requests", "depots", "inventory")}
