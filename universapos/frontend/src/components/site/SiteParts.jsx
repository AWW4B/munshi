import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import media from "../../data/media.json";
import { Brand } from "../Brand";
import "../../styles/site.css";

const THEME = "upos_site_theme";
const stored = () => { try { return localStorage.getItem(THEME); } catch { return null; } };
const systemDark = () => window.matchMedia?.("(prefers-color-scheme: dark)").matches;

/** Light or dark for the whole website; the first visit follows the device. */
function useTheme() {
  const [dark, setDark] = useState(() => (stored() ? stored() === "dark" : systemDark()));
  useEffect(() => { document.documentElement.dataset.theme = dark ? "dark" : "light"; }, [dark]);
  const flip = () => setDark((d) => {
    try { localStorage.setItem(THEME, d ? "light" : "dark"); } catch { /* private window: it lasts until the page closes */ }
    return !d;
  });
  return [dark, flip];
}

const Icon = ({ d, size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
);
const ICONS = {
  expand: "M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7",
  close: "M18 6 6 18M6 6l12 12",
  zoom: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3M11 8v6M8 11h6",
  moon: "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z",
  sun: "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4",
};

/**
 * One header for every public page. Over the first screen of the home page it is clear; after it, solid.
 * It leaves when you scroll down and comes back when you scroll up, and turns dark over a dark section.
 */
export function SiteHeader({ overHero = false }) {
  const [clear, setClear] = useState(overHero);
  const [hidden, setHidden] = useState(false);
  const [dark, setDark] = useState(false);
  const [open, setOpen] = useState(false);
  const [night, flip] = useTheme();
  const last = useRef(0);

  useEffect(() => {
    let waiting = false;
    const update = () => {
      waiting = false;
      const y = window.scrollY;
      const hero = overHero && document.querySelector("[data-hero]");
      setClear(Boolean(hero) && y < hero.offsetHeight - 96);
      if (y > 160 && y > last.current + 6) { setHidden(true); setOpen(false); }
      else if (y < last.current - 6 || y <= 160) setHidden(false);
      last.current = y;
      // what is under the header decides its colour
      const under = document.elementsFromPoint(window.innerWidth / 2, 48).find((el) => el.closest("[data-tone]"));
      setDark(under?.closest("[data-tone]")?.dataset.tone === "dark");
    };
    const onScroll = () => { if (!waiting) { waiting = true; requestAnimationFrame(update); } };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => { window.removeEventListener("scroll", onScroll); window.removeEventListener("resize", onScroll); };
  }, [overHero]);

  const state = `sh${clear && !dark ? "" : dark ? " sh--dark" : " sh--solid"}${hidden && !open ? " sh--hidden" : ""}`;
  return (
    <header className={state}>
      <div className="wrap sh__row">
        <Link to="/" className="sh__logo brand-btn" aria-label="Tez Khata home"><Brand height={30} /></Link>
        <button type="button" className="sh__menu-btn" aria-expanded={open} aria-controls="site-nav" onClick={() => setOpen((o) => !o)}>
          {open ? "Close" : "Menu"}
        </button>
        <nav id="site-nav" className={`sh__nav${open ? " sh__nav--open" : ""}`} aria-label="Main" onClick={() => setOpen(false)}>
          <Link to="/#features">Features</Link>
          <Link to="/#pricing">Pricing</Link>
          <Link to="/guides">Docs</Link>
          <Link to="/support">Support</Link>
          <span className="sh__right">
            <button type="button" className="sh__icon" onClick={(e) => { e.stopPropagation(); flip(); }} aria-label={night ? "Use the light look" : "Use the dark look"}>
              <Icon d={night ? ICONS.sun : ICONS.moon} />
            </button>
            <Link to="/signin">Sign in</Link>
            <Link to="/download" className="s-btn">Download</Link>
          </span>
        </nav>
      </div>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="foot" data-tone="dark">
      <div className="wrap">
        <Brand height={28} onDark />
        <nav aria-label="More">
          <Link to="/download">Download</Link>
          <Link to="/guides">Docs</Link>
          <Link to="/support">Support</Link>
          <Link to="/signin">Sign in</Link>
          <Link to="/agent/install">AI Agent for other systems</Link>
        </nav>
      </div>
    </footer>
  );
}

/** Header, one column and footer for the pages people come to do something on. */
export function SitePage({ children, wide = false, title }) {
  return (
    <div className="site">
      <SiteHeader />
      <main className="page">
        <div className={`page__col${wide ? " page__col--wide" : ""}`}>{children}</div>
      </main>
      <SiteFooter />
    </div>
  );
}

/**
 * A picture of the app, named as in media.json. The large version loads only when it is opened, and can be zoomed to full size
 * (press the picture) and moved about (drag).
 */
export function Shot({ name, alt, eager = false, expandable = true }) {
  const small = media[name];
  const big = media[`${name}-big`];
  const dialog = useRef(null);
  const view = useRef(null);
  const drag = useRef(null);
  const [opened, setOpened] = useState(false);
  const [zoom, setZoom] = useState(false);

  const open = () => { setOpened(true); setZoom(false); dialog.current?.showModal(); };
  const close = () => dialog.current?.close();
  const down = (event) => { drag.current = { x: event.clientX, y: event.clientY, left: view.current.scrollLeft, top: view.current.scrollTop, moved: false }; };
  const move = (event) => {
    const d = drag.current;
    if (!d || !zoom) return;
    if (Math.abs(event.clientX - d.x) + Math.abs(event.clientY - d.y) > 4) d.moved = true;
    view.current.scrollLeft = d.left - (event.clientX - d.x);
    view.current.scrollTop = d.top - (event.clientY - d.y);
  };
  const up = () => { if (drag.current && !drag.current.moved) setZoom((z) => !z); drag.current = null; };

  return (
    <figure className="shot">
      <img src={small.src} width={small.w} height={small.h} alt={alt} loading={eager ? "eager" : "lazy"}
        decoding="async" fetchPriority={eager ? "high" : "auto"} />
      {expandable && big && (
        <>
          <button type="button" className="shot__expand" onClick={open} aria-label="Open large"><Icon d={ICONS.expand} /></button>
          <dialog ref={dialog} className="lightbox" aria-label={alt} onClose={() => setZoom(false)}>
            <div className="lightbox__bar">
              <button type="button" onClick={() => setZoom((z) => !z)} aria-label={zoom ? "Fit to screen" : "Zoom to full size"} aria-pressed={zoom}><Icon d={ICONS.zoom} /></button>
              <button type="button" onClick={close} aria-label="Close"><Icon d={ICONS.close} /></button>
            </div>
            <div ref={view} className={`lightbox__view${zoom ? " lightbox__view--zoom" : ""}`}
              onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={() => { drag.current = null; }}
              onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
              {opened && <img src={big.src} width={big.w} height={big.h} alt={alt} draggable="false" />}
            </div>
          </dialog>
        </>
      )}
    </figure>
  );
}

/**
 * A short recording of the real app, in place of a still picture: it plays on its own, silent and looping, only while it is on
 * screen. Anyone who asked for less motion, or is saving data, gets the still frame.
 */
export function HeroVideo({ alt }) {
  const clip = media.hero;
  const video = useRef(null);
  const [moving, setMoving] = useState(false);
  useEffect(() => {
    const quiet = window.matchMedia("(prefers-reduced-motion: reduce)").matches || navigator.connection?.saveData;
    setMoving(!quiet);
  }, []);
  useEffect(() => {
    if (!moving || !video.current || !("IntersectionObserver" in window)) return undefined;
    const watch = new IntersectionObserver(([entry]) => { entry.isIntersecting ? video.current?.play().catch(() => {}) : video.current?.pause(); }, { threshold: 0.25 });
    watch.observe(video.current);
    return () => watch.disconnect();
  }, [moving]);
  return (
    <figure className="shot shot--video">
      {moving ? (
        <video ref={video} autoPlay muted loop playsInline preload="auto" poster={clip.poster} width={clip.w} height={clip.h} aria-label={alt}>
          <source src={clip.mp4} type="video/mp4" />
        </video>
      ) : (
        <img src={clip.poster} width={clip.w} height={clip.h} alt={alt} />
      )}
    </figure>
  );
}

/**
 * Motion tied to scrolling, for the home page. [data-reveal] grows from an inset card to the full width as it arrives;
 * [data-pin="3"] is a tall section whose inside stays on screen while a step number (data-step) follows the scroll;
 * .rise fades up once. Nothing moves for people who asked for less motion.
 */
export function useScrollEffects() {
  useEffect(() => {
    const quiet = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const rise = [...document.querySelectorAll(".rise")];
    let watch = null;
    if (quiet || !("IntersectionObserver" in window)) rise.forEach((el) => el.classList.add("rise--in"));
    else {
      watch = new IntersectionObserver((entries) => entries.forEach((e) => {
        if (e.isIntersecting) { e.target.classList.add("rise--in"); watch.unobserve(e.target); }
      }), { rootMargin: "0px 0px -8% 0px" });
      rise.forEach((el) => watch.observe(el));
    }
    const reveals = [...document.querySelectorAll("[data-reveal]")];
    const pins = [...document.querySelectorAll("[data-pin]")];
    const clamp = (n) => Math.min(1, Math.max(0, n));
    let waiting = false;
    const update = () => {
      waiting = false;
      const vh = window.innerHeight;
      for (const el of reveals) el.style.setProperty("--reveal", quiet ? "1" : clamp((vh - el.getBoundingClientRect().top) / (vh * 0.6)).toFixed(3));
      for (const el of pins) {
        const r = el.getBoundingClientRect();
        const p = clamp(-r.top / Math.max(1, r.height - vh));
        el.style.setProperty("--p", p.toFixed(3));
        el.dataset.step = Math.min(Number(el.dataset.pin) - 1, Math.floor(p * Number(el.dataset.pin)));
      }
    };
    const onScroll = () => { if (!waiting) { waiting = true; requestAnimationFrame(update); } };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => { watch?.disconnect(); window.removeEventListener("scroll", onScroll); window.removeEventListener("resize", onScroll); };
  }, []);
}

/** Fetch the large pictures once the page is idle, so reaching them later costs nothing. */
export function usePrefetch(urls) {
  useEffect(() => {
    if (navigator.connection?.saveData || /2g/.test(navigator.connection?.effectiveType ?? "")) return undefined;
    const run = () => urls.forEach((src) => { const image = new Image(); image.decoding = "async"; image.src = src; });
    const idle = window.requestIdleCallback ?? ((fn) => setTimeout(fn, 2500));
    const handle = idle(run, { timeout: 6000 });
    return () => (window.cancelIdleCallback ?? clearTimeout)(handle);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
}
