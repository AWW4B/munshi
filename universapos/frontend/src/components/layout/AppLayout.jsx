import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { useSettings } from "../../context/SettingsContext";
import { useToast } from "../../context/ToastContext";
import { useResource, useDebouncedValue } from "../../hooks/useResource";
import { GlobalSearchResults } from "./GlobalSearchResults";
import { endpoints } from "../../api/endpoints";
import { setActingBusiness } from "../../api/client";
import { Icon } from "../ui/Icon";
import { PageContainer } from "../ui/Layout";
import { AssistantDock } from "../assistant/AssistantDock";

const SHOP_COLLAPSE_KEY = "shopNavCollapsed";

/** Match a CSS breakpoint from JS so one button serves rail and drawer. */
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

const NAV_GROUPS = [
  {
    heading: null,
    items: [
      { to: "/dashboard", icon: "dashboard", label: "Dashboard" },
      { to: "/pos", icon: "pos", label: "Sale" },
    ],
  },
  {
    heading: "Operations",
    items: [
      { to: "/sales", icon: "sales", label: "Sales" },
      { to: "/purchases", icon: "purchases", label: "Purchases" },
      { to: "/stock", icon: "stock", label: "Stock" },
      { to: "/reports", icon: "reports", label: "Reports", staff: true },
      { to: "/ai", icon: "ai", label: "AI Assistant" },
    ],
  },
  {
    heading: "Catalog & People",
    items: [
      { to: "/products", icon: "products", label: "Products" },
      { to: "/customers", icon: "customers", label: "Customers" },
      { to: "/suppliers", icon: "suppliers", label: "Suppliers" },
      { to: "/expenses", icon: "expenses", label: "Expenses" },
    ],
  },
  {
    heading: "Manage",
    owner: true,
    items: [
      { to: "/builder", icon: "builder", label: "Business Builder" },
      { to: "/business", icon: "business", label: "Business" },
      { to: "/users", icon: "users", label: "Users" },
      { to: "/phones", icon: "agent", label: "Phones" },
      { to: "/backups", icon: "backups", label: "Backups" },
      { to: "/audit", icon: "audit", label: "Audit log" },
      { to: "/recycle", icon: "recycle", label: "Recycle bin" },
      { to: "/external", icon: "external", label: "External POS" },
      { to: "/settings", icon: "settings", label: "Settings" },
    ],
  },
];

/** Authenticated application chrome: sidebar, topbar, routed content. */
export function AppLayout() {
  const { user, signOut } = useAuth();
  const { settings } = useSettings();
  const toast = useToast();
  const navigate = useNavigate();
  const isOwner = user?.role === "owner" || user?.role === "superadmin";
  const isSuper = user?.role === "superadmin";
  const isStaff = isOwner || user?.role === "manager";
  const acting = isSuper
    ? (Number(localStorage.getItem("actingBusiness")) || null) : null;
  // Three distinct UIs share this shell: Owner (full shop app), User
  // (manager/cashier — operational only), and the super admin who is here
  // only while acting as a shop. CSS re-themes via [data-ui].
  const ui = isSuper ? "owner-acting" : isOwner ? "owner" : "user";
  const [navOpen, setNavOpen] = useState(false);
  const narrow = useMediaQuery("(max-width: 900px)");
  const [collapsed, setCollapsed] = useState(
    () => typeof window !== "undefined"
      && window.localStorage.getItem(SHOP_COLLAPSE_KEY) === "1",
  );
  const location = useLocation();

  // Expose the active shop UI on <html> so the theme tokens also reach
  // portal content (modals) that renders outside this shell.
  useEffect(() => {
    document.documentElement.dataset.shopUi = ui;
    return () => { delete document.documentElement.dataset.shopUi; };
  }, [ui]);

  // The builder table registry is owner-only on the API; cashiers navigate
  // to lists via search or direct links instead.
  const { data: tables } = useResource(
    () => import("../../api/endpoints").then((m) => m.endpoints.listTables()),
    [isOwner],
    { enabled: isOwner },
  );

  const customNav = useMemo(
    () =>
      (tables?.tables ?? []).map((table) => ({
        to: `/lists/${table.tname}`,
        icon: null,
        dot: table.color,
        label: table.name,
      })),
    [tables],
  );

  const handleSignOut = async () => {
    try {
      await signOut();
      toast.show("Signed out");
    } catch {
      toast.error("Signed out locally, but the server could not confirm logout.");
    } finally {
      navigate("/login", { replace: true });
    }
  };

  // Close the mobile drawer whenever the route changes.
  useEffect(() => setNavOpen(false), [location.pathname]);

  // One button, two layouts: off-canvas drawer on narrow screens,
  // icon rail on wide ones. The choice is remembered per browser.
  function toggleNav() {
    if (narrow) {
      setNavOpen((open) => !open);
      return;
    }
    setCollapsed((wasCollapsed) => {
      const next = !wasCollapsed;
      localStorage.setItem(SHOP_COLLAPSE_KEY, next ? "1" : "0");
      return next;
    });
  }

  const navExpanded = narrow ? navOpen : !collapsed;
  const menuLabel = narrow
    ? (navOpen ? "Close navigation" : "Open navigation")
    : (collapsed ? "Expand navigation" : "Collapse navigation");

  return (
    <div className={`app-shell${collapsed ? " app-shell--collapsed" : ""}`} data-ui={ui}>
      {navOpen && (
        <button
          className="sidebar-overlay"
          aria-label="Close navigation"
          onClick={() => setNavOpen(false)}
        />
      )}
      <aside id="shop-nav" className={`sidebar${navOpen ? " sidebar--open" : ""}`}>
        <div className="brand">
          <span className="brand__mark" aria-hidden="true">U</span>
          <span className="brand__name">
            Universal POS System
            <small>{settings?.shop_name || "Shop console"}</small>
          </span>
        </div>
        <nav aria-label="Main">
          {NAV_GROUPS.map(
            (group) =>
              (!group.owner || isOwner) && (
                <div key={group.heading || "core"}>
                  {group.heading && <div className="nav-heading">{group.heading}</div>}
                  <NavSection
                    items={group.items.filter((i) =>
                      (!i.staff || isStaff) && (!i.superadmin || isSuper))}
                  />
                </div>
              ),
          )}
          {customNav.length > 0 && (
            <>
              <div className="nav-heading">Your lists</div>
              <NavSection items={customNav} />
            </>
          )}
        </nav>
        <div className="sidebar__footer">
          <button className="btn btn--ghost btn--sm" onClick={handleSignOut}>
            Sign out ({user?.display_name})
          </button>
        </div>
      </aside>

      <div className="main-column">
        <Topbar
          shopName={settings?.shop_name}
          role={user?.role}
          isSuper={isSuper}
          actingId={acting}
          ownBizId={user?.business_id}
          onMenu={toggleNav}
          menuLabel={menuLabel}
          navExpanded={navExpanded}
        />
        <PageContainer>
          <Outlet />
        </PageContainer>
        <AssistantDock />
      </div>
    </div>
  );
}

