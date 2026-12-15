# Performance baseline

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-041 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

PERF-TC-001 measured the integrated Contacts data query directly in disposable SQLite using a single synthetic tenant. Each size used five sequential samples for each case. The filtered search returns 100 matches and one 50-row page. The first and last page include a full tenant count and return 50 rows. Python 3.15.2 and SQLite 3.53.4 on Windows, 2026-12-15.

| Contacts | First page median | Last page median | Substring search median | SQLite file |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 7.16 ms | 7.44 ms | 7.05 ms | 704,512 bytes |
| 10,000 | 14.89 ms | 20.50 ms | 13.78 ms | 1,957,888 bytes |
| 100,000 | 99.95 ms | 191.86 ms | 90.19 ms | 14,737,408 bytes |
| 1,000,000 | 845.98 ms | 1,871.66 ms | 761.58 ms | 143,114,240 bytes |

The endpoint uses a scoped count, substring search and offset pagination. The last-page call at one million contacts took about 1.87 s at the application query layer. [Integrated contact query](../../suite_campaigns.py#L98)

To reproduce, create a disposable suite with `open_workspace(..., demo=True)`. Insert granted contacts with sequential `bench-{number:07}@audience.example.test` addresses into `v18_consent` for `northstar`. Time five `contact_page` calls for page one, the last page and substring `bench-00000` at each size. Record medians, SQLite file size and result counts before growing the fixture. Record separate browser/end-to-end timings when capacity targets are agreed.

The contact query measurements exclude HTTP, rendering, overlapping tenants, campaign segmentation and transport. Current file sizes are 30,962 bytes CSS, 41,252 bytes editor JavaScript and 352,240 bytes Inter font before HTTP compression.

## Integrated loopback HTTPS workload

PERF-TC-002 ran at 14:19:40 IST on 2026-12-15 in a WSL Ubuntu 24.04 loopback-only namespace with Python 3.12.3 and OpenSSL 3.0.13. The checked-in benchmark used 12 tenants, 3,600 contacts, four concurrent clients and 480 requests. It measured 203.3 requests/s with no failed requests and 33,680 KiB peak RSS. The workload counted 60 distinct held reservations and 60 idempotent replays. Each reservation remained held with zero attempts.

| Operation | p95 |
| --- | ---: |
| Customer reads | 34.55 ms |
| Admin reads | 8.13 ms |
| API admission or retry | 28.84 ms |

Sustained queue throughput, delivery, backpressure, CPU profiling and operational capacity under approved targets remain TEST PENDING. [Existing mixed workload](../../measure_suite.py) · [Architecture](../ARCHITECTURE.md)

## Legacy previews

PERF-TC-003 ran the checked-in Windows-independent preview benchmark in the same WSL environment at 14:20:54 IST. Each portal completed 400 loopback HTTP reads across four clients with zero failures. Super Admin measured 779.1 requests/s and 5.54 ms p95. Customer measured 564.2 requests/s and 7.62 ms p95. The 24 concurrent local workflow retries recorded one event, one usage row, zero submissions and a verified rollback of the initial write. Peak RSS was 30,152 KiB. [Preview benchmark](../../measure_preview.py)

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
