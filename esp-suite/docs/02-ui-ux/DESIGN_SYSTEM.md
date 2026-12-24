# Portal design system

ENG-064: row actions sit in a right-hand `.cq` toolbar of 32 px icon buttons with CSS tooltips (data-tip), Delete last behind a `.cq-confirm` card. Audience choice inside dialogs uses `.ap` segmented modes switched by :has(). Contacts uses `.list-card` grids, `.list-chip` labels, `.list-pick` toggle chips, `.tool-tile` launchers that open focused dialogs and `.consent-choice` radio cards. The Sending page ends with the `.inbox-guide` poster (section 27).

ENG-063: MS Sketch brand and the email studio (stylesheet sections 24 to 26). Brand red (--brand, --brand-rgb) marks accents, active navigation, progress and links; primary actions use logo charcoal (--action, --brand-gradient) so they never read as destructive; selection and tints stay neutral grey. The logo is inline SVG (.brand-mark, .brand-word). Template thumbnails are real starter blocks rendered with .paper and .pp-* classes, never inline styles, themed by .theme-indigo/forest/berry/ink. Galleries filter with :target and :has(). The campaign builder uses :has() for progress counters, step checks, audience panels and the preview; preview rules cover the first 24 emails (BUILDER_PREVIEW_LIMIT).

ENG-062: action groups follow intent, not form boundaries (stylesheet section 23). A row of actions has one primary, quiet tools and the destructive action last, styled as a quiet danger control. Disclosures that hold a form open as anchored `.cd-panel` cards with a `.cd-panel-title`, expanding in place under 600 px. Manage dialogs start with a `.manage-summary`, group forms in `.manage-section` or `.manage-group`, use `.manage-disclosure` for optional edits and end with a `.manage-danger` zone. Dialog footers use `.modal-foot` edge to edge; never rely on the page `footer` rule inside a dialog.

ENG-061: stylesheet section 22 is the final refinement layer for both portals. Panels use a hairline edge, a faint header wash and one soft shadow. Metric cards gain a corner glow and a hover lift. A label directly inside `.operation` is capped at 440 px (uncapped under 600 px), so single-field forms no longer stretch the whole panel. Pricing cards (`.pricing-grid .plan-card`) use `.plan-summary`, a divided `.plan-price`, an `.plan-allowance` row with a CSS check mark and full-width actions. `.is-current` with a Current plan badge marks the plan in effect on Billing. The public Plans page uses `.plans-hero` and centered `.plans-actions`. Empty states are solid cards with a soft top light, and review cards carry a violet start border. Plan catalog visibility and subscription state render as badges. Do not use `data:` URIs in CSS because the portal CSP `img-src` blocks them; draw small marks with borders.

ENG-058: workspace pages follow one pattern (stylesheet section 19). The main action sits in `.page-actions` in the page title. Empty lists show `.empty-state` (tinted `.empty-icon`, `.empty-title`, sentence, call to action) instead of an empty table. Create forms and per-row management open in `:target` dialogs built with `modal_form()` and `.modal-grid`, rather than sitting permanently on the page.

ENG-057: Contacts is an audience page (stylesheet section 18). An `.audience-head` card holds the count and the Export, Import and Add actions. `.modal-sheet` dialogs open through `#add-contact` and `#import-contacts` with the CSS `:target` state (backdrop and close link go to `#audience`; bottom sheet under 600 px). The empty state uses `.audience-empty` with a CSS-drawn sheet and file illustration. Status badges are good, neutral or danger, and tags are `.tag-chip`. The Overview sending setup uses `.setup-steps` cards with `.step-mark` circles and a `.setup-progress` bar.

ENG-055: a portal-wide premium finish lives in stylesheet section 17, with base tokens retuned in section 1 (`--radius` 8 px, `--radius-card` 12 px, softer `--shadow-md`, lighter `--bg`, `--border` and `--divider`). Desktop uses an ink sidebar (`--ink`, `--on-ink*`) with a violet glow and a highlighted active item. Muted sidebar text is about 6.4:1 on ink. Under 900 px the light menu bar is kept. Other changes: gradient primary and danger buttons, a gradient brand mark, a frosted top bar and a violet content wash, 28 px page titles, larger KPI cards, dotted status badges, quieter table headers and text-colored table links with a tinted underline (the underline keeps links distinguishable without color). Inputs gain a depth shadow and a 4 px focus halo, overview shortcuts lift with a chevron, and public pages get a gradient backdrop with a larger sign-in card. There are no markup, script or string changes.

