# Munshi submission pack

Munshi is a voice-first AI agent that lets shopkeepers who cannot read or operate software run a POS by talking in Urdu. Everything here comes from the project's own notes (`STATE.md`, `NOT_WORKING.md`, `CHANGELOG.md`) and git history. Nothing is invented; gaps are marked `[NEEDS CONFIRMATION]`.

| File | What it is |
|---|---|
| `01_Judge_Access_and_Sample_Inputs.md` | How to get in and five sample inputs for the agent |
| `02_Pitch_Deck.pdf` | 8-slide pitch (uses real app pictures) |
| `03_Judge_One_Page_Summary.pdf` | One page, the eight sections |
| `04_Product_Fact_Sheet.pdf` | One page: evidence, limits, privacy, AI use, contributions |
| `05_Product_Details.md` | Name, pitch (118 characters), domain, team |
| `06_Red_Team_Fixes_Log.md` | Fixes log |
| `_source/` | HTML sources, pictures and `build.js` that makes the PDFs |

## Needs your confirmation
1. **Judge access.** The public installer (v0.8.0) lacks the redesign and the Load demo data button. Publish the next release, approve the demo business, and confirm the model key is set. No demo login exists or is needed (a shop is created on first launch).
2. **Red team.** No critique notes were found. Paste them so the log can name people and issues; the table currently lists only internal audit findings.
3. **Team.** Full names and roles of every member. Found: Awwab Ahmad (90 commits), Abdul Rehman (3), and "Yusuf" (agent path, in notes).
4. **What the online model receives** when answering questions about shop figures (privacy section).
5. **The ask**, and the product name judges should see (Munshi or Universal POS System).
6. **Other AI tools** the team used besides Claude.

## Not produced
- `02_Pitch_Deck.pptx` (no editable source; the HTML source in `_source/` regenerates the PDF).
- A real-user evaluation or Urdu accuracy figure: none exists.
- Screenshots show the app with made-up sample data.
