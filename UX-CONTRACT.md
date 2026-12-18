# MailHarbor UI behavior contract

## Business sources

| Concern | Source | UI consequence |
|---|---|---|
| Permission model | Session, registration and data APIs | Each account manages its own mail and grants. Deployment settings require the administrator session. |
| Data lifecycle and deletion | CONTRACT.md: DELETE account endpoint | Confirm account name; explain local cache and credentials are removed, original mailbox retained. |
| Mail privacy | CONTRACT.md: scope and states | Treat all mail as untrusted text; no remote images, search history, persistent browser cache, or token storage. |
| Synchronization coverage | CONTRACT.md: scope and states | Show server-provided days/limit, selected folder, and account timestamps. |
| Billing/legal | Not applicable | No subscription, payment, or invented legal copy. |
| Runtime settings and setup | V2-CONTRACT.md: Settings API | Secret values are write-only; empty preserves, explicit checkbox clears. Checklist only reflects server evidence. |
| AI OAuth consent | V2-CONTRACT.md: OAuth server and Frontend AI integration | Preserve request through login, show self-reported client identity and callback, never approve on load, revoke grants separately. |

## Canonical UI Map

| Capability | Canonical owner | Source of truth | Allowed variants | Verification |
|---|---|---|---|---|
| Select/Listbox | Native select in index.html | DESIGN.md, platform popup accepted | provider/account | keyboard/browser check |
| Form | app.js: validateForm/setFieldError/setBusy | This contract | login/registration/account/token | scripts/check_ui.py and browser |
| Scrollbar | app.css global baseline | DESIGN.md generated tokens | dialog/mail-list geometry | static check and browser |
| Toast | app.js: notify / #live-status | This contract | success/info | live region browser check |
| CRUD | app.js: api + list refresh handlers | CONTRACT.md | account/token | API checks and browser flow |
| Dialog | app.js: openDialog/closeDialog | This contract | account/reader/confirm/secret | keyboard and focus check |

## Flow ledger

Registration and login share the credential form. Registration explains username and password rules, shows a field error for an unavailable name and opens the new workspace on success. Login accepts the deployment administrator password with a blank username. Both flows preserve a pending AI consent request, clear the password after authentication and identify the signed-in user in the rail. A login or logout change in a sibling tab clears and reloads the workspace. A 401 cancels outstanding reads, closes dialogs, clears visible mail and secret fields, and returns to login. A 403 explains access failure without pretending the resource does not exist. The server remains the authority for access.

Creating a mailbox validates owned fields, prevents duplicate submission, waits for verification, closes the dialog, refreshes accounts, and announces completion. Each new dialog opens on custom IMAP with an empty server field. Entering a supported NetEase personal address fills its IMAP preset. Editing that address updates the preset and clears the previous account’s code. A custom host or a manual provider selection takes precedence. Switching between IMAP services keeps the address and other shared fields, clears the previous service’s password, and shows the selected service’s server. Leaving an unsaved IMAP form for OAuth or an unsupported service asks whether to discard the draft. Selecting Gmail or Outlook opens that provider’s authorization settings for the administrator. A member stays in the mailbox dialog and can start a configured provider’s sign-in there. Member settings offer appearance, language and the MCP guide. Entering a recognized public Gmail or Microsoft address in the custom IMAP form also opens that provider. A draft with other IMAP changes still requires a discard decision. Enterprise domains can use the provider picker. Starting OAuth requires a separate click on the configured provider. Each grant can add a distinct mailbox or renew the same mailbox; the callback reports the result. Unsupported providers show the real limitation.

The keep/discard choice must be resolved before IMAP verification starts. While the server verifies the mailbox, the submitted fields and dialog close controls are disabled. An unreadable server reply leaves the draft open and prompts the owner to check the account list. Leaving the authorization settings, switching providers, editing a draft or ending the session cancels a pending OAuth start so a late response cannot redirect the owner.

Synchronization shows accepted/pending, then polls account state. It never claims message freshness until last_sync changes. Errors persist on the account with retry. Disconnect confirms the mailbox and consequence, then waits for the server before updating the list. No mailbox source message is modified by these UI actions.

The desktop sidebar and mailbox cards select the source in the inbox. The mailbox selector also works on mobile. Unread and attachment filters can be combined with one another, a mailbox and a search query. The server applies them across synchronized mail before pagination. All clears the two toggles. Reset clears every condition. Page changes return to the first visible result. The slash key focuses search outside fields and dialogs.

The reader keeps the order of the current results page while it is open. Previous and next buttons and arrow keys change the message. Arrow keys keep their editing function during composition. Moving away from an unsent reply requires a discard decision. The sender summary expands to show the original recipients, mailbox and snapshot metadata.

Inbox search uses a plain substring, 300ms debounce, IME guard, AbortController, and monotonic request epochs. Clear is immediate. Page/account changes reset or clamp pagination. Search, mailbox, unread and attachment filters, and page stay only in memory because of the personal nature of mailbox queries; navigation hashes contain only `inbox`, `accounts`, `connect`, or `settings`. Reader fetches are cancelled when closed, and HTML is never injected.

Gmail and Outlook connection dialogs and administrator settings offer an unchecked mailbox reply permission. It applies to that authorization request independently of AI access.

The reader offers Reply when the server has verified the reply addresses and the mailbox has sending access. The composer displays the sending mailbox and the actual reply recipients. A draft stays in memory until the owner sends or discards it. Sending disables the close and submit controls until the request finishes. A confirmed response reports provider acceptance. After an uncertain response, the draft text is locked and a manual retry reuses the request ID. Closing an unsent draft requires a discard decision. The reader explains how to enable replies on mailboxes that need synchronization, SMTP settings or renewed authorization.

