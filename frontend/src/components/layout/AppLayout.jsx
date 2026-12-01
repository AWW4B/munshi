import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { ScreenHelp } from "./ScreenHelp";
import { useAuth } from "../../context/AuthContext";
import { useSettings } from "../../context/SettingsContext";
import { useToast } from "../../context/ToastContext";
import { useResource, useDebouncedValue } from "../../hooks/useResource";
import { GlobalSearchResults } from "./GlobalSearchResults";
import { endpoints } from "../../api/endpoints";
import { Icon } from "../ui/Icon";
import { PageContainer } from "../ui/Layout";
import { AssistantDock } from "../assistant/AssistantDock";
import { AccountDialog } from "../AccountDialog";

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

// A few areas in the sidebar; each area's screens are tabs above the page.
const AREAS = [
  { label: "Home", icon: "dashboard", tabs: [
    { to: "/dashboard", label: "Today" },
    { to: "/ai", label: "Assistant" },
    { to: "/ai-access", label: "Assistant access", staff: true },
  ] },
  { label: "Sell", icon: "pos", tabs: [
    { to: "/pos", label: "New sale" },
    { to: "/sales", label: "Past sales" },
  ] },
  { label: "Stock", icon: "stock", tabs: [
    { to: "/products", label: "Products" },
    { to: "/categories", label: "Categories", staff: true },
    { to: "/stock", label: "Stock changes" },
    { to: "/purchases", label: "Purchases", staff: true },
    { to: "/orders", label: "Orders", staff: true },
    { to: "/suppliers", label: "Suppliers" },
  ] },
  { label: "Customers", icon: "customers", tabs: [{ to: "/customers", label: "Customers" },
    { to: "/paper-ledger", label: "Paper ledger", ownerOnly: true }] },
  { label: "Money", icon: "expenses", tabs: [
    { to: "/expenses", label: "Expenses" },
    { to: "/cash", label: "Cash drawer" },
    { to: "/income", label: "Other income", staff: true },
    { to: "/reports", label: "Reports", staff: true },
    { to: "/analytics", label: "Analytics", ownerOnly: true },
  ] },
  { label: "Manage", icon: "settings", owner: true, tabs: [
    { to: "/settings", label: "Settings" },
    { to: "/users", label: "Staff" },
    { to: "/phones", label: "Phones" },
    { to: "/whatsapp", label: "WhatsApp" },
    { to: "/business", label: "Business" },
    { to: "/backups", label: "Backup & data" },
    { to: "/builder", label: "Lists" },
    { to: "/recycle", label: "Recycle bin" },
    { to: "/audit", label: "Audit log" },
    { to: "/external", label: "External POS" },
  ] },
];

const within = (pathname, to) => pathname === to || pathname.startsWith(`${to}/`);

/** Authenticated application chrome: sidebar, topbar, routed content. */
export function AppLayout() {
  const { user, signOut } = useAuth();
  const { settings } = useSettings();
  const toast = useToast();
  const navigate = useNavigate();
  const isOwner = user?.role === "owner";
  const isStaff = isOwner || user?.role === "manager";
  // Two shells share this layout: Owner (full shop app) and staff. CSS re-themes via [data-ui].
  const ui = isOwner ? "owner" : "user";
  const [navOpen, setNavOpen] = useState(false);
  const [account, setAccount] = useState(false);
  const narrow = useMediaQuery("(max-width: 900px)");
  const [collapsed, setCollapsed] = useState(
    () => typeof window !== "undefined"
      && window.localStorage.getItem(SHOP_COLLAPSE_KEY) === "1",
  );
  const location = useLocation();
  const [helpAsked, setHelpAsked] = useState(0);
  useEffect(() => setHelpAsked(0), [location.pathname]);
  // First-time setup: the Owner is taken to it from Home until it is finished or put off for this session.
  useEffect(() => {
    if (!isOwner || location.pathname !== "/dashboard" || sessionStorage.getItem("upos_setup_later")) return;
    import("../../api/endpoints")
      .then((m) => m.endpoints.setupProgress())
      .then((p) => { if (!p.finished) navigate("/setup", { replace: true }); }, () => {});
  }, [isOwner, location.pathname, navigate]);
  const areas = AREAS.filter((area) => !area.owner || isOwner)
    .map((area) => ({ ...area, tabs: area.tabs.filter((tab) => (!tab.staff || isStaff) && (!tab.ownerOnly || isOwner)) }));
  const area = areas.find((a) => a.tabs.some((tab) => within(location.pathname, tab.to)));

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
          <NavSection items={areas.map((a) => ({
            to: a.tabs[0].to, icon: a.icon, label: a.label, active: a === area,
          }))} />
          {customNav.length > 0 && (
            <>
              <div className="nav-heading">Your lists</div>
              <NavSection items={customNav} />
            </>
          )}
        </nav>
        <div className="sidebar__footer">
          <button className="btn btn--ghost btn--sm" onClick={() => setAccount(true)}>My password</button>
          <button className="btn btn--ghost btn--sm" onClick={handleSignOut}>
            Sign out ({user?.display_name})
          </button>
        </div>
      </aside>

      <div className="main-column">
        <Topbar
          shopName={settings?.shop_name}
          role={user?.role}
          onMenu={toggleNav}
          onHelp={() => setHelpAsked((n) => n + 1)}
          menuLabel={menuLabel}
          navExpanded={navExpanded}
        />
        <PageContainer>
          {area && area.tabs.length > 1 && (
            <nav className="area-tabs" aria-label={`${area.label} screens`}>
              {area.tabs.map((tab) => (
                <NavLink key={tab.to} to={tab.to}
                  className={({ isActive }) => `area-tab${isActive ? " area-tab--active" : ""}`}>
                  {tab.label}
                </NavLink>
              ))}
            </nav>
          )}
          <ScreenHelp key={helpAsked} user={user?.id} path={location.pathname} asked={helpAsked > 0} onClose={() => setHelpAsked(0)} />
          <Outlet />
        </PageContainer>
        <AssistantDock />
        {account && <AccountDialog onClose={() => setAccount(false)} />}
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
            `nav-link${(item.active ?? isActive) ? " nav-link--active" : ""}`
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

function Topbar({ shopName, role, onMenu, onHelp, menuLabel, navExpanded }) {
  const [query, setQuery] = useState("");
  const debouncedQuery = useDebouncedValue(query, 250);
  const inputRef = useRef(null);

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
      <button type="button" className="btn btn--ghost btn--sm" onClick={onHelp}>Help</button>
      <span className="tag">{shopName}</span>
      <span className="console-chip">{role}</span>
    </header>
  );
}
