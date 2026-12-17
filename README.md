# DepotFlow – Container Depot Allocation & Distance Matrix Automation

Python tool that decides which depot a customer should pick up empty containers from. It reads Excel files, cleans and checks the data, calculates a customer-to-depot distance matrix with the Haversine formula, allocates stock with three different strategies and writes a formatted Excel report. A Streamlit dashboard sits on top for interactive use.

> **Portfolio project.** I built this on my own as an independent demonstration. It is inspired by distance-matrix and depot-allocation work I did in Excel and Python as a working student in container logistics. It contains no employer code, data, rates, depot IDs or rules: all companies, customers, stock levels and costs are synthetic, and city coordinates are public approximate values. Inventory tracking, cost optimisation, weighted scoring, split allocation, the dashboard and CI are extensions I added for this portfolio version.

![Dashboard map](screenshots/01_map.png)

## The business problem

Shipping lines keep empty containers in depots all over Europe. When a customer needs containers, a planner has to find a depot that is close, has the right container type in stock, is operating, and does not make the trip too expensive. Doing this by hand in Excel means looking up coordinates, comparing distances one by one and keeping track of stock that changes with every booking. It is slow, hard to check and does not scale to thousands of requests.

## What DepotFlow does

```mermaid
flowchart LR
    A[pickup_requests.xlsx] --> L[Load<br/>find header row<br/>map columns]
    B[depot_master.xlsx] --> L
    C[container_inventory.xlsx] --> L
    L --> Q[Clean & validate<br/>rejected rows kept with reason]
    Q --> D[Haversine distance matrix<br/>NumPy, vectorised]
    D --> E{Allocation engine}
    E -->|nearest| R1[Result]
    E -->|cost| R2[Result]
    E -->|balanced| R3[Result]
    R1 & R2 & R3 --> X[Excel report<br/>10 sheets]
    R1 & R2 & R3 --> S[Streamlit dashboard<br/>map, filters, download]
```

1. **Load** every worksheet of the three workbooks, find the header row automatically (the sample files have title rows above it) and map column names through `config/settings.yaml`.
2. **Clean**: trim and normalise text, unify container type spellings (`40HQ`, `40 hc` → `40HC`), convert numbers and dates, remove exact duplicates.
3. **Validate**: missing or impossible coordinates, unknown container types, zero quantities, bad dates, reused request IDs, negative stock, stock above total, unknown depots, currencies without a conversion rate. Nothing is dropped silently: every rejected row is listed with file, sheet, Excel row and reason.
4. **Distance matrix**: great-circle distance from every customer to every depot in one NumPy operation, plus the five nearest depots per customer.
5. **Allocate** with the chosen strategy and update stock after every booking.
6. **Report** to Excel and show the results in the dashboard.

## Allocation rules

A depot is **eligible** for a request when it is active, supports the container type, has valid coordinates and lies within the maximum distance (default 300 km). Requests are handled in a fixed order (priority High → Low, then pickup date, then request ID), so the same input always gives the same result.

| Strategy | Picks the eligible depot with... |
| --- | --- |
| `nearest` | the shortest distance and enough stock |
| `cost` | the lowest estimated total cost (transport + handling) |
| `balanced` | the lowest weighted score: 0.5 × distance + 0.3 × cost + 0.2 × stock shortage (all scaled 0–1, weights configurable) |

Ties are broken by shorter distance, then depot ID. If no single depot has enough stock and `allow_split` is on, the request is served from several depots in strategy order; otherwise it is reported as unfulfilled with the exact reason (no depot in range, no active depot, type not supported, no stock left). Stock can never go below zero. To compare strategies fairly, each one starts from its own copy of the original stock.

## Cost model

All figures are **fictional estimates in EUR**, set in `config/settings.yaml`:

```
trucks         = ceil(quantity / containers per truck)      # 2 x 20GP or 1 x 40' per truck
transport cost = max(minimum charge, km x 2 x EUR/km x regional factor) x trucks   # round trip
handling cost  = depot handling fee per container (converted to EUR) x quantity
```

Depot handling fees come in local currencies (CHF, PLN, SEK, ...) and are converted with the illustrative rates in the config; currencies are never mixed without conversion. "Estimated saving" compares the chosen depot with a configurable baseline (default: simply taking the nearest eligible depot). It is a modelled number, not a realised saving.

**Distances are straight-line, not road distances.** Road distance is usually noticeably longer. `src/distance_calculator.py` has a `RoadDistanceProvider` interface where a routing service could be added; the project itself runs without any external service.

## Excel report

`output/depotflow_report_<strategy>_<timestamp>.xlsx` with frozen headers, filters, currency formats, colour-coded status and charts:

