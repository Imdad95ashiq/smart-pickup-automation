"""Generates a small synthetic data set, runs the CLI and checks the Excel report."""
import subprocess
import sys
from pathlib import Path

import openpyxl
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SHEETS = ["Executive Summary", "Pickup Recommendations", "Distance Matrix", "Top Alternative Depots",
          "Allocation Results", "Unfulfilled Requests", "Depot Inventory Overview",
          "Transportation Cost Analysis", "Data Quality Issues", "Processing Log"]


def test_cli_end_to_end(tmp_path):
    data = tmp_path / "data"
    subprocess.run([sys.executable, str(ROOT / "generate_sample_data.py"), "--requests", "400", "--depots", "60",
                    "--out", str(data)], check=True, cwd=ROOT)
    out = tmp_path / "out"
    proc = subprocess.run([sys.executable, str(ROOT / "main.py"), "--compare",
                           "--requests", str(data / "pickup_requests.xlsx"),
                           "--depots", str(data / "depot_master.xlsx"),
                           "--inventory", str(data / "container_inventory.xlsx"),
                           "--output-dir", str(out)], capture_output=True, text=True, cwd=ROOT)
    assert proc.returncode == 0, proc.stderr

    reports = list(out.glob("depotflow_report_*.xlsx"))
    assert len(reports) == 1
    wb = openpyxl.load_workbook(reports[0], read_only=True)
    assert wb.sheetnames == SHEETS

    recs = pd.read_excel(reports[0], sheet_name="Pickup Recommendations")
    allocs = pd.read_excel(reports[0], sheet_name="Allocation Results")
    inv = pd.read_excel(reports[0], sheet_name="Depot Inventory Overview")
    quality = pd.read_excel(reports[0], sheet_name="Data Quality Issues")

    assert recs["request_id"].is_unique
    assert (inv["available_end"] >= 0).all()
    assert (inv["allocated"] == inv["available_start"] - inv["available_end"]).all()
    # every allocated container appears in the allocation lines
    assert recs["allocated_qty"].sum() == allocs["allocated_qty"].sum()
    # the generator plants bad rows; they must be reported, not dropped silently
    assert len(quality) > 0 and quality["issue"].notna().all()
