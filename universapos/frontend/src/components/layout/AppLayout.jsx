import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { ScreenHelp } from "./ScreenHelp";
import { useAuth } from "../../context/AuthContext";
import { useSettings } from "../../context/SettingsContext";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { useResource, useDebouncedValue } from "../../hooks/useResource";
import { GlobalSearchResults } from "./GlobalSearchResults";
import { endpoints } from "../../api/endpoints";
import { Icon } from "../ui/Icon";
import { Brand } from "../Brand";
import { PageContainer } from "../ui/Layout";
import { AssistantDock } from "../assistant/AssistantDock";
import { AccountDialog } from "../AccountDialog";
import "../../styles/shop.css";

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

// A few areas in the sidebar. `tabs` sit above the page; `also` are screens reached by a switch on a tab;
// `groups` make the quiet side list used by Settings; `more` only mark the area as current.
const AREAS = [
  { label: "Home", icon: "dashboard", tabs: [{ to: "/dashboard", label: "Today" }],
    more: ["/ai", "/ai-access", "/setup"] },
  { label: "Sell", icon: "pos", tabs: [
    { to: "/pos", label: "New sale" },
    { to: "/sales", label: "Past sales" },
  ] },
  { label: "Stock", icon: "products", tabs: [
    { to: "/products", label: "Products" },
    { to: "/purchases", label: "Buying", staff: true },
    { to: "/suppliers", label: "Suppliers" },
    { to: "/stock", label: "Stock history" },
  ], more: ["/categories", "/orders"] },
  { label: "Customers", icon: "customers", tabs: [{ to: "/customers", label: "Customers" }], more: ["/paper-ledger"] },
  { label: "Money", icon: "money", tabs: [
    { to: "/cash", label: "Cash drawer" },
    { to: "/expenses", label: "Money in and out", also: [
      { to: "/expenses", label: "Expenses" }, { to: "/income", label: "Other income", staff: true }] },
    { to: "/reports", label: "Reports", staff: true },
    { to: "/analytics", label: "Advice", ownerOnly: true },
  ] },
  { label: "Settings", icon: "settings", owner: true, tabs: [], groups: [
    ["Shop", [["/settings", "Shop details"], ["/business", "Business"], ["/builder", "Lists"]]],
    ["People", [["/users", "Staff"]]],
    ["Connections", [["/phones", "Phones"], ["/whatsapp", "WhatsApp"]]],
    ["Data", [["/backups", "Backup & data"], ["/recycle", "Recycle bin"], ["/audit", "Activity"]]],
  ], more: ["/external"] },
];

const within = (pathname, to) => pathname === to || pathname.startsWith(`${to}/`);
const paths = (area) => [
  ...area.tabs.flatMap((tab) => [tab.to, ...(tab.also ?? []).map((a) => a.to)]),
  ...(area.groups ?? []).flatMap(([, links]) => links.map(([to]) => to)),
  ...(area.more ?? []),
];

