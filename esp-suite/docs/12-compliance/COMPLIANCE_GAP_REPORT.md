# Compliance gap assessment

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-027 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

Sources checked 2026-12-15. Application source demonstrates consent state, suppressions and a local HTTPS one-click flow. Hosted implementation and legal applicability remain open.

| Area | Requirement and gap |
| --- | --- |
| EU GDPR and electronic marketing | Review lawful basis and transparency, access/erasure and retention, objections to marketing, processor contracts and the ePrivacy direct marketing rules as implemented in each country. The export's tenant reports are operational message reports. Establish a data-subject workflow, deletion and suppression retention policy. [GDPR](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32016R0679) · [ePrivacy Directive](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32002L0058) |
| US CAN-SPAM | Review truthful routing and subjects, required identification and postal address, opt-out and required honoring of requests. Validate the operator's controls and the final rendered content at the delivery boundary. [FTC guide](https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business) |
| Canada CASL | Review applicable consent, sender identification, unsubscribe and records for proving consent. Demo confirmation and recorded source need operational review, including evidence for imported contacts. [CRTC guidance](https://crtc.gc.ca/eng/com500/faq500.htm) |
| India DPDP | Review which staged commencement provisions apply, notice, consent, rights/grievance, processors, security and retention with counsel. [MeitY DPDP Rules and enforcement timeline](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025) |
| Mailbox-provider requirements | Verify SPF/DKIM, DMARC alignment, DNS, transport TLS where required, complaint rate and required one-click/unsubscribe behavior under the actual sender profile. [Gmail sender guidelines](https://support.google.com/mail/answer/81126?hl=en) · [Yahoo sender practices](https://senders.yahooinc.com/best-practices/?authuser=0) · [RFC 8058](https://www.rfc-editor.org/rfc/rfc8058) |

Before commercial acceptance, a compliance owner should approve jurisdictions, consent evidence standards, suppression retention, acceptable use and abuse response, sender content rules, and policies for subprocessors, privacy requests and payment records. Track this under ENG-008.

For product gap comparisons, the current suite supports audience rules, templates, scheduling and a basic event workflow. Review richer targeting, journey design and channel orchestration against the vendors' documented features. [Mailchimp features](https://mailchimp.com/features/) · [Brevo features](https://www.brevo.com/features/) · [ActiveCampaign automation](https://www.activecampaign.com/platform/marketing-automation)

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
