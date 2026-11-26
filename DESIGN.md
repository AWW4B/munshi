# DESIGN — Munshi design system (skeleton)

Status: skeleton from the tokens already in code (`cloud/munshi_cloud/static/common/tokens.css`). The full system comes from the deep-research pass before any UI redesign (master prompt Phase 0.1, applied in Phase 7). Until then, every UI change uses only these tokens.

## Principles (to be refined by research)
- One idea per screen; the common task (a sale) needs no admin screen.
- Calm by default; colour only for meaning (money owed, error, success).
- Urdu and English are equals: RTL/LTR mirror correctly; Urdu reading text uses Nastaliq, dense UI uses Naskh.
- Nothing overlaps, clips or hides at the minimum window size, in either theme or language.

## Tokens in use
- **Type:**
  - Families: `--font-sans` (Source Sans 3); `--font-urdu` (Noto Nastaliq Urdu) for reading; `--font-urdu-compact` (Noto Naskh Arabic) for dense UI; `--font-mono`.
  - Scale: xs 12 · sm 13 · base 14 (desktop body) · md 16 (phone body, inputs) · lg 20 · xl 24 · 2xl 32 · 3xl 44.
- **Colour, light theme:**
  - Surfaces: `--bg` #f8f8f6, `--surface-1` #fff, `--surface-2` #f1f1ee, `--surface-3` #e7e7e3.
  - Text: `--text-1` #111214, `--text-2` #464a52, `--text-3` #666a73.
  - Accent: `--accent` #2d5bd6 (hover #2349b3, soft #e6ecfb).
- **Colour, dark theme:** its own surfaces (`--bg` #0f1012, `--surface-1` #16171a, `--surface-2` #1c1d21). Phase 7 tunes it as a designed dark mode, not an inversion.
- **Radius:** sm 6 · default 10 · sheet 16 (phone sheets only) · pill.
- **Elevation:** `--shadow-1`, `--shadow-pop`, `--shadow-sheet`.

## Layout rules learned from the audit
- Never put `position: sticky` inside `.table-wrap` (overflow-x): the wrapper becomes the sticky container and the element floats over rows. Totals rows stay in normal flow.
- The desktop status bar stays in the document flow; only the Ask composer is pinned.
- Cells with `dir="auto"` keep their alignment pinned to the page's start edge.

## To do (Phase 7)
Research write-up (hierarchy, spacing, type scale, motion) → final tokens → components → website colour scheme only (layout already approved) → tuned dark mode → layout audit re-run after every theme change.