/** Authenticated application chrome: sidebar, topbar, routed content. */
export function AppLayout() {
  const { user, signOut } = useAuth();
  const { settings } = useSettings();
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const location = useLocation();
  const isOwner = user?.role === "owner";
  const isStaff = isOwner || user?.role === "manager";
  const ui = isOwner ? "owner" : "user";
  const [navOpen, setNavOpen] = useState(false);
  const [account, setAccount] = useState(false);
  const [assistant, setAssistant] = useState({ open: false, listen: 0, starter: "" });
  // Keyboard only: Ctrl+K opens the assistant ready to type, Ctrl+M speaks, Esc closes it
  useEffect(() => {
    const onKey = (event) => {
      const mod = event.ctrlKey || event.metaKey;
      if (mod && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setAssistant((a) => ({ open: true, listen: a.listen, starter: "" }));
        document.querySelector(".ai-input")?.focus();
      } else if (mod && event.key.toLowerCase() === "m") {
        event.preventDefault();
        setAssistant((a) => {
          if (a.open) window.dispatchEvent(new Event("upos:mic"));
          return a.open ? a : { open: true, listen: a.listen + 1, starter: "" };
        });
      } else if (event.key === "Escape" && !document.querySelector("dialog[open], [role=dialog]")) {
        setAssistant((a) => (a.open ? { open: false, listen: 0, starter: "" } : a));
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  const narrow = useMediaQuery("(max-width: 900px)");
  const [collapsed, setCollapsed] = useState(
    () => typeof window !== "undefined"
      && window.localStorage.getItem(SHOP_COLLAPSE_KEY) === "1",
  );
  // New sale gives the products the room: icons only there.
  const selling = location.pathname === "/pos";
  const rail = !narrow && (collapsed || selling);
  const [helpAsked, setHelpAsked] = useState(0);
  useEffect(() => setHelpAsked(0), [location.pathname]);
  // First-time setup: the Owner is taken to it from Home until it is finished or put off for this session.
  useEffect(() => {
    if (!isOwner || location.pathname !== "/dashboard" || sessionStorage.getItem("upos_setup_later")) return;
    endpoints.setupProgress().then((p) => { if (!p.finished) navigate("/setup", { replace: true }); }, () => {});
  }, [isOwner, location.pathname, navigate]);

  const allowed = (item) => (!item.staff || isStaff) && (!item.ownerOnly || isOwner);
  const areas = AREAS.filter((area) => !area.owner || isOwner).map((area) => ({
    ...area,
    tabs: area.tabs.filter(allowed).map((tab) => ({ ...tab, also: tab.also?.filter(allowed) })),
  }));
  const here = (to) => within(location.pathname, to);
  const area = areas.find((a) => paths(a).some(here));
  const inTab = (tab) => here(tab.to) || (tab.also ?? []).some((a) => here(a.to))
    || (tab.to === "/purchases" && here("/orders")) || (tab.to === "/products" && here("/categories"));
  const switcher = area?.tabs.find((tab) => tab.also?.length > 1 && inTab(tab))?.also;
  const setup = location.pathname === "/setup"; // nothing else competes with finishing setup

  // Expose the active shop UI on <html> so the theme tokens also reach
  // portal content (modals) that renders outside this shell.
  useEffect(() => {
    document.documentElement.dataset.shopUi = ui;
    return () => { delete document.documentElement.dataset.shopUi; };
  }, [ui]);

  // The builder table registry is owner-only on the API; cashiers navigate
  // to lists via search or direct links instead.
  const { data: tables } = useResource(() => endpoints.listTables(), [isOwner], { enabled: isOwner });
  // held sales wait beside Sell, and the assistant's connection shows in the top bar
  const [heldEvent, setHeldEvent] = useState(0);
  useEffect(() => {
    const changed = () => setHeldEvent((n) => n + 1);
    window.addEventListener("upos:held", changed);
    return () => window.removeEventListener("upos:held", changed);
  }, []);
  const held = useResource(() => endpoints.heldSales(), [location.pathname, heldEvent]);
  const heldCount = held.data?.items?.length ?? 0;

  const customNav = useMemo(
    () => (tables?.tables ?? []).map((table) => ({
      to: `/lists/${table.tname}`, icon: "list", label: table.name,
    })),
    [tables],
  );

  const handleSignOut = async () => {
    if (!(await confirm({ title: "Sign out?", message: "You will need your password to come back.", confirmLabel: "Sign out" }))) return;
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

  const navExpanded = narrow ? navOpen : !rail;
  const menuLabel = navExpanded
    ? (narrow ? "Close navigation" : "Collapse navigation")
    : (narrow ? "Open navigation" : "Expand navigation");
  const shop = settings?.shop_name || "Your shop";

  const body = (
    <>
      <ScreenHelp key={`${location.pathname}:${helpAsked}`} user={user?.id} path={location.pathname}
        asked={helpAsked > 0} onClose={() => setHelpAsked(0)} />
      <Outlet />
    </>
  );

  return (
    <div className={`app-shell${rail ? " app-shell--collapsed" : ""}`} data-ui={ui}>
      {navOpen && (
        <button
          className="sidebar-overlay"
          aria-label="Close navigation"
          onClick={() => setNavOpen(false)}
        />
      )}
      {!setup && (
        <aside id="shop-nav" className={`sidebar${navOpen ? " sidebar--open" : ""}`}>
          <NavLink to="/dashboard" className="sidebar__logo brand-btn" aria-label="Tez Khata home"><Brand height={24} /></NavLink>
          <div className="brand" title={shop}>
            <span className="brand__name">{shop}</span>
            <span className="brand__short" aria-hidden="true">{shop.slice(0, 1).toUpperCase()}</span>
          </div>
          <nav aria-label="Main">
            <NavSection items={areas.map((a) => ({
              to: a.tabs[0]?.to ?? a.groups[0][1][0][0], icon: a.icon, label: a.label, active: a === area,
              count: a.label === "Sell" && heldCount > 0 ? heldCount : null,
            }))} />
            {customNav.length > 0 && (
              <>
                <div className="nav-heading">Your lists</div>
                <NavSection items={customNav} />
              </>
            )}
          </nav>
        </aside>
      )}

      <div className="main-column">
        <Topbar
          user={user}
          path={location.pathname}
          search={!selling && !setup}
          onMenu={setup ? null : toggleNav}
          onHelp={() => setHelpAsked((n) => n + 1)}
          menuLabel={menuLabel}
          navExpanded={navExpanded}
          assistantOpen={assistant.open}
          onAssistant={() => setAssistant((a) => ({ open: !a.open, listen: 0, starter: "" }))}
          onAccount={() => setAccount(true)}
          onSignOut={handleSignOut}
        />
        <PageContainer>
          {area && area.tabs.length > 1 && (
            <nav className="area-tabs" aria-label={`${area.label} screens`}>
              {area.tabs.map((tab) => (
                <NavLink key={tab.to} to={tab.to} className={`area-tab${inTab(tab) ? " area-tab--active" : ""}`}>
                  {tab.label}
                </NavLink>
              ))}
            </nav>
          )}
          {switcher && (
            <nav className="chips" aria-label="Money in or out">
              {switcher.map((item) => (
                <button key={item.to} type="button" aria-pressed={here(item.to)} onClick={() => navigate(item.to)}>
                  {item.label}
                </button>
              ))}
            </nav>
          )}
          {area?.groups ? (
            <div className="side-page">
              <nav className="side-list" aria-label="Settings screens">
                {area.groups.map(([group, links]) => (
                  <div key={group}>
                    <h4>{group}</h4>
                    {links.map(([to, label]) => <NavLink key={to} to={to}>{label}</NavLink>)}
                  </div>
                ))}
              </nav>
              <div className="side-page__body">{body}</div>
            </div>
          ) : body}
        </PageContainer>
        <AssistantDock open={assistant.open} listen={assistant.listen} starter={assistant.starter} staff={isStaff}
          onClose={() => setAssistant({ open: false, listen: 0, starter: "" })}
          onOpen={(starter) => setAssistant((a) => ({ open: true, listen: 0, starter, key: a.key }))}
          onSpeak={() => setAssistant((a) => ({ open: true, listen: a.listen + 1, starter: "" }))} />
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
          <span className="nav-link__icon" aria-hidden>
            <Icon name={item.icon} size={18} />
          </span>
          <span className="nav-link__label">{item.label}</span>
          {item.count ? <span className="nav-count" aria-label={`${item.count} held`}>{item.count}</span> : null}
        </NavLink>
      ))}
    </>
  );
}

/** Whether the online service can be reached; selling never depends on it. */
function useOffline(path) {
  const status = useResource(() => endpoints.aiStatus(), [path]);
  return status.data?.access === "offline";
}

function Topbar({ user, path, search, onMenu, onHelp, menuLabel, navExpanded, assistantOpen, onAssistant,
  onAccount, onSignOut }) {
  const [query, setQuery] = useState("");
  const debouncedQuery = useDebouncedValue(query, 250);
  const [menu, setMenu] = useState(false);
  const inputRef = useRef(null);
  const offline = useOffline(path);
  useEffect(() => setMenu(false), [path]);

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === "F2") {
        event.preventDefault();
        (inputRef.current ?? document.querySelector(".pos-search"))?.focus();
      }
      if (event.key === "Escape") setMenu(false);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  const role = { owner: "Owner", manager: "Manager", cashier: "Cashier" }[user?.role] ?? user?.role;

  return (
    <header className="topbar">
      {onMenu && (
        <button
          className="topbar__menu-btn"
          type="button"
          aria-label={menuLabel}
          title={menuLabel}
          aria-expanded={navExpanded}
          aria-controls="shop-nav"
          onClick={onMenu}
        >
          <Icon name="menu" size={18} />
        </button>
      )}
      {search && (
        <div className="global-search">
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search the shop (F2)"
            aria-label="Global search"
          />
          {debouncedQuery.trim() && (
            <GlobalSearchResults query={debouncedQuery.trim()} onNavigate={() => setQuery("")} />
          )}
        </div>
      )}
      <div className="topbar__spacer" />
      {offline && <span className="net-state" role="status">Offline. Selling works</span>}
      <button type="button" className="topbar__link topbar__assistant" aria-expanded={assistantOpen}
        onClick={onAssistant}>Assistant</button>
      <button type="button" className="topbar__link" onClick={onHelp}>Help</button>
      <div className="user-menu">
        <button type="button" className="topbar__link" aria-expanded={menu} onClick={() => setMenu((m) => !m)}>
          {user?.display_name} ▾
        </button>
        {menu && (
          <div className="user-menu__list">
            <p>{role}</p>
            <button type="button" onClick={() => { setMenu(false); onAccount(); }}>My password</button>
            <button type="button" onClick={onSignOut}>Sign out</button>
          </div>
        )}
      </div>
    </header>
  );
}
