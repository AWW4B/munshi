import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import "../../styles/site.css";

/**
 * One header for every public page. Over the first screen of the home page it is clear; after it, solid.
 * It leaves when you scroll down and comes back when you scroll up, and turns dark over a dark section.
 */
export function SiteHeader({ overHero = false }) {
  const [clear, setClear] = useState(overHero);
  const [hidden, setHidden] = useState(false);
  const [dark, setDark] = useState(false);
  const [open, setOpen] = useState(false);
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
        <Link to="/" className="sh__logo" aria-label="Universal POS System home">Universal POS</Link>
        <button type="button" className="sh__menu-btn" aria-expanded={open} aria-controls="site-nav" onClick={() => setOpen((o) => !o)}>
          {open ? "Close" : "Menu"}
        </button>
        <nav id="site-nav" className={`sh__nav${open ? " sh__nav--open" : ""}`} aria-label="Main" onClick={() => setOpen(false)}>
          <Link to="/#features">Features</Link>
          <Link to="/#pricing">Pricing</Link>
          <Link to="/guides">Docs</Link>
          <Link to="/support">Support</Link>
          <span className="sh__right">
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
        <p>Universal POS System. Your shop's records stay on your computer.</p>
        <nav aria-label="More">
          <Link to="/download">Download</Link>
          <Link to="/guides">Docs</Link>
          <Link to="/support">Support and contact</Link>
          <Link to="/signin">Sign in</Link>
          <Link to="/owner">Owner dashboard</Link>
          <Link to="/agent/install">AI Agent for other systems</Link>
        </nav>
      </div>
    </footer>
  );
}

/** Header, one column and footer for the pages people come to do something on. */
export function SitePage({ children, wide = false }) {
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

/** A picture of the app. It loads when it is near the screen, and can be opened large. */
export function Shot({ media, alt, eager = false, expandable = true }) {
  const dialog = useRef(null);
  return (
    <figure className="shot">
      <img src={media.src} width={media.w} height={media.h} alt={alt} loading={eager ? "eager" : "lazy"}
        decoding="async" fetchPriority={eager ? "high" : "auto"} />
      {expandable && (
        <>
          <button type="button" className="shot__expand" onClick={() => dialog.current?.showModal()}>Expand</button>
          <dialog ref={dialog} className="lightbox" onClick={() => dialog.current?.close()} aria-label={alt}>
            <img src={media.src} width={media.w} height={media.h} alt={alt} />
            <button type="button" onClick={() => dialog.current?.close()}>Close</button>
          </dialog>
        </>
      )}
    </figure>
  );
}

/** The short clip: a still first, the moving picture once it is near the screen, never on data-saver or reduced motion. */
export function Clip({ clip, still, alt }) {
  const holder = useRef(null);
  const [moving, setMoving] = useState(false);
  useEffect(() => {
    const quiet = window.matchMedia("(prefers-reduced-motion: reduce)").matches || navigator.connection?.saveData;
    if (quiet || !holder.current || !("IntersectionObserver" in window)) return undefined;
    const watch = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { setMoving(true); watch.disconnect(); } }, { rootMargin: "300px" });
    watch.observe(holder.current);
    return () => watch.disconnect();
  }, []);
  return (
    <figure className="shot" ref={holder}>
      <img src={moving ? clip.src : still.src} width={clip.w} height={clip.h} alt={alt} decoding="async" />
    </figure>
  );
}

/** Fetch the large pictures once the page is idle, so opening them or reaching them later costs nothing. */
export function usePrefetch(urls) {
  useEffect(() => {
    if (navigator.connection?.saveData || /2g/.test(navigator.connection?.effectiveType ?? "")) return undefined;
    const run = () => urls.forEach((src) => { const image = new Image(); image.decoding = "async"; image.src = src; });
    const idle = window.requestIdleCallback ?? ((fn) => setTimeout(fn, 2500));
    const handle = idle(run, { timeout: 6000 });
    return () => (window.cancelIdleCallback ?? clearTimeout)(handle);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
}
