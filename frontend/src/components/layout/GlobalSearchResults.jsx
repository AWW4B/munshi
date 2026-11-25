import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../../api/endpoints";

/** Convert legacy hash-router API links to this app's BrowserRouter routes. */
export function normalizeSearchPath(go) {
  if (typeof go !== "string" || !go.startsWith("#/")) return go;
  const path = go.slice(1);
  return path.startsWith("/cx/") ? path.replace("/cx/", "/lists/") : path;
}

/** Debounced global-search dropdown shown under the topbar. */
export function GlobalSearchResults({ query, onNavigate }) {
  const [results, setResults] = useState(null);
  const navigate = useNavigate();

  useEffect(() => {
    const controller = new AbortController();
    setResults(null);
    endpoints.search(query, { signal: controller.signal })
      .then((data) => setResults(data.results ?? []))
      .catch((error) => {
        if (error?.name !== "AbortError") setResults([]);
      });
    return () => controller.abort();
  }, [query]);

  if (results === null) return null;

  return (
    <div className="global-search__results" role="listbox">
      {results.length === 0 && <div className="global-search__item muted">No matches</div>}
      {results.map((result, index) => (
        <button
          key={`${result.kind}-${index}`}
          className="global-search__item"
          onClick={() => {
            onNavigate();
            navigate(normalizeSearchPath(result.go));
          }}
        >
          <strong>{result.kind}</strong> · {result.label}
          <span className="muted">{result.detail}</span>
        </button>
      ))}
    </div>
  );
}
