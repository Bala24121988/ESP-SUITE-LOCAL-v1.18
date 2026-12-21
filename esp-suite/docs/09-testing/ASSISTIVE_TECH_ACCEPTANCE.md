# Assistive-technology acceptance protocol

Task ENG-003 / ENG-023. Prepared 2026-12-18. Status: **actual screen-reader execution not performed**. This is a reviewable test protocol, not acceptance evidence.

ENG-022 automated axe/keyboard coverage and ENG-023 commercial browser accessibility-tree checks are credited only at their recorded scopes. Tree visibility does not establish speech output, reading order, announcements or usability with an actual reader.

## Environment boundary

The session has Playwright browser automation, but no supported `node_repl` desktop-control tool. The installed [computer-use skill](C:/Users/jbfba/.codex/plugins/cache/openai-bundled/computer-use/26.1212.32238/skills/computer-use/SKILL.md) initializes through `node_repl`; its [bundled guidance](C:/Users/jbfba/.codex/plugins/cache/openai-bundled/computer-use/26.1212.32238/docs/guidance.md) explicitly says: "Use `node_repl` JavaScript for all Computer Use actions." No alternate desktop-input mechanism was used. This is a tooling limitation, not a request for permission. The installed default NVDA locations were also absent when inspected; no screen-reader installation or global OS/browser setting was changed.

Use the exact current candidate, disposable workspaces, a private local HTTPS fixture and synthetic identities. Retain delivery holds. Never capture real passwords, authenticator setup keys, recovery codes, API credentials or recipient data in evidence.

## Execution record required

Record task ID, UTC and IST timestamps, archive SHA-256, source/schema, OS, reader/version, browser/version, profile/settings, viewport/zoom, input method, route, role, expected/actual result and redacted evidence reference. Mark each row PASS, FAIL or BLOCKED. A tool launch or accessible-tree snapshot alone cannot mark a scenario PASS.

| Scenario | Expected observation with an actual reader | Status |
| --- | --- | --- |
| Email/password sign-in | Page title and heading convey the stage. Email/password names, requirements and password-manager username are intelligible. Focus reaches the primary action in order. | NOT RUN |
| Separate authenticator/recovery step | Factor field and help are announced, with no ambiguity between current code and one-time recovery code. An invalid/replayed code gives an intelligible announced error and a usable retry path. | NOT RUN |
| Mandatory enrollment | The restricted workspace state is clear. Setup action and QR alternative text/manual key are reachable. Setup instructions and confirmation field can be completed without sight. | NOT RUN |
| Recovery custody | Eight codes are discoverable/readable in order at their intended one-time display. Navigation/reload does not misleadingly imply that lost codes can be redisplayed. Evidence records count/behavior only. | NOT RUN |
| Skip link and landmarks | First Tab exposes the skip link. Enter moves reading/navigation into the main content. Header, navigation, current page and main landmarks are distinguishable. | NOT RUN |
| Narrow menu | At 320 CSS pixels, summary state and expansion/collapse are announced; links are reachable by keyboard without a trap. | NOT RUN |
| Tables | Named scroll regions receive focus. Arrow keys expose clipped columns. Column/row context remains intelligible in desktop and stacked phone layouts. | NOT RUN |
| Registration and approval | Field labels, required state and validation errors are clear. Waiting, approved and declined states are distinguishable. Super Admin can identify the organization associated with review actions. | NOT RUN |
| Roles | Viewer navigation and available actions reflect read-only access. Denied actions cannot change consent, credentials, campaign state or membership. | NOT RUN |
| Editor | Block/palette groups, tabs, live preview, field labels, reorder actions and status announcements support a keyboard-only workflow. Focus remains predictable after changes. | NOT RUN |
| Billing and sending | Unavailable checkout/provider states explain their actual condition. Domain proof and key one-time display instructions are readable without exposing values in evidence. Held delivery is clear. | NOT RUN |
| Reflow and enlarged text | At relevant browser zoom/text settings, content and actions remain usable with logical reading/focus order. Internal table scrolling remains available where appropriate. | NOT RUN |

Any failure needs a unique defect ID, exact route/role/state, expected and actual speech/focus behavior, fix and targeted recheck. Preserve earlier failed evidence. Full WCAG/commercial acceptance remains open until the applicable manual and deployed requirements are addressed by their authorized reviewers.
