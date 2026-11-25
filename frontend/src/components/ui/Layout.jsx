import { Icon } from "./Icon";

/**
 * Page-level layout primitives.
 *
 * The app shell renders <PageContainer> around the router outlet, so every
 * page automatically gets the same max width, gutters and vertical rhythm
 * (see the "Spacing system" block in styles/global.css).
 */

export function PageContainer({ children, className = "" }) {
  return (
    <main className={`page${className ? " " + className : ""}`}>
      {children}
    </main>
  );
}

/** Title + subtitle on the left, actions on the right. Wraps on small screens. */
export function PageHeader({ title, subtitle, actions, eyebrow, className = "" }) {
  return (
    <header className={`page-head${className ? " " + className : ""}`}>
      <div className="page-head__main">
        {eyebrow ? <span className="page-head__eyebrow">{eyebrow}</span> : null}
        <h2>{title}</h2>
        {subtitle ? <div className="page-head__sub">{subtitle}</div> : null}
      </div>
      {actions ? <div className="page-head__actions">{actions}</div> : null}
    </header>
  );
}

/** Paper panel: padding, 12px radius, hairline border, soft shadow. */
export function Card({ title, subtitle, actions, children, className = "", ...rest }) {
  const hasHead = Boolean(title || actions);
  return (
    <section className={`card${className ? " " + className : ""}`} {...rest}>
      {hasHead ? (
        <div className="card__head">
          <div className="card__head-text">
            {title ? <h3>{title}</h3> : null}
            {subtitle ? <p className="card__head-sub">{subtitle}</p> : null}
          </div>
          {actions}
        </div>
      ) : null}
      {children}
    </section>
  );
}

/** 4-up on desktop, 2-up on tablet, 1-up on mobile (CSS grid). */
export function KpiGrid({ children, className = "" }) {
  return (
    <div className={`kpi-grid${className ? " " + className : ""}`}>
      {children}
    </div>
  );
}

export function StatCard({ icon, label, value, hint }) {
  return (
    <div className="card kpi">
      <div className="kpi__label">
        {icon ? <Icon name={icon} size={15} /> : null}
        {label}
      </div>
      <div className="kpi__value">{value}</div>
      {hint != null && hint !== "" ? (
        <div className="kpi__hint muted">{hint}</div>
      ) : null}
    </div>
  );
}

export function EmptyState({ icon = "reports", title, children }) {
  return (
    <div className="empty">
      <Icon name={icon} size={28} className="empty__icon" />
      {title ? <div className="empty__title">{title}</div> : null}
      {children ? <div>{children}</div> : null}
    </div>
  );
}
