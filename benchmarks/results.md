# Benchmark results

Measured on: Linux-6.18.44-fc-v2771-x86_64-with-glibc2.39, Python 3.13.18, 2 CPU cores, NumPy 2.5.3.

## Distance matrix (Haversine)

| Customers x depots | Vectorised NumPy | Python loop | Speed-up |
| --- | --- | --- | --- |
| 1,000 x 100 | 1.7 ms | 1.45 s | 873x |
| 5,000 x 100 | 10.9 ms | 7.17 s | 656x |
| 20,000 x 200 | 99.5 ms | not run | |
| 100,000 x 500 | 1988.3 ms | not run | |

## Full pipeline (read Excel, clean, validate, distances, three strategies)

| Requests | Depots | Run time |
| --- | --- | --- |
| 1,000 | 100 | 0.7 s |
| 5,000 | 100 | 2.5 s |
| 20,000 | 100 | 7.7 s |

The pipeline time is dominated by reading the Excel files and by the per-request allocation loop, which has to run in order because every allocation changes the remaining stock.
