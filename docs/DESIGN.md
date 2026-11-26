# Munshi design system, v2 (proposal)

Status: proposal. Nothing in the app has been changed. The matching tokens are in `docs/design/tokens.proposed.css`, a drop-in for `cloud/munshi_cloud/static/common/tokens.css` that keeps every existing variable name.

Goal: Munshi should look like the best current products (Linear, Vercel, Stripe, Mercury, Raycast, Things) while staying near-monochrome, calm in the dark, and Urdu-first. The way to get there is not decoration. It is restraint: fewer colours, fewer borders, fewer controls, one type scale, one spacing scale, and a lot of care with the details.

Modes (impeccable): the shop app, staff console and developer portal are Operate surfaces (scanability, consistency, speed). The website is Persuade. Brand lives in precise details, not in effects.

---

## 1. Principles

Each principle is one line, then the rule it implies.

1. **Figures first.** The number or answer is the largest thing on any screen. Rule: one hero figure or answer per screen at 32-44px; everything else is 14-16px.
2. **One accent, used for state.** Colour is for meaning. Rule: neutrals plus one blue accent plus three status colours (green, amber, red). Nothing else is ever coloured. Primary buttons are ink, not blue.
3. **Hierarchy by size, weight and lightness, not by boxes.** Rule: use at most three text tones and two weights (400, 600) per screen. Group with space before lines, lines before boxes, boxes last.
4. **Fewer lines.** Rule: no border on a card that already sits on a different surface tone. Table rows get a hairline, nothing else gets two borders. Never a border plus a shadow on the same element.
5. **One scale for everything.** Rule: type 12/13/14/16/20/24/32/44; space 4px multiples; radius 6, 10, pill. If a value is not on the scale, the design is wrong, not the scale.
6. **Few things to press.** Rule: at most 6 sidebar items, 1 primary button per view, 2 buttons per row of actions. Everything else goes in a row menu or the command palette (Ctrl/Cmd+K).
7. **Urdu is not a translation layer.** Rule: every component is checked in RTL with Nastaliq at 1.12x size and line-height 1.9-2.2. Use logical CSS (`margin-inline`, `inset-inline`), never `left`/`right`.
8. **Dark mode is a first-class theme, built by lightness.** Rule: base `#0f1012`, each higher surface lighter, never pure black, no coloured glows, accents lightened and desaturated, text off-white. Test every screen in both.
9. **Honest states.** Offline PC, demo data, empty, loading, denied: each has a plain sentence and one next action (PRODUCT principle 5). Rule: no spinner without a skeleton for content; no empty table without an empty state.
10. **Motion answers the user.** Rule: motion only for press, open/close and confirm. 100-200ms, ease-out, nothing loops, everything respects `prefers-reduced-motion`.
11. **Real product, not illustrations.** Rule: the website shows real screens of the app (marked demo data, per PRODUCT), never stock art, never mascots, never invented logos or numbers.
12. **Touch first on phone.** Rule: every target 48px or more; the mic is the biggest thing and sits in the thumb zone; details open in a bottom sheet, never a new page.

---

## 2. Colour