Creating a token returns to the token list and opens a one-time secret dialog. Secret is masked, copy is explicit, and closing clears the DOM value. The reply permission checkbox starts unchecked. Token and grant rows show each credential’s permissions. Token revocation confirms its name and consequence. Copy failure preserves the visible field and instructs manual copying. Request timeout on mutation states that completion is uncertain and refreshes lists before retry.

## Shared interaction states

All lists have initial loading, empty, error/retry, and success states. Inbox additionally has no-results and stable pagination. Buttons expose disabled and aria-busy. Every field has a real label, an owned error line, invalid state, and first-invalid focus. Fields preserve input on recoverable failure; secret fields clear on success/session loss. No automatic mutation retry.

Native modal dialogs provide inert background, focus containment and Escape behavior; helpers restore focus. Dirty account form close shows a discard/keep choice in the same dialog. Page unload protects unsaved mailbox settings, reply drafts and newly issued keys. Other in-app navigation retains list state. Serious confirmations focus Cancel first. Dialog controls remain reachable at narrow and short viewports.

Static buttons are disabled until external JavaScript has bound their action handlers. This progressive-enhancement boundary leaves no enabled actionless controls when JavaScript fails. No inline JavaScript or CSP exceptions are needed. The premium auditor recognizes seven named capabilities; the additional Dialog row is a project-owned extension, not included in its requiredCapabilities list.

Network failures show a persistent inline state and retry; stale readable mail remains labeled. Account polling is read-only and stops while logged out or page-hidden. Reconnection/visibility revalidates account status. No offline queue or optimistic destructive updates are used. Traditional Chinese is the default. The login and settings language controls share one browser preference. Dates, numbers, navigation and status messages follow that selection. Mail content, user-entered names and settings drafts retain their original values. Times use the displayed Europe/Belgrade timezone. Reduced-motion and forced-color preferences are respected.

Appearance and language are independent of administrator settings. The theme starts in lavender (`#C4ADFF`). Choosing a preset, a native picker color or a valid hex color updates the interface without saving or discarding any form drafts. The browser stores only the normalized `#RRGGBB` color under `mailharbor.theme`. Reset removes that key. Other tabs on the same origin update their colors, including at sign-in. Invalid input keeps the previous theme and shows a field error. If storage is unavailable, the theme still works in the current tab.

## Version 0.2 settings and AI flows

Settings groups synchronization, mailbox authorization, appearance and language, the MCP guide and diagnostics. Changing groups preserves field values; validation opens the group that owns the invalid field. The MCP guide links to client configuration, lists the four reading tools and the optional reply tool and provides a query the user can verify against a synchronized message. Settings loads its safe public projection and displays no stored Client Secret. Blank secret fields are omitted on Save. A checked clear control disables and empties the corresponding draft secret and submits only the explicit clear flag. Changing an existing Client ID requires updating or clearing its secret, matching the API. Successful Save clears secret inputs, applies live synchronization display values, refreshes provider availability/setup, and stays on the owning page. Failure preserves the draft and explains uncertainty for timed-out mutations. Reload offers an app-owned discard confirmation. Navigation and logout protect unsaved settings; active saving blocks navigation until a result. Session loss clears both provider-secret drafts.

The inbox coverage strip labels current days/limit as the synchronization target, not a statement about existing cached messages. Account cards use snapshot_days/snapshot_limit and last_sync to show the actual saved snapshot. Each message reader uses message.sync for that account's last successful snapshot. Missing snapshot values are marked 未記錄 and never replaced by today's target. Settings changes take effect in each mailbox cache only after its next successful sync.

The collapsible setup checklist shows server-provided steps and labels. Configuration presence does not imply provider/network success. Diagnostics reports only server-returned local checks and states that external HTTPS and mailbox connectivity remain unverified.

AI selection supports Codex and Cursor with OAuth or environment-backed bearer configuration, DeepSeek Harness with a Streamable HTTP Cordis patch that reads the bearer token from its launch environment, Claude Desktop via the local stdio bridge, read-only REST/OpenAPI, and generic remote MCP OAuth connection metadata. Copied configurations never include a live secret from this application. Claude's placeholder token is clearly identified and must be filled privately or supplied by a secure launcher.

`oauth_request` remains in the URL across login and provider callback cleanup. Its opaque identifier is the only OAuth continuation state placed there. Fetching consent never sends an approve/deny mutation. Consent shows the application's unverified self-reported name, full redirect URI, service resource, expiry and the requested scopes. It explains the extent of read access across present and future mailboxes. Requests that include mail.reply also disclose the ability to send replies from those mailboxes. The initial focus is the least consequential Later action. Deny and Allow each require explicit clicks and CSRF; only server-returned HTTPS or exact HTTP loopback callbacks are accepted, excluding userinfo/fragments. A resolved decision clears the request; expired/session-bound failures direct the user to restart from the AI client. Granted applications have a distinct confirmed revocation flow.

API responses from an earlier CSRF/session generation are discarded before they can mutate visible state. Token creation additionally checks current authentication before revealing a returned secret. This prevents a late response from reopening a secret dialog after logout/session expiry.

## Version 0.2 verification scope

Project checks: `node --check mailhub/static/app.js`, `python3 scripts/check_ui.py`, `python3 scripts/generate_ui_tokens.py --check`, and the premium skill static auditor. Browser verification must separately cover login, empty lists, account form errors, provider selection popup, reader, pagination, token one-time display, confirmation cancel, session expiry, keyboard, and narrow layout. Static checks are not a claim of completed browser verification.
