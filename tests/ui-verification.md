# UI verification evidence

## 2026-12-18 theme colors

The Chrome fixture in `tests/live_smoke.py` checked the lavender default, presets, color input, short and full hex values, invalid input, reset, reload and updates in another tab. It verified that a provider draft survives theme and language changes. Members could change colors without an administrator settings request.

A local Chrome layout run added Appearance and language to the seven views below. All 448 combinations passed the horizontal overflow checks. A separate contrast check sampled 4,359 colors, including the 4,096 three-digit hex colors and all 256 gray levels. Across 12 text and background combinations, the lowest measured contrast was 4.58 to 1. A malformed stored preference fell back to lavender. With storage blocked, the current tab still applied a new color and displayed the storage warning.

## 2026-12-18 inbox and workspace refresh

`tests/live_smoke.py` passed with Playwright and local headless Chrome against the HTTP fixture on macOS. The fixture supplies 32 synthetic messages. The only unread message with an attachment starts on the second page. The test selects both filters, limits the result to the connected mailbox, runs a search with no results, and resets all conditions. It also holds the provider catalog response while the inbox loads. The reader test checks arrow keys, canceling and confirming draft discard, returning focus to the current row and retrying a lost send response with the same request ID.

A separate local Chrome check inspected horizontal overflow in seven views (login, inbox, reader, mailbox list, add mailbox, AI access and provider settings). All seven languages passed at 320×640, 390×844, 640×500, 780×360, 861×800, 1024×720, 1280×720 and 1440×900. The 392 combinations checked document width and visible controls and panels for horizontal overflow. Selected desktop and phone screenshots were also inspected. Real devices, a screen reader and external mailbox authorization were outside this run.

The JavaScript syntax, translation and logic checks, HTML contract and generated token checks passed. The logic suite covers incomplete one-time secret responses, removal of a Client ID with an existing secret and clearing inbox filters at sign-out.

## 2026-11-07 mailbox, language and settings changes

The local Chrome smoke used the HTTP fixture and synthetic mail. It exercised direct Gmail and Outlook settings navigation from the provider selector and from a typed address, IMAP draft preservation, settings validation across categories, the MCP guide and its four tool names, language switching before and after login, preference persistence and unchanged message content. It checked navigation controls for overlap at 320, 390, 640, 780 and 1024 pixels, including a 360-pixel-high desktop viewport. The stdio bridge listed the tools, searched the fixture and read a result.

The browser opened all seven language options. A separate layout check inspected the French settings at widths from 320 to 1440 pixels. The UI logic test checks catalog entries and interpolation parameters for each language, cancellation of abandoned OAuth starts, and delayed reads after a settings save. Provider integration tests completed two Gmail and two Microsoft grants in reverse order using simulated provider responses. No real mailbox credentials were used.

The UI is a buildless vanilla JavaScript application. No bundled browser framework or node dependencies are required.

Automated project commands:

- `node --check mailhub/static/app.js`: JavaScript syntax.
- `python3 scripts/check_ui.py`: IDs, label/reference integrity, form validation ownership, no external assets or persistent browser secret storage, no HTML injection/native product dialogs, CSRF/search cancellation/IME markers.
- `python3 scripts/generate_ui_tokens.py --check`: exact DESIGN.md to generated CSS mapping.

These are static checks; they do not simulate a browser or prove full accessibility. Runtime/browser findings, if obtained, should be added below with actual evidence. Required manual checks are in UX-CONTRACT.md.

Implemented failure paths: login inline error, 401 clears mail/secrets and returns to login, 403 has explicit access error, generic network banner, read retry, mutation timeout identifies uncertain completion, stale search and reader cancellation, OAuth unavailable/error, mailbox error with sync retry, token create/revoke failure with retained form, clipboard failure manual copy fallback.

Implemented CRUD paths: mailbox verify/add, mailbox list/read, read-only sync, disconnect confirmation; token create with one-time masked secret, token list, revoke confirmation. Source mail mutation is intentionally absent.

Executed 2026-10-29:

- JavaScript syntax: passed.
- UI static contract: passed (158 unique IDs, 28 labeled fields; v0.2).
- DESIGN.md token mapping: passed.
- `node tests/ui_logic.cjs`: passed (real app logic with in-memory DOM/API doubles: boot, safe text rendering, truncation notice, settings secret preservation/explicit clearing, settings POST/refresh, client configuration selection without secrets, local diagnostic rendering, OAuth grant revocation confirmation, no approval during consent load, explicit denial, safe redirect rejection, CSRF, 403 distinction, 401 mail/secret cleanup, and late-token response after session expiry). This is not browser verification.
- Premium strict audit: passed, zero findings; evidence in premium-audit.json.
- Official `designmd lint DESIGN.md`: unavailable because npm registry DNS/network access returned ENOTFOUND. The JSON frontmatter is parsed and its runtime token mapping checked by the project script; this is not represented as a completed official lint.

Local browser verification completed later on 2026-10-29 after installing dependencies and obtaining permission to start a loopback listener. `tests/live_smoke.py` passed using Chromium against the real application with synthetic mailbox data. It exercises wrong-password feedback, login, safe mail rendering, settings persistence/secret clearing, diagnostics, token creation and confirmed revocation, logout, and a 390-pixel viewport without horizontal overflow. A new regression holds the settings POST pending, clicks logout, confirms that no discard dialog opens and the app stays visible, then releases the request and verifies successful persistence. The browser collects JavaScript errors and requires none.

The logic harness now also covers pending-save logout with both dirty and clean forms, idle dirty-form cancellation preserving the draft, and normal idle logout. These regressions failed against the original handler and pass after its busy-state guard.

No visual screenshots, screen-reader session, real mailbox authentication, external client installation, or live provider integration were performed. See `verification.md` for full runtime results and deployment limits.

Additional manual verification should exercise the long settings page on mobile/short viewports, native AI client/authentication selects, password reveal and clear controls, dirty-setting navigation/reload confirmation, consent callback display and keyboard focus, and app/token revocation failures. The logic harness covers data and event decisions but cannot prove layout, native popup behavior, screen-reader output, or focus containment.