function NavSection({ items }) {
  return (
    <>
      {items.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          title={item.label}
          className={({ isActive }) =>
            `nav-link${isActive ? " nav-link--active" : ""}`
          }
        >
          {item.dot ? (
            <span className="color-dot" style={{ background: item.dot }} />
          ) : (
            <span className="nav-link__icon" aria-hidden>
              <Icon name={item.icon} size={16} />
            </span>
          )}
          <span className="nav-link__label">{item.label}</span>
        </NavLink>
      ))}
    </>
  );
}

function Topbar({ shopName, role, isSuper, actingId, ownBizId, onMenu, menuLabel, navExpanded }) {
  const [query, setQuery] = useState("");
  const [shops, setShops] = useState([]);
  const [acting, setActing] = useState(
    () => Number(localStorage.getItem("actingBusiness")) || "");
  const debouncedQuery = useDebouncedValue(query, 250);
  const inputRef = useRef(null);

  // Super admin: shop picker to act as any TENANT. The super admin's own
  // platform business is never offered — it isn't a shop and holds no data.
  useEffect(() => {
    if (!isSuper) return;
    endpoints.authShops()
      .then((d) => setShops((d.shops ?? []).filter((s) => s.id !== ownBizId)))
      .catch(() => {});
  }, [isSuper, ownBizId]);

  function actAs(event) {
    const id = event.target.value ? Number(event.target.value) : "";
    if (id) localStorage.setItem("actingBusiness", String(id));
    else localStorage.removeItem("actingBusiness");
    setActingBusiness(id || null);
    window.location.reload(); // refetch every resource under the new scope
  }

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === "F2") {
        event.preventDefault();
        inputRef.current?.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <header className="topbar">
      <button
        className="topbar__menu-btn"
        type="button"
        aria-label={menuLabel || "Open navigation"}
        title={menuLabel || "Open navigation"}
        aria-expanded={navExpanded}
        aria-controls="shop-nav"
        onClick={onMenu}
      >
        <Icon name="menu" size={18} />
      </button>
      <div className="global-search">
        <input
          ref={inputRef}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search products, customers, lists…  (F2)"
          aria-label="Global search"
        />
        {debouncedQuery.trim() && (
          <GlobalSearchResults
            query={debouncedQuery.trim()}
            onNavigate={() => setQuery("")}
          />
        )}
      </div>
      <div className="topbar__spacer" />
      {isSuper && shops.length > 0 && (
        <select
          aria-label="Act as shop"
          title="Super admin: view the platform as this shop"
          value={acting}
          onChange={actAs}
          style={{ padding: "4px 8px", borderRadius: 8, border: "1px solid var(--border, #d0d5dd)" }}
        >
          <option value="">My platform account</option>
          {shops.map((s) => (
            <option key={s.id} value={s.id}>{s.name}</option>
          ))}
        </select>
      )}
      <span className="tag">
        {actingId
          ? `Acting as: ${shops.find((s) => s.id === actingId)?.name ?? `#${actingId}`}`
          : isSuper ? "Owner view" : shopName}
      </span>
      {isSuper && actingId && (
        <button
          className="btn btn--sm"
          title="Leave this shop and return to the Platform Console"
          onClick={() => {
            localStorage.removeItem("actingBusiness");
            setActingBusiness(null);
            window.location.href = "/admin";
          }}
        >
          Exit shop view
        </button>
      )}
      <span className="console-chip">{role}</span>
    </header>
  );
}
