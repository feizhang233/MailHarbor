---
{
  "version": "alpha",
  "name": "MailHarbor",
  "description": "A private mail workspace with a customizable lavender theme, compact inbox and plain-text reader.",
  "colors": {
    "accent": "#C4ADFF", "on-accent": "var(--color-rail-ink)", "accent-hover": "color-mix(in srgb, var(--color-accent), black 7%)",
    "primary": "#6141B4", "primary-hover": "color-mix(in srgb, var(--color-primary), black 24%)",
    "primary-soft": "color-mix(in srgb, var(--color-primary) 11%, white)",
    "ink": "color-mix(in srgb, var(--color-primary) 12%, #201D29)",
    "muted": "color-mix(in srgb, var(--color-primary) 12%, #63616D)",
    "background": "color-mix(in srgb, var(--color-primary) 4%, white)", "surface": "#FFFFFF",
    "unread": "color-mix(in srgb, var(--color-primary) 3%, white)",
    "line": "color-mix(in srgb, var(--color-primary) 15%, #EBEAF0)",
    "line-soft": "color-mix(in srgb, var(--color-primary) 7%, #F8F7FA)",
    "rail": "color-mix(in srgb, var(--color-primary) 8%, white)",
    "rail-ink": "color-mix(in srgb, var(--color-primary) 38%, #16131F)",
    "rail-muted": "color-mix(in srgb, var(--color-primary) 21%, #54515E)",
    "rail-active": "color-mix(in srgb, var(--color-primary) 19%, white)",
    "danger": "#AB3441", "danger-soft": "#FFF0F1", "warning": "#825216", "warning-soft": "#FFF5E3",
    "focus": "var(--color-primary)", "sky": "color-mix(in srgb, var(--color-primary) 10%, white)",
    "code": "var(--color-rail-ink)", "scrollbar-thumb": "color-mix(in srgb, var(--color-primary) 24%, #AEAAB6)",
    "scrollbar-track": "var(--color-line-soft)", "scrollbar-hover": "var(--color-rail-muted)",
    "scrollbar-active": "var(--color-rail-ink)"
  },
  "typography": {
    "body": {"fontFamily": "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang TC', 'Microsoft JhengHei', sans-serif", "fontSize": "0.9375rem", "lineHeight": "1.65"},
    "display": {"fontFamily": "'Avenir Next', 'Segoe UI', 'PingFang TC', sans-serif", "fontSize": "1.75rem", "lineHeight": "1.25"},
    "mono": {"fontFamily": "'SFMono-Regular', Consolas, monospace", "fontSize": "0.8125rem", "lineHeight": "1.6"}
  },
  "rounded": {"control": "0.625rem", "panel": "1rem", "badge": "2rem"},
  "spacing": {"xs": "0.375rem", "sm": "0.75rem", "md": "1rem", "lg": "1.5rem", "xl": "2rem", "page-max": "88rem"},
  "components": {"button": {}, "field": {}, "dialog": {}, "status": {}, "mail-row": {}}
}
---

# MailHarbor Design System

## Overview

Each user can connect mailboxes, search synchronized messages and reply with the original mailbox. AI access defaults to read-only. The signed-in identity stays next to the logout control. Message text and mailbox names retain their original languages. The interface offers seven languages and shows dates in Europe/Belgrade time.

The JSON frontmatter owns shared design tokens. Run `python3 scripts/generate_ui_tokens.py` after editing it and use `--check` to verify the generated `mailhub/static/tokens.css` file.

## Colors

The default lavender accent fills action buttons. A darker shade defines links, focus rings, unread indicators and the tints of the navigation rail and other surfaces. The color picker sets the exact accent. `theme.js` adapts the foreground and derives a darker shade for legibility. The six mailbox colors in `app.css` connect each shortcut to its source address in the list and stay stable across themes. The address identifies the account even when colors repeat. Warnings use amber, while failures and destructive actions use red. Forced colors preserve outlines and focus.

## Typography

System body fonts avoid external requests and font swaps and cover Traditional Chinese. Avenir Next, when available, is used only for the Latin wordmark and short headings; the fallback retains a practical app character. Body copy uses 15px-equivalent sizing with 1.65 line height; message text uses 16px and 1.8 line height. Technical configuration uses the monospace role. Time and counts use tabular numerals. No body text uses italic.

## Layout

At sign-in the language selector sits above the form. The local harbor illustration occupies the other half of the desktop layout and becomes a short banner on mobile. Short mobile viewports omit the illustration to keep the form within reach.

Desktop uses a 224–270px rail and fluid content up to 88rem. The header shows the latest successful sync and links to accounts with errors. A collapsible setup checklist uses server progress. The inbox groups search, mailbox selection, filters, 30-message pages and pagination. Sync targets and cache limits appear below the list. Each row shows the sender, source address, subject, preview and time. Bold text and a dot indicate unread mail.

At 860px and below the rail becomes top navigation, the mailbox selector replaces sidebar shortcuts and the document scrolls through messages. Narrow screens allow navigation labels to wrap. Dialog headers stay in view while their contents scroll. At larger sizes the rail and message list scroll independently.

## Elevation & Depth

Use borders and tonal hierarchy for normal surfaces. Only dialogs and transient status overlays have shadows. A dialog backdrop dims background uniformly and the native modal mechanism makes the background inert. No backdrop blur or card hover elevation.

## Shapes

Controls and panels use their respective radii. Thin separators divide messages. The local envelope mark doubles as the favicon. Inline SVG symbols supply interface icons, with accessible labels on icon-only controls.

## Components

Shared `.button` recipes separate solid primary, outline neutral, text/ghost, and danger confirmation. Busy buttons retain labels and dimensions, expose `aria-busy`, and are disabled. Field errors appear next to their input and use `aria-invalid` and `aria-describedby`. Password and token fields are masked with a shared accessible reveal control. Native select popup geometry is explicitly platform-owned. All forms opt out of browser validation bubbles and use shared validation helpers.

Navigation uses real links with `aria-current`; each destination sets a localized document title. Search has its own clear button, a 300ms IME-aware debounce, request cancellation, and memory-only state. Mail rows are semantic buttons, and the reader renders untrusted content only as text. Statuses never claim server synchronization before it completes.

The settings page reuses the same panel, field, confirmation, and copy controls. It keeps synchronization controls together, places each provider's credentials and callback in its own section, and explains masked-secret preservation before Save. The setup checklist uses actual server-returned completion evidence, never decorative progress. AI connection selection uses platform-owned native selects and a single configuration panel; OAuth applications and manual tokens remain distinct lists. OAuth consent displays the requesting application's self-reported name, full callback URI, resource, and complete access scope before the explicit decision.

Dialogs use `<dialog>.showModal()` with labeled titles, scrollable bodies, Escape behavior, and restoration of trigger focus. Destructive actions initially focus Cancel. One shared status region provides polite acknowledgements; persistent errors remain inline. The interface uses local assets and displays plain text without loading message images.

Motion is limited to a 120ms color transition and an indeterminate spinner. Reduced-motion disables animation. Dynamic content reserves empty/loading space. The language is direct: 連接郵箱、同步、斷開連接、建立存取金鑰、撤銷金鑰. Format dates and numbers using the selected interface language and display the Europe/Belgrade timezone.

## Do's and Don'ts

- Do show account source, actual cache coverage, and last synchronization time together.
- Do reuse field, dialog, status, and button owners across mailbox and token flows.
- Don't imply that cached recent inbox messages represent the entire mailbox.
- Don't put mail searches, message contents, passwords, or API tokens in persistent browser storage.
