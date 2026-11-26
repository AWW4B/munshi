/** Full-area loading indicator. */
export function Spinner({ label = "Loading…" }) {
  return (
    <div className="spinner-wrap">
      <div className="spinner" aria-hidden />
      <span className="muted">{label}</span>
    </div>
  );
}

/** Friendly empty-state block. */
export function EmptyState({ icon = "🗂", title, hint, action }) {
  return (
    <div className="empty-state">
      <div className="empty-state__icon" aria-hidden>{icon}</div>
      <div className="empty-state__title">{title}</div>
      {hint ? <div className="empty-state__hint muted">{hint}</div> : null}
      {action}
    </div>
  );
}

/** Inline error banner. */
export function ErrorBanner({ error, onRetry }) {
  if (!error) return null;
  return (
    <div className="error-banner">
      <span>{error?.message ?? "Something went wrong."}</span>
      {onRetry ? (
        <button className="btn btn--ghost btn--sm" onClick={onRetry}>Retry</button>
      ) : null}
    </div>
  );
}
