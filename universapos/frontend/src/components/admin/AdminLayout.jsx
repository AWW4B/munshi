import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { endpoints } from "../../api/endpoints";
import { setActingBusiness } from "../../api/client";
import { Icon } from "../ui/Icon";

// Platform Console navigation — deliberately tiny and different from the
// shop app: the console manages tenants, it does not sell anything.
const CONSOLE_NAV = [
  { to: "/admin", end: true, icon: "business", label: "Tenants" },
  { to: "/admin/agents", icon: "agent", label: "AI Agents" },
  { to: "/admin/ai", icon: "ai", label: "AI Activity" },
];

const COLLAPSE_KEY = "adminNavCollapsed";

/** Match a CSS breakpoint from JS, so one button serves both layouts. */
function useMediaQuery(query) {
  const [matches, setMatches] = useState(
    () => typeof window !== "undefined" && window.matchMedia(query).matches,
  );
  useEffect(() => {
    const mq = window.matchMedia(query);
    const onChange = (event) => setMatches(event.matches);
    setMatches(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [query]);
  return matches;
}

/**
 * AdminLayout — the platform super admin's own shell, visually and
 * structurally separate from the shop POS UI (deep-violet chrome, console
 * nav, tenant picker). When the admin "acts as" a shop they leave this
 * shell entirely and browse that shop's Owner UI until they exit back.
 */
export function AdminLayout() {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const [shops, setShops] = useState([]);
  const [navOpen, setNavOpen] = useState(false);
  const narrow = useMediaQuery("(max-width: 900px)");
  const [collapsed, setCollapsed] = useState(
    () => typeof window !== "undefined"
      && window.localStorage.getItem(COLLAPSE_KEY) === "1",
  );
  const acting = Number(localStorage.getItem("actingBusiness")) || null;

  // Tenant picker: every shop except the platform's own business record.
  useEffect(() => {
    endpoints.authShops()
      .then((d) => setShops((d.shops ?? []).filter((s) => s.id !== user?.business_id)))
      .catch(() => {});
  }, [user?.business_id]);

  function enterShop(event) {
    const id = event.target.value ? Number(event.target.value) : "";
    if (!id) return;
    localStorage.setItem("actingBusiness", String(id));
    setActingBusiness(id);
    window.location.href = "/dashboard"; // full reload: re-scope everything
  }

  function exitShop() {
    localStorage.removeItem("actingBusiness");
    setActingBusiness(null);
    window.location.href = "/admin";
  }

  async function handleSignOut() {
    try {
      await signOut();
    } catch { /* local session cleared regardless */ }
    navigate("/login", { replace: true });
  }

  // One button, two layouts: drawer on narrow screens, icon rail on wide ones.
  function toggleNav() {
    if (narrow) {
      setNavOpen((open) => !open);
      return;
    }
    setCollapsed((wasCollapsed) => {
      const next = !wasCollapsed;
      localStorage.setItem(COLLAPSE_KEY, next ? "1" : "0");
      return next;
    });
  }

  const navExpanded = narrow ? navOpen : !collapsed;
  const menuLabel = narrow
    ? (navOpen ? "Close navigation" : "Open navigation")
    : (collapsed ? "Expand navigation" : "Collapse navigation");

  return (
    <div
      className={`app-shell admin-shell${collapsed ? " admin-shell--collapsed" : ""}`}
      data-ui="admin"
    >
      {navOpen && (
        <button className="sidebar-overlay" aria-label="Close navigation"
          onClick={() => setNavOpen(false)} />
      )}
      <aside id="admin-nav" className={`sidebar${navOpen ? " sidebar--open" : ""}`}>
        <div className="brand">
          <span className="brand__mark" aria-hidden="true">P</span>
          <span className="brand__name">
            Platform Console
            <small>Universal POS System</small>
          </span>
        </div>
        <nav aria-label="Platform console">
          <div className="nav-heading">Platform</div>
          {CONSOLE_NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} title={item.label}
              className={({ isActive }) =>
                `nav-link${isActive ? " nav-link--active" : ""}`}>
              <span className="nav-link__icon" aria-hidden>
                <Icon name={item.icon} size={16} />
              </span>
              <span className="nav-link__label">{item.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar__footer">
          <button className="btn btn--ghost btn--sm" onClick={handleSignOut}>
            Sign out ({user?.display_name})
          </button>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <button className="topbar__menu-btn" type="button"
            aria-label={menuLabel} title={menuLabel}
            aria-expanded={navExpanded} aria-controls="admin-nav"
            onClick={toggleNav}>
            <Icon name="menu" size={18} />
          </button>
          <span className="topbar__title">Universal POS System &mdash; Platform Console</span>
          <div className="topbar__spacer" />
          {acting && (
            <>
              <span className="tag acting-chip">
                Viewing shop #{acting}
                {shops.find((s) => s.id === acting)?.name
                  ? ` · ${shops.find((s) => s.id === acting).name}` : ""}
              </span>
              <button className="console-btn" onClick={exitShop}>
                Exit shop view
              </button>
            </>
          )}
          {shops.length > 0 && (
            <div className="console-search">
              <span className="console-search__icon" aria-hidden="true">
                <Icon name="search" size={14} />
              </span>
              <select aria-label="Enter a shop as its owner"
                title="Browse a tenant's POS with full owner rights"
                value=""
                onChange={enterShop}>
                <option value="">Enter a shop&hellip;</option>
                {shops.map((s) => (
                  <option key={s.id} value={s.id}>{s.name}</option>
                ))}
              </select>
            </div>
          )}
          <span className="console-chip">{user?.role}</span>
        </header>
        <main className="page">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