Method (from Linear's theme system and common dark-mode guidance): derive a whole theme from a base neutral, one accent and a contrast level, instead of hand-picking dozens of colours. Surfaces step by lightness. Text has three tones. Borders are hairlines that read as texture.

### 2.1 Palette

| Role | Token | Light | Dark |
|---|---|---|---|
| Page background | `--bg` (legacy `--paper`) | `#f8f8f6` | `#0f1012` |
| Surface 1: cards, sidebar, inputs | `--surface-1` (`--surface`) | `#ffffff` | `#16171a` |
| Surface 2: hover, wells, table head, skeleton | `--surface-2` (`--sunken`) | `#f1f1ee` | `#1c1d21` |
| Surface 3: pressed, selected, shimmer | `--surface-3` | `#e7e7e3` | `#25262b` |
| Border subtle | `--border-subtle` (`--rule`) | `#e6e6e2` | `#25262b` |
| Border strong | `--border-strong` (`--rule-strong`) | `#d0d0cb` | `#363840` |
| Text 1 | `--text-1` (`--ink`) | `#111214` | `#ececee` |
| Text 2 | `--text-2` (`--ink-2`) | `#464a52` | `#a9acb4` |
| Text 3 | `--text-3` (`--ink-3`) | `#666a73` | `#868a94` |
| Accent | `--accent` | `#2d5bd6` | `#8aa8f2` |
| Accent as text | `--accent-text` | `#2d5bd6` | `#8aa8f2` |
| Accent soft (selection, focus halo) | `--accent-soft` | `#e6ecfb` | `#18213a` |
| Text on accent | `--on-accent` | `#ffffff` | `#0f1012` |
| Success | `--success` (`--in`) | `#177244` | `#52bb87` |
| Success soft | `--success-soft` | `#e3f3ea` | `#14271d` |
| Warning | `--warning` (`--alert`) | `#8a5a00` | `#d9a847` |
| Warning soft | `--warning-soft` | `#f8ecd2` | `#2a2113` |
| Danger | `--danger` (`--owed`) | `#c0332a` | `#ee7d72` |
| Danger soft | `--danger-soft` | `#fbe6e3` | `#2d1815` |
| Focus ring | `--focus-ring` | `#2d5bd6` | `#a3bbf6` |
| Primary button | `--action` = text-1 | `#111214` | `#ececee` |

"Slightly upward" from monochrome: the accent is a single blue, and green/amber/red appear only as status. Nothing else, no per-section colours, no gradients.

Why blue and not green: green already means "money in / success" and the old system spent four hues on meaning (green, blue, terracotta, amber). Merging them into one accent plus three statuses removes the ledger-colour guesswork. Owed money uses danger red, because the owner's reaction is the same (act on it); ageing is shown by number of days and bar density, not by new hues.

### 2.2 Contrast (WCAG 2.2, computed, not eyeballed)

Text on surfaces (needs 4.5:1 for normal text, 3:1 for 18px+ or 14px bold):

| Pair | Light | Dark |
|---|---|---|
| text-1 on bg | 17.6 | 16.1 |
| text-1 on surface-1 | 18.7 | 15.2 |
| text-2 on bg | 8.4 | 8.4 |
| text-2 on surface-2 | 7.9 | 7.4 |
| text-3 on bg | 5.1 | 5.5 |
| text-3 on surface-1 | 5.4 | 5.2 |
| text-3 on surface-2 | 4.8 | 4.9 |
| text-3 on surface-3 | 4.4 (fails) | 4.4 (fails) |
| accent on bg | 5.5 | 8.1 |
| accent on surface-1 | 5.9 | 7.7 |
| on-accent on accent | 5.9 | 8.1 |
| success on surface-1 | 6.0 | 7.5 |
| warning on surface-1 | 5.9 | 8.2 |
| danger on surface-1 | 5.6 | 6.7 |
| success on success-soft | 5.2 | 6.6 |
| warning on warning-soft | 5.1 | 7.3 |
| danger on danger-soft | 4.7 | 6.2 |
| accent on accent-soft | 5.0 | 6.8 |

Rules that follow: text-3 is never used on surface-3 (use text-2 there). Placeholder and hint text is text-3. Status text (success, warning, danger) always has a word or icon, never colour alone. Borders that identify a control (inputs, checkboxes) use border-strong and meet 3:1 against the page only in light (`#d0d0cb` on `#fff` is 1.5:1, so inputs also use a 1px border-strong plus a visible fill difference; for checkbox and switch off-state use text-3 for the outline). Re-run the check whenever a value changes.

### 2.3 Dark mode rules

- Elevation is lightness: bg `#0f1012` < surface-1 `#16171a` < surface-2 `#1c1d21` < surface-3 `#25262b`. A dialog is surface-1 over a darker scrim, a menu is surface-1 plus a 1px white-at-7% ring, not a heavy shadow.
- No pure `#000` and no pure `#fff` text. Page tint is a faint cool grey, shared with light mode so the brand feels the same.
- Accents and statuses are lighter and calmer than in light mode (the blue goes from `#2d5bd6` to `#8aa8f2`). Soft backgrounds are deep, low-chroma tints.
- Shadows are nearly invisible on dark, so depth comes from surface step plus hairline ring.
- Default follows `prefers-color-scheme`; a Light / Dark / System switch in Settings sets `data-theme` on `<html>`. The developer portal defaults to dark.
- Photos and screenshots on the website get `filter: brightness(.92)` in dark, not inversion.

---

## 3. Typography

Fonts (already bundled): **Source Sans 3** for Latin and digits, **Noto Nastaliq Urdu** for Urdu body and headings, **Noto Naskh Arabic** for small dense Urdu (table cells, badges) and as fallback. Weight 400 body, 600 emphasis, 650 only for the largest figures. No italics, no all-caps labels, no letter-spaced eyebrows.

### 3.1 Scale (Latin)

| Token | Size | Weight | Line height | Use |
|---|---|---|---|---|
| `--text-xs` | 12px | 500 | 1.45 | meta, badges, kbd |
| `--text-sm` | 13px | 400/500 | 1.45 | secondary text, table head, small buttons |
| `--text-base` | 14px | 400/600 | 1.45 | desktop UI body, table cells, buttons |
| `--text-md` | 16px | 400/600 | 1.6 | reading text, all phone body text, inputs on phones, h4 |
| `--text-lg` | 20px | 600 | 1.2, -0.01em | section titles, dialog titles, answers on phone |
| `--text-xl` | 24px | 600 | 1.2, -0.02em | page titles, KPI values |
| `--text-2xl` | 32px | 600 | 1.2, -0.02em | big figure on Today, marketing h2 |
| `--text-3xl` | 44px | 600 | 1.1, -0.02em | marketing h1, hero figure |

Line length: 60-70 characters for text blocks (`max-width: 62ch`), never full width. Headings never wrap to a single orphan word (`text-wrap: balance`).

### 3.2 Urdu (Nastaliq)

- Size: 1.12x the Latin size at the same role (14 becomes 15.7, 16 becomes 18, 24 becomes 27). Implement with `font-size: calc(var(--text-base) * var(--urdu-scale))`.
- Line height: 1.9 for UI text, 2.1 for running text, 1.7 for headings (tokens `--lh-ui`, `--lh-body`, `--lh-tight` switch automatically under `:lang(ur)`). Nastaliq stacks glyphs diagonally; 1.5 clips. Inputs and buttons need `min-height` to match, not a fixed `line-height: 1`.
- Dense contexts (table cells, badges, toasts) use `--font-urdu-compact` (Naskh) at 1.0x with line-height 1.7.
- No letter-spacing and no negative tracking on Urdu. No bold above 600 (Nastaliq at 700 closes up).
- Mixed text: Latin digits and "Rs" stay in Source Sans (the font stack lists it first). Wrap numbers and amounts in `<bdi>` or `dir="ltr"` inside RTL sentences.
- Align the first baseline of Urdu and Latin labels by giving both the same box height, not by fudging margins.

### 3.3 Numbers

All money and counts use `font-variant-numeric: tabular-nums;` and are right-aligned in tables (left in RTL mirrored: use `text-align: end`). Format `Rs 12,500`: "Rs" at 0.72em in text-2 colour, figure at full size. Negative and owed amounts carry a sign or word, not only red.

---

## 4. Spacing, radius, shadow, motion

**Spacing (4px base).** `--s-1` 4, `--s-2` 8, `--s-3` 12, `--s-4` 16, `--s-5` 24, `--s-6` 32, `--s-7` 48, `--s-8` 72. Inside a component: 8, 12 or 16. Between components: 16 or 24. Between sections: 32 or 48. Desktop page padding 32, phone 20. Start with too much space and remove it (it is easier to tighten than to add air later). Dense tables are the one place to go tight (row 40px).

**Radius.** `--radius-sm` 6px (kbd, small tags, checkbox), `--radius` 10px (buttons, inputs, cards, menus, dialogs, images), pill 999px (badges, chips, segmented thumb). Bottom sheets round the top corners at 16px. Nested corners: inner radius = outer radius minus padding. `--radius-lg` still exists but equals 10px; do not add a third size.

**Shadow (two levels).** 1: `--shadow-1`, nearly flat, for raised cards on hover and toasts. 2: `--shadow-pop` for menus, popovers, dialogs; `--shadow-sheet` for the phone sheet. Resting cards have no shadow: a surface-1 card on the `--bg` page, with a 1px `--border-subtle`, only if the tone difference is too small. Never border plus shadow.

**Motion.** Press 100ms (`--dur-press`), hover/colour 140ms (`--dur-fast`), open/close 200ms (`--dur`), sheets 260ms. Easing `--ease-out` for entering, `--ease-drawer` for sheets. Animate only `transform`, `opacity`, `background-color`, `color`. Press = `scale(.97)`. Menus and popovers grow from their trigger (`transform-origin`). No bounces, no looping decoration, no scroll-triggered reveals in the app; on the website one orchestrated entrance on the hero is enough. Under `prefers-reduced-motion: reduce`, replace movement with a plain fade or nothing and stop skeleton shimmer.

---

## 5. Layout per surface

### 5.1 Desktop console (Operate)

- **One left sidebar, 232px, at most 6 items in 2 groups.** Proposed: Today, Ask, Customers, Money | Stock, Reports. Records, Import, Phones and Settings move behind a "More" row, the account menu (bottom of sidebar) and the command palette. Items 36px tall, icon 18px plus label 14px, selected item gets `--surface-2` and text-1, others text-2. No section headings in caps. Collapsible to 64px icon rail.
- **Command palette** (Ctrl/Cmd+K, also the search field at top): one ranked list of places, actions ("Record a sale") and people (customers). Shows recents before typing, shortcut hints beside rows. Bilingual: matches Urdu and Roman Urdu.
- **Content max-width 1040px**, centred, padding 32px; tables may go to 1200. Never stretch text across a 1920px screen.
- **Page header:** title (24px) left; one primary button right; optional one-line description in text-2 below (max 62ch). No breadcrumbs, no tab strip under the title unless the page has real sub-views (then a segmented control, max 4).
- **Today** is a single column: the sentence answer first ("Aaj Rs 48,200 ki sale hui"), then 3-4 KPI tiles in one row, then "needs attention" list (owed, low stock, expiry) as plain rows. No chart unless it answers a question.
- **Tables:** row 40px (compact) or 48px (comfortable, default on Customers); header 13px text-2 on `--surface-2` or none; hairline between rows only; no vertical lines, no zebra; money right-aligned and tabular; the whole row is the click target and opens a right-hand drawer or detail page; row actions appear on hover/focus as one `...` button (never a column of 3 icons); sticky header; empty and loading states per section 7.
- **Settings:** one scrolling page with sections, not nested tabs.

### 5.2 Phone "talk" screen (Operate, touch first)

- Single screen, three zones: top (shop name, status dot for PC reachability, avatar menu), middle (the conversation: the latest answer as large text at 20px, earlier turns collapsed), bottom thumb zone (the mic).
- **One big mic button:** 72px circle, accent fill, centred, 24px above the safe-area inset; a 20px type-instead input pill sits beside it (collapses to an icon). While listening it grows a soft ring (opacity only) and shows live text. Nothing else competes with it.
- **Bottom sheet for details:** source rows, Undo, confirm-with-PIN all open as a sheet (grab handle, 16px top radius, max 90dvh, swipe to dismiss). Never navigate away from the talk screen to see why a number is right.
- Navigation: at most 3 destinations (Talk, Customers, More) as a bottom bar, 56px tall, icon plus label. No hamburger.
- Targets 48px or larger, 12px apart. Body 16px so iOS/Android do not zoom inputs. Use `100dvh`, safe-area insets, `touch-action: manipulation`, and `-webkit-tap-highlight-color: transparent`.
- If the PC is off or the mic is denied, say so in a banner at the top with the one next step, and show the typed path.

### 5.3 Website (Persuade, EN and Urdu RTL)

- **Hero:** left-aligned (right-aligned in Urdu) h1 at 44px in plain words ("Ask your books in Urdu"), one supporting sentence, one primary button and one text link. To the right, a real screenshot of the phone talk screen or desktop Today in a device-free frame (10px radius, 1px hairline, soft shadow-2). One hard fact visible without scrolling ("Your data stays on the shop computer").
- **One idea per section, one screen each:** four claims from PRODUCT (voice, data stays, numbers never invented, works with your POS), each with a real UI crop beside two lines of text. No icon grids, no three-card rows of identical boxes, no fake testimonials, logos or numbers (there are no users yet).
- Max width 1120px, 12-column grid, section padding 96px desktop / 56px phone, text blocks 62ch.
- **Nav:** wordmark, 4 links (Features, Downloads, Support, Team), language toggle (EN | اردو) and one button. The toggle flips `dir` and `lang` and swaps font stacks; it remembers the choice. Footer: three short columns and legal links.
- Light and dark follow the system. Keep the marketing page quieter than the app: no gradients, no glow, no parallax, no scroll-jacking. Lighthouse 95+ (fonts `swap`, images with dimensions, no layout shift).

### 5.4 Staff console (internal)

Same shell as the shop console (one sidebar: Shops, Devices, Usage, Audit, Requests), denser tables (row 36px), always show timestamps and IDs in tabular mono-width digits. Danger actions need a typed word.

### 5.5 Developer portal (internal, dark first)

- Defaults to dark. One sidebar with 5 items maximum: Requests, Quality, Evals, Memory, Errors. A top-right command palette.
- Content uses the same tokens. Code and JSON in a mono face (`ui-monospace, "Cascadia Mono", Consolas, monospace`) at 13px on `--surface-2` with a 1px hairline. Log rows 32px. Status shown as small dot plus text, not coloured fills.
- Never show owner data without the redaction notice. Requests page never shows the owner's questions (already a rule).

---

## 6. Component specs

Common rules: focus-visible is a 2px `--focus-ring` outline with 2px offset (mouse focus shows nothing). Disabled = 45% opacity, `cursor: not-allowed`, still readable. Hover only inside `@media (hover: hover)`. Loading keeps the control's width and swaps content for a 16px spinner. Min target 40px desktop, 48px phone.

**Button.** Radius 10. Weight 600, `--text-base`. Sizes: sm 32px (13px, padding 12), md 40px (14px, padding 16), lg 48px (16px, padding 24, phone default). Variants:
- Primary: bg `--action` (ink), text `--on-action`; hover `--action-hover`; active scale .97. One per view.
- Secondary: bg `--surface-1`, 1px `--border-strong`, text text-1; hover bg `--surface-2`.
- Ghost: transparent, text text-2; hover bg `--surface-2`, text text-1.
- Danger: secondary look with `--danger` text; hover `--danger-soft`. The destructive confirm inside a dialog is the filled version (`--danger` bg, `--on-danger` text).
- Icon-only: square at the same height, required `aria-label`.

**Input.** Height 40 (48 on phone), padding 0 12, radius 10, bg `--surface-1`, 1px `--border-strong`, text `--text-base` (16 on phone). Hover border `--text-3`. Focus: border `--accent`, 3px halo `--accent-soft`. Error: border `--danger` plus a message under it in `--danger` 13px. Disabled: bg `--surface-2`. Label above, 13px 600 text-1; hint below in text-3. Money field shows "Rs" as a prefix in text-3.

**Select.** The input style with a 16px chevron at the inline end; opens a menu (below) rather than a native list on desktop; native on phone.

**Table.** See 5.1. Cell padding 12/16 (compact 8/12). Header 13px 500 text-2. Selected row `--surface-3`; hover `--surface-2`. Numbers tabular, `text-align: end`. Overflow scrolls inside the wrapper, sticky first column on phone.

**Card.** bg `--surface-1`, radius 10, padding 16 or 24, no shadow, border `--border-subtle` only in light and only when on `--bg`. Interactive card: hover bg `--surface-2` (not a lift), focus ring, whole card clickable. No card inside a card; use a hairline divider.

**Badge / status pill.** Height 22, padding 0 8, radius pill, 12px 500. Neutral = `--surface-2` + text-2; success, warning, danger = soft bg + status text colour, always with a word and an optional 6px dot. Max 4 kinds. No dashed outlines, no inset borders.

**Toast.** Bottom centre (phone: above the bottom bar). bg `--text-1` with `--bg` text (inverted), radius 10, padding 12/16, `--shadow-1`, 14px. Contains one sentence and at most one action ("Undo"). Enters 200ms fade plus 8px rise; auto-dismiss 5s, pauses on hover, 8s if it holds Undo. Errors do not auto-dismiss and use `--danger` bg. Announce with `role="status"`.

**Dialog.** Width 480 (wide 640), radius 10, bg `--surface-1`, `--shadow-pop`, scrim `--scrim`. Header: title 20px, one-line description text-2; body padding 24; footer right-aligned buttons (secondary left of primary), no tinted footer. Enters with 200ms scale .97 to 1 plus fade. Esc closes, focus is trapped and returned. PIN dialog shows six 48px digit cells.

**Bottom sheet (phone).** Full width, 16px top radius, grab handle 36x4, padding 20, max 90dvh, 260ms `--ease-drawer`, backdrop tap closes, drag to dismiss. Used for details, source rows, confirmations.

**Menu.** radius 10, padding 4, item 36px, 14px, hover `--surface-2`; separators are hairlines; destructive item in `--danger`. Grows from trigger.

**Empty state.** Left-aligned, max 46ch: 20px icon in text-3, one-line title (16px 600), one sentence in text-2 saying what will appear and how to start, one button. No illustrations. Customers: "No customers yet. Say 'Ali ko 500 udhaar' or add one."

**Skeleton.** Blocks the exact size of the content (height 14 for text, 40 for rows), bg `--surface-2`, radius 6, shimmer `--surface-3` at 1.4s linear (off under reduced motion). Appears after 150ms of waiting, never as a flash. Used for tables and KPI values, not for buttons.

**Tabs (segmented).** One style only: a 32-36px pill track in `--surface-2`, padding 3, items 13-14px 500 text-2; the selected item is `--surface-1` with text-1 and `--shadow-1` (in dark: `--surface-3`). Max 4 items, never wrap, never nested. Underline tabs and chips as filters are retired; filters use a segmented control or a single "Filter" menu.

**Sidebar item.** Height 36, padding 0 12, radius 10 (inside a 8px-padded sidebar), icon 18, gap 12, 14px 500 text-2. Hover `--surface-2`. Selected `--surface-2` plus text-1 (no accent bar, no coloured fill). Badge counts right-aligned 12px text-3, tabular.

**KPI tile.** No border, no fill: label 13px text-2 above, value 24px 600 tabular, optional delta 13px (success or danger text with sign and arrow) below. Four tiles in a row separated by space or one hairline; the tile that is a link gets hover `--surface-2`, radius 10. Max 4 tiles.

**Banner.** One line, radius 10, soft status bg, icon plus sentence plus optional action. Used for offline PC and demo data (persistent).

---

## 7. What made the old UI look 2013 (delete these)

Found in the current `components.css` and `tokens.css`:

1. **Borders everywhere.** Inputs, secondary buttons, chips, tabs, menus, figure rows, tables, dialog footers and measure bars each carry their own 1px `--rule-strong`. Modern UIs separate with surface tone and space; keep only row hairlines and input borders.
2. **Double-encoded badges.** `.stamp` draws a tinted fill plus an inset 1px outline in the same colour, and `.tag-preview` is a dashed outline. Both read as skeuomorphic "stamps". Use a soft fill, no outline.
3. **Hatch and outline fills.** `.pat-hatch` and `.pat-outline` encode age with diagonal stripes. Clever, but it looks like a print chart from 2013. Encode age with the number of days and bar length instead.
4. **Four semantic hues plus ink** (green, blue, terracotta, amber). Too many colours for "near-monochrome". Collapse to one accent and three statuses.
5. **Dark mode drops "sunken" below the page** (`#0a0e12` under `#0e1318`) and uses a blue-green tint, so wells look like holes and nothing reads as raised. Raise by lightness instead.
6. **Four radii in use** (3, 4, 6, 8, 12 appear). Collapse to 6, 10, pill.
7. **Tabs, segmented control, chips and link-buttons all coexist** as separate ways to switch a view. Keep the segmented control.
8. **Underline-tab strips and `border-bottom` page headers** cut every page into bands. Use space.
9. **A visual language with its own vocabulary** (Stamp, Measure, Spine, Say, State). Rename and simplify to badge, bar, row, answer, state so the whole product is learnable.
10. **Button heights 32 / 38 / 48, text 15px at weight 560.** Uneven sizes and odd weights. Use 32 / 40 / 48 and weights 400 / 600.
11. **Inverted ink toast with a hard `box-shadow` pop** and heavy `--shadow-pop` blur (`0 12px 32px`) on menus. Use two quiet levels.
12. **Shimmer gradient skeletons that loop forever** at 1.4s. Show after 150ms and stop on reduced motion.
13. **Paper-and-ink metaphor in naming** (`--paper`, `--ink`, `--rule`). Fine as legacy aliases, but new code should use `--bg`, `--text-1`, `--border-subtle`.
14. **Undefined variables:** `--color-danger` and `--border-subtle` are referenced but never defined (`settings.js`, `site.css`). The proposed tokens define them.
15. **Dense mixed icon and text rows** (3-icon action columns). Use a single `...` menu.

---

## 8. How to prompt for this design (for the owner)

Paste this at the start of any request to an AI tool, then describe the screen:

> Follow `docs/DESIGN.md` and use only the tokens in `static/common/tokens.css`. No new colours, sizes, radii or shadows. One accent, status colours only for status. Primary button is ink. One primary action per view. Fewer boxes: group with space, then hairlines, then cards. Type scale 12/13/14/16/20/24/32/44, tabular numbers for money. Urdu must work: RTL with logical CSS, Nastaliq at 1.12x size and line-height 2. Dark mode must be checked in the same change. Show the real empty, loading and error states. Do not add illustrations, gradients, glows, tabs inside tabs, or more than 6 sidebar items. Tell me what you removed, not only what you added.

Habits that make AI output better (from what practitioners report works):

- **Give tokens first, then ask for the screen.** Models stay inside a defined palette, scale and radius; they drift without one.
- **Name what to avoid.** "No purple gradients, no icon-in-a-circle card grids, no glassmorphism, no centred hero with three cards" changes output more than "make it modern".
- **Point at references, not adjectives.** "Linear's sidebar and table density, Mercury's calm KPI row, Things' empty state" beats "clean and minimal".
- **Real content.** Use real Urdu and Roman Urdu strings and real amounts; lorem ipsum produces generic layouts.
- **Brief like a designer:** who uses it, the one job of the screen, the one primary action, what happens when it is empty, offline or wrong.
- **Look at a screenshot** in light, dark, Urdu and phone width before approving; ask for a self-critique and one thing to remove.
- **Iterate on one dimension at a time:** layout, then type, then colour, then motion.

---

## 9. Rollout order (suggested)

1. Swap in `tokens.proposed.css` (names are compatible; the look changes at once). Check dark mode first.
2. Update `components.css`: radius, button heights, remove stamp outlines and hatch fills, segmented tabs, new toast and dialog footer.
3. Desktop sidebar from ten to six items plus the command palette.
4. Phone talk screen: one mic, bottom sheet for details.
5. Website: hero with real screenshots, one idea per screen, Urdu toggle.
6. Internal consoles: dark default for the developer portal.

---

## 10. Sources

Research was secondary summaries and practitioner write-ups; treat hex values as informed starting points that were contrast-checked here, not as copies of anyone's brand.

- Linear: how they redesigned their UI and theme system (base, accent, contrast variables in LCH): https://linear.app/now/how-we-redesigned-the-linear-ui and https://linear.app/blog/a-design-reset
- Linear aesthetic decoded (tokens, density, keyboard-first): https://www.buildmvpfast.com/blog/linear-aesthetic-tokens-density-keyboard-first-ux-2026
- Linear patterns worth copying: https://gunpowderlabs.com/2024/12/22/linear-delightful-patterns
- 2026 website design roundups (Stripe, Vercel, Linear, Mercury, Notion): https://www.uxpin.com/studio/?p=31651 and https://framerwebsites.com/blog/best-website-design-2026 and https://azurodigital.com/saas-website-examples/
- Awwwards collections (for browsing): https://www.awwwards.com/websites/
- Dark mode: https://m2.material.io/design/color/dark-theme , https://developer.apple.com/design/human-interface-guidelines/dark-mode , https://www.toptal.com/designers/ui/dark-mode-ui-design-tips , https://uxplanet.org/8-tips-for-dark-theme-design-8dfc2f8f7ab6
- Command palettes and sidebars: https://dev.to/thekitbase/cmdk-is-the-new-hamburger-menu-why-command-palettes-are-taking-over-saas-81d , https://brainy.ink/paper/the-death-of-the-sidebar , https://raycast.com/blog/a-fresh-look-and-feel
- Design for non-designers: https://dev.to/doabledanny/11-easy-ui-design-tips-for-web-devs-j3j , https://dev.to/tracymakes/design-for-non-designers-part-1-28m2
- Refactoring UI tactics (fewer borders, spacing scale, grayscale first), summarised: https://refactoringui.com/ and https://rjseymour66.github.io/webdev/refactoring-ui/
- Prompting AI tools for non-generic UI: https://platform.claude.com/cookbook/coding-prompting-for-frontend-aesthetics , https://trends.daisyui.com/how-to-make-ai-ui-less-generic/ , https://www.nngroup.com/articles/vague-prototyping/ , https://uxplanet.org/i-tried-to-make-claude-code-stop-producing-ai-slop-fa594f6b5981
- Urdu layout and Nastaliq: https://www.w3.org/TR/arab-ur-lreq/ , https://m2.material.io/design/typography/language-support.html , https://behdad.org/urdu/
- Skills applied: taste-skill (one system, real product UI, no captions, one section per screen), frontend-design (restraint, subject-specific choices, copy as design), impeccable (modes: Operate vs Persuade, craft floor).
