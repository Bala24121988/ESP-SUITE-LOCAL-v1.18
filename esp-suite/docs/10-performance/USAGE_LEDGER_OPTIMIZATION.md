# SQLite usage ledger optimization

Measured 2026-12-15 IST on Windows 11, Python 3.15.2 and SQLite 3.53.4. `python -B measure_usage_ledger.py` created synthetic databases with 1K, 10K, 100K and 1M rows, cloned each baseline, and then upgraded the clone. The target tenant had approximately 1% or 80% of rows. Each matrix cell ran 30 four-window query samples, a 2,000-row insert transaction, and 80 distinct held HTTP admissions through four concurrent clients. All 1,280 admissions completed with zero busy or failed responses. Lock wait measures acquisition and lock-held time measures acquisition through commit. File-size growth estimates index allocation on this Windows SQLite build, which lacks `dbstat`. [Raw matrix](../09-testing/evidence/usage-ledger.csv) · [Harness](../../measure_usage_ledger.py)

| One million rows | Schema 14 | Schema 15 |
| --- | ---: | ---: |
| Even distribution HTTP p50 / p95 / p99 in ms | 1183 / 1371 / 1388 | 44 / 51 / 59 |
| Skewed distribution HTTP p50 / p95 / p99 in ms | 1286 / 1329 / 1341 | 308 / 316 / 320 |
| Even distribution median write-lock hold in ms | 294.9 | 7.9 |
| Skewed distribution median write-lock hold in ms | 318.8 | 73.5 |
| Even distribution admissions per second | 3.33 | 89.12 |
| Skewed distribution admissions per second | 3.10 | 13.02 |
| SQLite database size before added samples | 27,762,688 bytes | 51,855,360 bytes |
| Even distribution batch insert, 2,000 rows | 7.1 ms | 16.8 ms |
| Skewed distribution batch insert, 2,000 rows | 6.0 ms | 9.7 ms |

The quota plan changed from `SCAN v18_usage` to `SEARCH v18_usage USING COVERING INDEX v18_usage_tenant_ts_recipients (tenant=? AND ts>?)`. The skewed 30-day window still sums many matching entries. The single local run does not establish sustained capacity, proxy performance, migration duration on deployed storage, queue throughput, or recovery targets. Recheck disk headroom before an approved deployment. [Migration and rollback](../07-database/DATABASE_SCHEMA.md)