ENG-054: the email editor uses a "studio" treatment (stylesheet section 16, scoped to `#email-editor`). It has a quiet toolbar with icon history controls, an unsaved-changes pill and a raised primary save. The palette uses underline tabs and soft content tiles, and the canvas is a dotted desk with the message on shadowed paper under an inbox-style subject header. Mobile width shows a 375 px rounded paper. Blocks get a hover outline and a solid selection ring. On pointer devices the block toolbar floats as a dark pill over the block's top edge, so hover never shifts layout. Touch keeps the in-flow bar. Studio tokens (`--studio-*`, `--paper-*`, `--lift`) live on `#email-editor`. The `/templates` gallery cards lift on hover. Markup, IDs, DOM order and the rendered email/MIME are unchanged, apart from the toolbar icons (`undo`, `redo`, `check` in `ICONS`) and the `.inbox-header` wrapper around `#preview-subject`.

ENG-022: shared scrollable table wrappers are named focusable regions; brand names derive from visible text; skip links explicitly enter tab order; sign-in text links have 24-pixel minimum targets; editor action/palette containers have group roles; password-manager username fields retain accessible labels. Firefox/WebKit and keyboard regressions passed. [Evidence](../16-engineering-history/2026-12-18-security-accessibility.md)

ENG-015 consolidated both portals onto one token-based stylesheet, one icon set and shared server-rendered components. This page is the reference for changing portal UI. The rendered audit, before and after evidence and test results are in the [UI audit](UI_UX_AUDIT.md).

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-023 · rev. 1 |
| Application | Commercial RC3 · SQLite schema 15 |
| Created / updated | 2026-12-15 / 2026-12-15 |
| Responsible role | ESP UI engineering |

## Architecture and constraints

The UI is server-rendered Python with one stylesheet. There is no frontend framework, and adding one requires owner approval.

| Concern | Location |
| --- | --- |
| Tokens, components, layouts, responsive rules | [static/admin.css](../../static/admin.css), sections 1–15 in file order |
| Shell, navigation, icons, status badges, notices, dates, confirmations | [views.py](../../views.py): `shell`, `ICONS`, `icon`, `badge`, `notice`, `date`, `operation_button`, `metric_cards`, `empty_row` |
| Customer table helper with phone stacking | [customer_views.py](../../customer_views.py): `table(columns, rows, empty, stack=True)` |
| Email editor behavior | [static/template-editor.js](../../static/template-editor.js). Unchanged by ENG-015. |

**Script policy.** Most pages send a Content Security Policy without `script-src`, and `verify_visual_editor.py` asserts that `/campaigns` stays script-free. Interactive patterns therefore use native HTML (`<details>`, `<dialog>` in the editor only, `<meter>`, `<progress>`). Inline `style` attributes are blocked by `style-src 'self'`, so all visual state comes from classes and form-control pseudo-elements. Do not relax the policy for UI convenience.

**Static assets.** The shell links `/static/admin.css?v=<hash>`, where `views.asset_version` returns the first 16 hex digits of the file's SHA-256. A request carrying the current hash is served `immutable` for one year. Other static requests use `no-cache` with an ETag. Do not hard-code the stylesheet URL; editing the file changes the hash. Pages stay `no-store`. Visually hidden labels must use the `.sr-only` technique, never `display: none`, which removes the accessible name.

**Line endings.** Source is pinned by raw bytes in `SOURCE_SHA256SUMS` with LF endings, per `.gitattributes`. Refresh the pin when a pinned file changes.

## Tokens

All values live in `:root` in section 1 of the stylesheet. Components reference tokens, not raw values. Status and brand colors were checked with the WCAG relative-luminance formula.

