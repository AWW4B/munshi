import { Link } from "react-router-dom";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { formatDay } from "../../lib/format";
import { WebDashboardCard } from "./WebDashboardCard";

/** The web dashboard, and the other businesses when there is more than one. */
export default function BusinessPage() {
  const { data, loading, error, refetch } = useResource(() => endpoints.listBusinesses(), []);

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  const items = data?.items ?? [];

  return (
    <>
      <h2>Business</h2>
      <p className="muted">The shop’s name is changed under <Link to="/settings">Shop details</Link>.</p>
      <WebDashboardCard />
      {items.length > 1 && (
        <section>
          <h3>Your businesses</h3>
          <ul className="attention">
            {items.map((b) => (
              <li key={b.id}><span>{b.name}{b.id === data.current ? " (this shop)" : ""}</span>
                <span className="muted">Since {formatDay(b.created_at)}</span></li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
