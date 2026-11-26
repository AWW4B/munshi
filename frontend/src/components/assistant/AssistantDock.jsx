import { Suspense, lazy, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { readPage } from "../../lib/pageContext";
import { Spinner } from "../ui/Feedback";

const Assistant = lazy(() => import("../../pages/AiAssistantPage"));

let remembered = { path: "/dashboard" };
/** The screen last looked at before opening the full assistant page. */
export const lastPage = () => remembered;

/** Text and voice buttons on every screen; the panel stays open while the assistant works. */
export function AssistantDock() {
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [listen, setListen] = useState(0);

  // Keep a description of the current screen for questions asked on the assistant page.
  useEffect(() => {
    if (pathname === "/ai") return undefined;
    const timer = setInterval(() => { remembered = readPage(); }, 1000);
    return () => clearInterval(timer);
  }, [pathname]);

  if (pathname === "/ai") return null; // that page is the assistant itself

  return (
    <>
      {open && (
        <aside className="dock-panel" aria-label="Assistant">
          <div className="dock-panel__head">
            <strong>Assistant</strong>
            <button type="button" className="btn btn--ghost btn--sm" aria-label="Close assistant"
              onClick={() => setOpen(false)}>✕</button>
          </div>
          <Suspense fallback={<Spinner />}>
            <Assistant key={listen} docked autoListen={listen > 0} />
          </Suspense>
        </aside>
      )}
      <div className="dock-buttons">
        <button type="button" className="dock-button" aria-label="Speak to the assistant"
          onClick={() => { setOpen(true); setListen((n) => n + 1); }}>Speak</button>
        <button type="button" className="dock-button" aria-expanded={open}
          onClick={() => { setListen(0); setOpen((v) => !v); }}>Ask assistant</button>
      </div>
    </>
  );
}