| Group | Tokens | Values and rules |
| --- | --- | --- |
| Brand | `--brand`, `--brand-strong`, `--brand-soft`, `--brand-border` | Violet `#5138d2` kept from ENG-011. White on brand 7.38:1. |
| Surfaces | `--bg`, `--surface`, `--surface-sunken`, `--surface-raised`, `--sidebar`, `--hover`, `--selected` | Neutral, light. One shadow level for cards and one for popovers. |
| Text | `--text`, `--text-secondary`, `--text-muted`, `--text-on-brand` | Muted text is 5.0–5.6:1 on every surface. |
| Lines | `--border`, `--border-strong`, `--divider`, `--input-border`, `--focus` | Input boundary 3.28:1 on white (WCAG 1.4.11). Focus ring 6.29:1. |
| Status | `--success*`, `--warning*`, `--danger*`, `--info*`, `--neutral*`, each with text, background and border | Badge text 6.4–7.0:1 on its background. Every status is also written as text, never color alone. |
| Type | `--text-xs` 12 · `--text-sm` 13 · `--text-md` 14 (base) · `--text-lg` 16 · `--text-xl` 18 · `--text-2xl` 24 (page title) | Inter, bundled. Weights 400/550/620/700. |
| Spacing | `--space-1` … `--space-12` = 4, 8, 12, 16, 20, 24, 32, 40, 48 px | 4 px scale. |
| Shape | `--radius-sm` 4 · `--radius` 6 (buttons, inputs) · `--radius-card` 8 · `--radius-pill` | |
| Layout | Sidebar 240 px, collapsed rail 64 px, header 56 px, page padding 24/20/16/12 px by width, content max 1440 px | Controls 36 px, inputs 38 px, table rows 44 px. |
| Motion | `--transition` 150 ms | Disabled under `prefers-reduced-motion`. |

Layout breakpoints are 600 px (phone layout, stacked tables, two-column metrics), 900 px (sidebar becomes the Menu disclosure) and 1200 px (editor three panes, two-column dashboards). A 760 px query only hides the sign-in illustration. The editor uses the 64 px rail at all desktop widths until expanded.

## Components

| Component | Markup source | Rules |
| --- | --- | --- |
| App shell | `views.shell` | Sidebar with grouped navigation, active state from `aria-current`, `title` tooltips for the collapsed rail, role and sign-out at the foot. A sticky header carries the breadcrumb (`nav[aria-label=Breadcrumb]`) and the delivery state on every signed-in page, including the editor. |
| Page header | `.page-title` | 24 px title, optional 14 px description, one primary action at the right. Dashboards use the same header. |
| Panel | `.panel`, `.panel-head`, `.form-panel`, `.form-panel.inset`, `.panel-toolbar` | 8 px radius, 1 px border, small shadow. Headings sit in `.panel-head` or at the top of `.form-panel`. Tables inside a form panel bleed to the edges. |
| Metric | `views.metric_cards(items)` | Each item is `(label, value[, icon])`. The icon follows meaning from `METRIC_ICONS`. Integers are formatted with separators. |
| Table | `.table-scroll > table` | Uppercase 12 px headers with `scope="col"`, 44 px rows, `.numeric` right-aligned tabular figures, `.table-empty` centered empty state, `code.identifier` truncates long IDs while keeping the full value in the DOM and `title`. Customer tables stack as label/value rows under 600 px. Billing tables pass `stack=False` to keep their exact cell markup. |
| Badge | `views.badge(text, tone)` | Tones: `good`, `warning`, `danger`, `info`, `neutral`. Queue outcomes, tenant, domain, credential, staff, invoice and setup states use badges. Simulated outcomes always keep the literal `Simulation ·` prefix with the `info` tone, never the success tone. |
| Button | `.primary`, `.quiet`, `.danger`, `.danger-text` | One primary per section. Destructive actions use the confirmation pattern below. Disabled is 50% opacity with a not-allowed cursor. |
| Confirmation | `views.operation_button` + `CONFIRMATIONS` | Operations that remove access, stop work or cannot be undone render as `<details class="confirm">`. The first control only reveals a consequence sentence and a red `Confirm: …` submit button. This works without script. |
| Row management | `.row-manage` | Per-row actions with several fields collapse behind a **Manage** or **Edit** disclosure so tables stay narrow. Each action is its own form. Add the row name in `.sr-only` text when the summary is generic. |
| Section heading | `.form-panel > .section-head` | Panel title with a status badge on the right, without table-panel padding |
| Detail list | `.detail-list`, `.wide-field`, `dd.prose` | Read-only label/value pairs that wrap into columns. Use `prose` for user-written text, which keeps line breaks and is always escaped. |
| Review queue | `.review-list` of `article.panel.form-panel` | One card per item awaiting a decision, with details and the decision actions |
| Action row | `.action-row` | Independent actions, links and single-button forms, in one wrapping row. Use this rather than `.quick-actions`, which styles the overview shortcut cards and overrides button colors. |
| Notice | `views.notice(text, tone='error')` | Handlers return messages for rejected requests, so the default is `error` with `role="alert"`. `warning`, `success` and `info` use `role="status"`. One-time secrets use `notice warning`. |
| Forms | `label > input`, `.form-grid`, `.form-grid.compact`, `.operation`, `.toolbar-form`, `.check-field` | Visible labels on every control, 38 px inputs, focus ring plus border change, `:user-invalid` red border after interaction. |
| Dates | `views.date(ts)` | `<time datetime=ISO>15 Dec 2026, 13:31 UTC</time>`. The year is always shown. |
| Icons | `views.icon(name)` | Inline 24 px stroke SVGs, `aria-hidden`, `currentColor`. One distinct icon per route in `NAV_ICONS`. Add new glyphs to `ICONS`; do not use Unicode symbols, which render inconsistently across platform fonts. |
| Setup checklist | Customer overview | Done/To do badges, check icons, `N of 3 complete` and a progress bar. |
| Usage meter | Tenant detail | `<meter>` styled through pseudo-elements with a warning color above 80%. |

