# 001 — Calm the desktop console's motion

- **Status**: DONE (applied in the working tree on 2026-11-17)
- **Commit**: 4b2b01f (plus uncommitted console work)
- **Severity**: HIGH
- **Category**: Purpose & frequency, Physicality, Performance, Accessibility
- **Estimated scope**: 6 files, small

## Problem

1. `common/components.css:276,308` and `app/desktop/desktop.css:332`: Measure, Spine and day bars run a grow keyframe (`scaleX(0)` / `scaleY(0.04)`) every time they are inserted. Search keystrokes, sorting, the density switch, language changes and live refreshes all re-insert them, so figures the owner is reading regrow tens of times a day.
2. `app/desktop/desktop.css:91`: the customer detail panel slides in (220ms translate) on every open, including Enter from the keyboard.
3. `common/base.css:69`: reduced motion sets every duration to `0.01ms !important`, which also removes the gentle opacity fades the components define.
4. `common/components.css:230` + `common/lib.js:208`: menus always rise from below (`translateY(6px)`), even when they drop down from their button.
5. `common/components.css:85`: tab underline grows from the centre over 220ms; tabs are clicked tens of times a day and the page rebuilds anyway.
6. `common/components.css:178`: skeleton shimmer animates `background-position` with `ease-in-out` (paint every frame, wrong curve for constant motion).
7. `app/desktop/desktop.css:138`: a new answer in Ask fades in with built-in `ease-out` and no movement.

## Target

- Drawings grow only on the first render of a page reached by navigation; any re-render inside the page (or caused by refresh or language) shows them at rest. Mechanism: the shell adds `is-settled` to `.dx-page` 400ms after a navigation render, or immediately for in-place re-renders; CSS `.dx-page.is-settled :is(.measure-seg, .spine-bar, .day-bar) { animation: none; }`.
- Detail panel: `animation: fade-in 150ms var(--ease-out)` (opacity only), and none when opened from the keyboard (`[data-instant]`).
- Reduced motion: no blanket rule. Movement is removed per component; opacity fades stay (≤150ms). Infinite loops stop.
- Menus: `menu-in` from `translateY(-4px) scale(0.97)` when dropping down, `translateY(4px)` when opening upward; 160ms `var(--ease-out)`; origin stays `var(--origin)`.
- Tabs: no transition.
- Shimmer: `::after` overlay moving with `transform: translateX(-100%→100%)`, 1.4s `linear`.
- Ask exchange: `rise-in` from `opacity: 0; translateY(6px)`, `var(--dur)` (220ms) `var(--ease-out)`.

Curves come from `common/tokens.css`: `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)`, `--ease-drawer: cubic-bezier(0.32, 0.72, 0, 1)`.

## Boundaries

- Motion properties only, plus the `is-settled` / `data-instant` / `data-flip` hooks.
- Do not change the palette (Ctrl+K) — it correctly has no animation.
- No new dependencies.

## Verification

- `python -m pytest tests/test_frontend_assets.py` (reduced-motion check must still pass).
- Feel check: type in the customer search; bars must not regrow. Open a customer with Enter; the panel appears instantly. Open the account menu near the bottom; it drops from the button. Turn on reduced motion in the OS; dialogs fade, nothing slides.
