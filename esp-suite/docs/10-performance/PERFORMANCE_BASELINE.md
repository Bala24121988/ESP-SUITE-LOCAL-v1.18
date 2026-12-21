# Performance baseline

ENG-024 (December 18): 20 rounds, 16 clients, 12 tenants, 1.2M contacts; 19,200 HTTPS requests in 215.599 s, 2,400 held reservations and matching replays, no failures/dispatch. Integrity/FKs passed. Throughput per round 79.3-98.4 requests/s; worst round p95 customer/admin/API 556.80/33.13/395.84 ms; peak RSS 46,184 KiB. This is a separate larger workload, not a direct comparison to ENG-021 or production/soak acceptance. [Command, raw results and limits](../16-engineering-history/2026-12-18-capacity.md)

ENG-021 (December 18): 12 rounds, eight clients, 12 tenants, 120,000 contacts, 11,520 HTTPS requests in 96.305 seconds; 1,440 held reservations and matching replays, zero failures/dispatch, integrity and FK checks passed. Throughput 109.8-130.9 requests/s; worst per-round p95 customer/admin/API 125.00/23.89/141.30 ms. Initial backlog timeout resolved by explicit bounded queue of 32. This is a local measurement, not an approved production capacity or soak target. [Raw log](../09-testing/evidence/commercial-readiness/sustained-load.log) ? [Commands and failures](../16-engineering-history/2026-12-18-local-commercial-readiness.md)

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

## Contacts pagination optimization

On 2026-12-17 by 12:23 UTC / 18:23 IST, ENG-005 compared the previous `contact_page` from Git HEAD with the modified query in the same disposable Ubuntu WSL SQLite 3.45.1 database. The synthetic tenant had one million contacts with 100,000 withdrawn and 100 suppressed. Each row is the median of five calls per implementation on the same fixture. All rows, counts, filter values and page metadata matched.

| Query | Before | After | Matching rows |
| --- | ---: | ---: | ---: |
| First page | 268.71 ms | 41.05 ms | 1,000,000 |
| Last page | 523.79 ms | 98.98 ms | 1,000,000 |
| Substring search | 138.30 ms | 100.96 ms | 100 |
| Withdrawn | 325.67 ms | 136.73 ms | 99,900 |
| Suppressed | 479.91 ms | 382.83 ms | 100 |

The count uses the existing tenant index without joining suppressions when no consent filter is active. The page attaches suppression, profile and tag data after pagination. The count and page share a read snapshot. SQLite schema 16 and page size are unchanged. The direct-query measurement leaves representative concurrent HTTP and queue backpressure acceptance open. The first benchmark attempt exited 1 because its synthetic seed named the timestamp column `ts`. The corrected seed used `updated_at` and exited 0. [Contact query](../../suite_campaigns.py) · [Regression evidence](../09-testing/TEST_EVIDENCE_INDEX.md)

## Integrated loopback HTTPS workload

On 2026-12-17 by 12:25 UTC / 18:25 IST, the changed Contacts route passed the existing mixed HTTPS workload with larger fixture and request counts. In a disposable WSL loopback namespace, run `python3 -B -c "import measure_suite as m; m.CONTACTS=10000; m.PORTAL_READS=480; m.ADMIN_READS=240; m.NEW_SUBMISSIONS=120; m.main()"`. Exit 0. Twelve tenants and 120,000 contacts served 960 requests across four clients at 126.2 requests/s with zero failures. The run produced 120 distinct held reservations, 120 idempotent replays, and zero dispatch attempts. The p95 measurements were 58.50 ms for customer reads, 16.36 ms for admin reads, and 45.50 ms for API submissions and replays. Peak RSS was 37,060 KiB. This bounded workload leaves sustained capacity and backpressure acceptance open.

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