## Page inventory

The [matrix verifier](../../verify_ui_matrix.mjs) builds the route list from the rendered navigation, so it covers every menu item available to the signed-in role.

| Portal | Routes rendered at 1366 px | Also rendered at 1920, 768 and 390 px |
| --- | --- | --- |
| Super Admin | `/login`, `/`, `/tenants`, `/tenants/{id}`, `/queue`, `/abuse`, `/billing`, `/audit`, `/account`, `/access` | `/`, `/tenants`, `/queue`, `/billing`, `/access`, plus `/login` at 390 px |
| Customer Workspace | `/login`, `/`, `/contacts`, `/forms`, `/team`, `/templates`, `/templates/edit`, `/campaigns`, `/sending`, `/messages`, `/channels`, `/automation`, `/billing`, `/developers`, `/analytics`, `/account` | `/`, `/contacts`, `/campaigns`, `/automation`, `/billing`, `/templates/edit`, plus `/login` at 390 px |

Pilot, commercial and Razorpay Test Mode pages (`/pilot`, `/client-plans`, `/plans`, `/request-workspace`, `/reports`) share the same components but were not part of the demo-profile sweep.

## Design decisions

| ID | Decision | Reason |
| --- | --- | --- |
| DD-001 | Keep server rendering and one stylesheet. No framework or utility library. | AGENTS.md architecture rule and the lightweight, pinned package. |
| DD-002 | Destructive confirmation via `<details>` instead of a script dialog | Most pages forbid script by CSP. The pattern works with keyboard, screen readers and no JavaScript. |
| DD-003 | Inline SVG icons generated in Python | No new requests, no CSP change, consistent rendering. |
| DD-004 | Remove the dark gradient hero from dashboards | Saved vertical space, avoided competing with data. The sign-in illustration remains the single brand moment. |
| DD-005 | No general collapsible sidebar outside the editor | Persisting a collapsed state needs script on every page. The 900 px menu and the editor rail cover the space-constrained cases. |
| DD-006 | Keep exact verifier-visible strings | `Simulation · Delivered`, `Delivered`, `<td>Starter</td>` and similar strings are functional evidence of hold and tenant-scope behavior. They were preserved rather than editing pinned verifiers. |

## Not implemented

These items from the redesign brief need new backend capability or owner approval. They are not represented by placeholder controls.

- Charts, open, click, bounce and complaint rates, and revenue on dashboards. The suite records held submissions and simulated outcomes only, so these figures would be invented.
- Sortable columns, column filters, row selection and bulk actions. These need query and endpoint support. Contacts already has server-side search, consent filter and pagination.
- A multi-step campaign builder, notifications, global search, account menu and workspace switching. These are new functionality.
- A visual automation canvas. Automation is rule-based in the current engine. A canvas is a design recommendation only.
- An editor properties panel with font, color and padding controls. The editor engine and email rendering contract would change.
- Firefox and WebKit runs. Only Chrome 159 is installed in this environment.
