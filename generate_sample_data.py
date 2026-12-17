"""Creates synthetic input workbooks in data/sample/.

Company names, customers, depots, stock and costs are invented. City coordinates are
public, approximate city-centre values. The data deliberately contains problems the
pipeline has to handle: duplicates, missing values, invalid coordinates, mixed container
type spellings, inactive depots and depots with too little stock.

    python generate_sample_data.py              # 5,000 requests, 100 depots
    python generate_sample_data.py --requests 20000
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

# (city, country code, latitude, longitude, local currency)
CITIES = [
    ("Hamburg", "DE", 53.551, 9.994, "EUR"), ("Bremen", "DE", 53.079, 8.802, "EUR"),
    ("Berlin", "DE", 52.520, 13.405, "EUR"), ("Hannover", "DE", 52.376, 9.732, "EUR"),
    ("Duisburg", "DE", 51.435, 6.763, "EUR"), ("Cologne", "DE", 50.938, 6.960, "EUR"),
    ("Frankfurt", "DE", 50.110, 8.682, "EUR"), ("Stuttgart", "DE", 48.776, 9.183, "EUR"),
    ("Munich", "DE", 48.137, 11.576, "EUR"), ("Nuremberg", "DE", 49.452, 11.077, "EUR"),
    ("Leipzig", "DE", 51.340, 12.375, "EUR"), ("Rotterdam", "NL", 51.924, 4.478, "EUR"),
    ("Amsterdam", "NL", 52.368, 4.904, "EUR"), ("Antwerp", "BE", 51.219, 4.402, "EUR"),
    ("Brussels", "BE", 50.850, 4.352, "EUR"), ("Le Havre", "FR", 49.494, 0.108, "EUR"),
    ("Paris", "FR", 48.857, 2.352, "EUR"), ("Lyon", "FR", 45.764, 4.836, "EUR"),
    ("Marseille", "FR", 43.296, 5.370, "EUR"), ("Bordeaux", "FR", 44.838, -0.579, "EUR"),
    ("Barcelona", "ES", 41.385, 2.173, "EUR"), ("Valencia", "ES", 39.470, -0.376, "EUR"),
    ("Madrid", "ES", 40.417, -3.704, "EUR"), ("Algeciras", "ES", 36.131, -5.454, "EUR"),
    ("Lisbon", "PT", 38.722, -9.139, "EUR"), ("Porto", "PT", 41.158, -8.629, "EUR"),
    ("Genoa", "IT", 44.405, 8.946, "EUR"), ("Milan", "IT", 45.464, 9.190, "EUR"),
    ("La Spezia", "IT", 44.103, 9.824, "EUR"), ("Naples", "IT", 40.852, 14.268, "EUR"),
    ("Trieste", "IT", 45.650, 13.777, "EUR"), ("Vienna", "AT", 48.208, 16.373, "EUR"),
    ("Linz", "AT", 48.306, 14.286, "EUR"), ("Zurich", "CH", 47.377, 8.541, "CHF"),
    ("Basel", "CH", 47.560, 7.589, "CHF"), ("Prague", "CZ", 50.076, 14.438, "CZK"),
    ("Brno", "CZ", 49.195, 16.607, "CZK"), ("Warsaw", "PL", 52.230, 21.012, "PLN"),
    ("Gdansk", "PL", 54.352, 18.646, "PLN"), ("Poznan", "PL", 52.406, 16.925, "PLN"),
    ("Budapest", "HU", 47.498, 19.040, "HUF"), ("Bucharest", "RO", 44.427, 26.103, "RON"),
    ("Constanta", "RO", 44.160, 28.634, "RON"), ("Copenhagen", "DK", 55.676, 12.568, "DKK"),
    ("Aarhus", "DK", 56.163, 10.204, "DKK"), ("Gothenburg", "SE", 57.709, 11.975, "SEK"),
    ("Stockholm", "SE", 59.329, 18.069, "SEK"), ("Oslo", "NO", 59.913, 10.752, "NOK"),
    ("Felixstowe", "GB", 51.962, 1.351, "GBP"), ("Southampton", "GB", 50.910, -1.404, "GBP"),
]

TYPES = ["20GP", "40GP", "40HC", "45HC"]
TYPE_WEIGHTS = [0.35, 0.25, 0.32, 0.08]
MESSY_TYPES = {"20GP": ["20GP", "20 GP", "20'GP", "20DV"], "40GP": ["40GP", "40 GP", "40DV"],
               "40HC": ["40HC", "40HQ", "40 HC", " 40hc"], "45HC": ["45HC", "45HQ"]}
COMPANY_WORDS = ["Nordic", "Alpine", "Baltic", "Atlantic", "Rhine", "Danube", "Iberia", "Adria",
                 "Euro", "Central", "Harbor", "Delta", "Summit", "Vista", "Pioneer", "Granite"]
COMPANY_TYPES = ["Trading", "Foods", "Logistics", "Textiles", "Machinery", "Chemicals",
                 "Electronics", "Furniture", "Paper", "Auto Parts"]


def postal_code(rng: np.random.Generator, country: str) -> str:
    if country in {"DE", "IT", "ES", "FR"}:
        return f"{rng.integers(10000, 99999):05d}"
    if country in {"NL"}:
        return f"{rng.integers(1000, 9999)} {chr(65 + rng.integers(26))}{chr(65 + rng.integers(26))}"
    if country in {"PL"}:
        return f"{rng.integers(10, 99)}-{rng.integers(100, 999)}"
    if country in {"GB"}:
        return f"{chr(65 + rng.integers(26))}{chr(65 + rng.integers(26))}{rng.integers(1, 20)} {rng.integers(1, 9)}XX"
    return f"{rng.integers(1000, 9999)}"


def make_depots(rng: np.random.Generator, n: int) -> pd.DataFrame:
    rows = []
    for i in range(n):
        city, cc, lat, lon, _ = CITIES[i % len(CITIES)]
        supported = sorted(rng.choice(TYPES, size=rng.integers(2, 5), replace=False),
                           key=TYPES.index)
        status = rng.choice(["Active", "Active", "Active", "Active", "Active", "Active",
                             "Inactive", "Maintenance"])
        rows.append({
            "Depot ID": f"DEP-{i + 1:03d}",
            "Depot Name": f"{city} {rng.choice(['North', 'South', 'Port', 'Rail', 'East', 'West'])} Depot",
            "Country": cc, "City": city, "Postal Code": postal_code(rng, cc),
            "Latitude": round(lat + rng.normal(0, 0.05), 5),
            "Longitude": round(lon + rng.normal(0, 0.05), 5),
            "Maximum Capacity": int(rng.integers(150, 1200)),
            "Supported Container Types": ", ".join(supported),
            "Operational Status": status,
        })
    df = pd.DataFrame(rows)
    df.loc[7, "Latitude"] = 123.4           # invalid latitude
    df.loc[42, "Longitude"] = np.nan        # missing longitude
    return df


def make_inventory(rng: np.random.Generator, depots: pd.DataFrame) -> pd.DataFrame:
    currency = {c[1]: c[4] for c in CITIES}
    base_handling = {"20GP": 35.0, "40GP": 45.0, "40HC": 48.0, "45HC": 60.0}
    rows = []
    stamp = datetime(2026, 12, 14, 6, 0)
    for _, d in depots.iterrows():
        cur = currency[d["Country"]]
        for t in d["Supported Container Types"].split(", "):
            total = int(rng.integers(20, 420))
            reserved = int(rng.integers(0, max(1, total // 3)))
            fx = {"EUR": 1, "CHF": 0.95, "GBP": 0.85, "PLN": 4.3, "CZK": 25, "SEK": 11.4,
                  "NOK": 11.6, "DKK": 7.45, "HUF": 400, "RON": 5.0}[cur]
            rows.append({
                "Depot ID": d["Depot ID"], "Container Type": t,
                "Total Inventory": total, "Available Containers": total - reserved,
                "Reserved Containers": reserved,
                "Handling Cost": round(base_handling[t] * rng.uniform(0.8, 1.3) * fx, 2),
                "Currency": cur,
                "Inventory Update Timestamp": stamp + timedelta(minutes=int(rng.integers(0, 600))),
            })
    df = pd.DataFrame(rows)
    # problems to catch
    df.loc[3, "Available Containers"] = -4                          # negative stock
    df.loc[11, "Available Containers"] = df.loc[11, "Total Inventory"] + 50  # more than total
    df.loc[20, "Depot ID"] = "DEP-999"                              # unknown depot
    # several depots with almost no stock, so some requests cannot be served
    low = rng.choice(len(df), size=len(df) // 10, replace=False)
    df.loc[low, "Available Containers"] = rng.integers(0, 3, size=len(low))
    df.loc[low, "Total Inventory"] = df.loc[low, "Available Containers"] + df.loc[low, "Reserved Containers"]
    return df


def make_requests(rng: np.random.Generator, n: int) -> pd.DataFrame:
    customers = [f"{rng.choice(COMPANY_WORDS)} {rng.choice(COMPANY_TYPES)} {rng.choice(['GmbH', 'BV', 'SA', 'SRL', 'AB', 'Ltd', 'Sp. z o.o.'])}"
                 for _ in range(max(50, n // 15))]
    city_idx = rng.integers(0, len(CITIES), size=n)
    start = date(2026, 12, 15)
    rows = []
    for i in range(n):
        city, cc, lat, lon, _ = CITIES[city_idx[i]]
        t = rng.choice(TYPES, p=TYPE_WEIGHTS)
        cust = int(rng.integers(0, len(customers)))
        rows.append({
            "Request ID": f"REQ-{i + 1:06d}",
            "Customer ID": f"CUST-{cust + 1:04d}",
            "Customer Location": customers[cust],
            "Country": cc, "City": city, "Postal Code": postal_code(rng, cc),
            "Latitude": round(lat + rng.normal(0, 0.35), 5),
            "Longitude": round(lon + rng.normal(0, 0.45), 5),
            "Required Container Type": rng.choice(MESSY_TYPES[t]),
            "Required Quantity": int(rng.choice([1, 1, 1, 2, 2, 3, 4, 5, 8, 12])),
            "Pickup Date": start + timedelta(days=int(rng.integers(0, 21))),
            "Request Priority": rng.choice(["High", "Medium", "Medium", "Low", "Low"]),
        })
    df = pd.DataFrame(rows)

    k = max(5, n // 250)
    bad = rng.choice(n, size=k * 5, replace=False)
    df.loc[bad[:k], "Latitude"] = np.nan                                  # missing coordinate
    df.loc[bad[k:2 * k], "Longitude"] = rng.uniform(200, 400, size=k)     # impossible coordinate
    df.loc[bad[2 * k:3 * k], "Required Container Type"] = "53HC"          # unknown type
    df.loc[bad[3 * k:4 * k], "Required Quantity"] = 0                     # invalid quantity
    df.loc[bad[4 * k:5 * k], "City"] = "  " + df.loc[bad[4 * k:5 * k], "City"].str.upper() + " "  # messy text
    # exact duplicates and a few requests far away from every depot
    dupes = df.sample(n=k, random_state=1)
    far = df.sample(n=max(3, k // 3), random_state=2).copy()
    far["Request ID"] = [f"REQ-{n + i + 1:06d}" for i in range(len(far))]
    far["Latitude"], far["Longitude"], far["City"] = 64.15, -21.94, "Reykjavik"
    far["Country"] = "IS"
    return pd.concat([df, dupes, far], ignore_index=True)


def write_with_intro(df_by_sheet: dict[str, pd.DataFrame], path: Path, title: str) -> None:
    """Writes each sheet with a few introductory rows above the header, like real exports."""
    with pd.ExcelWriter(path, engine="xlsxwriter") as xl:
        for sheet, df in df_by_sheet.items():
            df.to_excel(xl, sheet_name=sheet, index=False, startrow=3)
            ws = xl.sheets[sheet]
            ws.write(0, 0, title)
            ws.write(1, 0, f"Export created {datetime(2026, 12, 15, 6, 30):%d.%m.%Y %H:%M} (synthetic data)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", type=int, default=5000)
    parser.add_argument("--depots", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", default=str(Path(__file__).parent / "data" / "sample"))
    args = parser.parse_args()

    rng = np.random.default_rng(args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    depots = make_depots(rng, args.depots)
    inventory = make_inventory(rng, depots)
    requests = make_requests(rng, args.requests)
    half = len(requests) // 2

    write_with_intro({"Requests Week 51-52": requests.iloc[:half],
                      "Requests Week 1-2": requests.iloc[half:]},
                     out / "pickup_requests.xlsx", "Customer pickup requests")
    write_with_intro({"Depots": depots}, out / "depot_master.xlsx", "Depot master data")
    write_with_intro({"Inventory": inventory}, out / "container_inventory.xlsx", "Container inventory")
    print(f"Wrote {len(requests)} request rows, {len(depots)} depots, {len(inventory)} inventory rows to {out}")


if __name__ == "__main__":
    main()
