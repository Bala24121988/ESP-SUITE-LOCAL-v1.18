# Commercial RC3 remediation tracker

Baseline on 2026-12-15 IST is local export commit `34481a43da3da0d846a0300c6162ba660d801342`, schema 14, and 13 matching source pins. The local Git import does not establish deployed provenance. [Integration evidence](../16-engineering-history/2026-12-15-rc3-integration.md)

| Batch | Scope | Evidence |
| --- | --- | --- |
| A | Source identity, historical acceptance, defect reproduction | Baseline verified and four reported issues reproduced. [Defect register](MASTER_DEFECT_REGISTER.md) |
| B | Classify held mail explicitly and verify stored MIME | ESP-EMAIL-001 verified locally, deployed DKIM open. |
| C | Reconcile unordered test refunds and preserve AI credit integrity | ESP-BILLING-001, ESP-BILLING-002 and ESP-AI-001 verified locally. |
| D | Migrate and measure the tenant usage index | ESP-DB-001 verified locally. [Benchmark](../10-performance/USAGE_LEDGER_OPTIMIZATION.md) |
| E | Review trust, tenant, renderer and transaction boundaries | Inspected local paths and recorded the remaining assurance. [Security record](../06-security/REMEDIATION_SECURITY_AUDIT.md) |
| F and G | Browser smoke, packaged verification, migration and handoff | Browser and local release checks passed. Postal and external gates remain open. [Verification](../09-testing/REMEDIATION_VERIFICATION.md) |

Release identity stays Commercial RC3. Local checks use synthetic data, loopback and provider fixtures. Live infrastructure, transport, billing and production acceptance remain under their existing approval gates.
