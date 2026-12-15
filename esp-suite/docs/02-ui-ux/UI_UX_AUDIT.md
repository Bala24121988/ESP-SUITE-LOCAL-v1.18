# Portal UI and design-system audit

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-022 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

The shared stylesheet defines Inter, light surfaces, ink, muted text, indigo actions, navigation rail, border and shadow tokens. The server-rendered shells provide navigation and current-page states. The CSS provides focus treatments, a skip link, scrollable table wrappers and responsive layouts. The editor has editable block cards, keyboard ordering, device previews and a three-pane desktop layout that reflows at narrower widths. [Shared CSS](../../static/admin.css) · [Editor JavaScript](../../static/template-editor.js) · [Architecture](../ARCHITECTURE.md)

The Windows runner verified 13 signed-in HTML responses across both portals. UI-0001 restores the shared delivery-report empty state. CSV dates and counts are preserved. Desktop Chrome exposed labeled controls on Customer Workspace sign-in, demo registration and Super Admin sign-in. Keyboard traversal, validation error announcements, touch drag-and-drop, zoom, contrast and the broader rendered browser matrix remain TEST PENDING. [Local report](../16-engineering-history/2026-12-15-baseline.md) · [W3C WCAG 2.2](https://www.w3.org/TR/WCAG22/)

Start the rendered review with sign-in, registration, contacts import, campaign composition and review, the editor, billing, and operator queue moderation. Each check should record viewport, role, state, input method and observed outcome. The [route inventory](../00-project-management/APPLICATION_INVENTORY.md) defines the coverage boundary.

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
