# UniversaPOS Frontend

React single-page application for UniversaPOS (Vite + React 18 + React Router 6).

## Structure

```
src/
  api/           HTTP client + endpoint catalogue (single source of API truth)
  app/           Router, route guards
  components/
    fields/      Shared custom-field renderer (works for core + builder fields)
    layout/      App shell: sidebar, topbar, global search
    ui/          Design-system primitives (Button, Modal, Toast, …)
  context/       Auth, settings, toast, confirm providers
  hooks/         useResource (fetch state machine), useDebouncedValue
  lib/           Formatting helpers (money, dates)
  pages/         One folder per feature; route-level code splitting
```

## Workflows

```bash
npm install        # once
npm run dev        # dev server on :5173, proxies /api to the backend on :8600
npm run build      # production bundle → dist/ (served by FastAPI)
```

Run the backend as usual (`python run.py` in the repo root) and open
http://127.0.0.1:8600 for the built app, or http://localhost:5173 during
front-end development.

## Conventions

- Pages never build URLs directly; they call `endpoints.*` from `src/api`.
- Errors surface through the toast system or `ErrorBanner`; 401s globally
  sign the user out via the auth provider.
- Builder/custom fields render through `FieldInput`, so any new field type
  added in `app/builder.py` needs a matching case there only.
- Every route is lazy-loaded (`React.lazy`) except the layout.