| Sheet | Content |
| --- | --- |
| Executive Summary | key figures, strategy comparison, chart |
| Pickup Recommendations | one row per request: depot, distance, stock before, allocated quantity, costs, alternatives, status, reason |
| Distance Matrix | every customer to every depot in km, colour scale (split into several sheets if larger than Excel allows) |
| Top Alternative Depots | five nearest depots per request |
| Allocation Results | one row per request and depot (split allocations have several) |
| Unfulfilled Requests | unfulfilled and partly served requests with reasons |
| Depot Inventory Overview | stock before, allocated, after, utilisation |
| Transportation Cost Analysis | cost by depot country, chart |
| Data Quality Issues | every removed or rejected record with source and reason |
| Processing Log | what happened in which step |

A sample report from a 1,000-request run is in [`docs/sample_report_1000_requests.xlsx`](docs/sample_report_1000_requests.xlsx).

## Dashboard

```
streamlit run app.py
```

Upload your own three files or use the sample data, choose strategy, maximum distance, cost assumptions, score weights and split allocation, then run. Tabs: map of customers, depots and assignments; searchable allocation table; depot analytics; strategy comparison; data quality. The Excel report can be downloaded from the sidebar.

| | |
| --- | --- |
| ![Allocations](screenshots/02_allocations.png) | ![Depots](screenshots/03_depots.png) |
| ![Strategy comparison](screenshots/04_comparison.png) | ![Data quality](screenshots/05_data_quality.png) |

*The screenshots were taken in an offline environment, so the map shows no background tiles. With internet access the map has a light base map.*

## Installation and usage

```
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python generate_sample_data.py                 # 5,000 requests, 100 depots (seed 42)
python main.py                                 # balanced strategy
python main.py --strategy cost --compare       # cost strategy, compare all three
python main.py --max-distance 200 --no-split
python main.py --requests my_requests.xlsx --depots my_depots.xlsx --inventory my_stock.xlsx
```

Example run on the sample data (balanced strategy, all three compared):

| Strategy | Fully allocated | Unfulfilled | Success rate | Avg km / container | Avg EUR / container |
| --- | --- | --- | --- | --- | --- |
| balanced | 4,308 | 602 | 87.5 % | 94.2 | 307.35 |
| nearest | 4,309 | 603 | 87.5 % | 93.9 | 307.80 |
| cost | 4,305 | 609 | 87.4 % | 94.5 | 305.37 |

Most unfulfilled requests in the sample are deliberate: the generator creates depots with almost no stock, inactive depots and customers outside the 300 km range.

## Tests

```
pytest
```

42 tests cover the Haversine formula (known distance, identical points, symmetry, invalid and missing coordinates), header detection and column mapping, cleaning and every validation rule, cost formulas, all three strategies, stock never going negative, inactive depots, incompatible types, maximum distance, split and partial allocation, priority order, independent stock per strategy, and an end-to-end CLI run that checks the Excel report. GitHub Actions runs them on every push.

## Benchmarks

Measured with `python benchmarks/benchmark.py` on a 2-core Linux cloud machine (Python 3.13); see [`benchmarks/results.md`](benchmarks/results.md):

| Customers x depots | Vectorised NumPy | Plain Python loop |
| --- | --- | --- |
| 1,000 x 100 | 1.7 ms | 1.45 s |
| 5,000 x 100 | 10.9 ms | 7.17 s |
| 100,000 x 500 | 2.0 s | not run |

The full pipeline (read Excel, clean, validate, distances, three strategies) took 0.7 s for 1,000 requests, 2.5 s for 5,000 and 7.7 s for 20,000. Your numbers will differ by machine.

## Project structure

```
smart-pickup-automation/
├── app.py                  Streamlit dashboard
├── main.py                 command line entry point
├── generate_sample_data.py synthetic input workbooks
├── config/settings.yaml    column mappings, rules, costs
├── src/
│   ├── data_loader.py      header detection, column mapping, provenance
│   ├── data_cleaner.py     normalisation, exact duplicates
│   ├── data_validator.py   rules, rejected records with reasons
│   ├── distance_calculator.py  Haversine (NumPy)
│   ├── distance_matrix.py  matrix and nearest depots
│   ├── inventory_manager.py    stock per depot and type
│   ├── cost_calculator.py  transport and handling cost
│   ├── allocation_engine.py    strategies, split allocation, reasons
│   ├── pipeline.py         runs the steps in order
│   ├── report_generator.py Excel workbook
│   └── utils.py            config and logging
├── data/sample/            synthetic inputs
├── docs/                   sample report
├── tests/                  pytest
├── benchmarks/             benchmark script and results
├── screenshots/
└── .github/workflows/      CI
```

## Limitations

- Straight-line distances only; road distance, tolls and ferries are not modelled.
- Allocation is greedy in priority order. It is fast and easy to explain, but it is not a global optimum over all requests; a linear-programming model could do better on cost.
- Costs, exchange rates and regional factors are invented for the demo.
- Depot capacity is stored and validated but not used as a constraint, because pickups reduce depot stock rather than add to it.

## Possible next steps

- Road distances through an OSRM or GraphHopper server
- Global cost optimisation with linear programming (e.g. PuLP)
- Pickup time windows and depot opening hours
- Scheduled runs that email the report every morning

## License

MIT
