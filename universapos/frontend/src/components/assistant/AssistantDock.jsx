import { Suspense, lazy, useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { readPage } from "../../lib/pageContext";
import { suggestion } from "../../lib/suggest";
import { endpoints } from "../../api/endpoints";
import { Icon } from "../ui/Icon";
import { Spinner } from "../ui/Feedback";

const Assistant = lazy(() => import("../../pages/AiAssistantPage"));

let remembered = { path: "/dashboard" };
/** The screen last looked at before opening the full assistant page. */
export const lastPage = () => remembered;

/** The right-hand assistant panel, opened from the top bar; it stays open while the assistant works. */
export function AssistantDock({ open, listen, starter, staff, onClose, onOpen, onSpeak }) {
  const { pathname } = useLocation();
  const [reply, setReply] = useState("roman_ur");
  const [hint, setHint] = useState(true);
  useEffect(() => { setHint(true); }, [pathname]);
  useEffect(() => { endpoints.aiStatus().then((s) => setReply(s.reply || "roman_ur"), () => {}); }, []);

  // Keep a description of the current screen for questions asked on the assistant page.
  useEffect(() => {
    if (pathname === "/ai") return undefined;
    const timer = setInterval(() => { remembered = readPage(); }, 1000);
    return () => clearInterval(timer);
  }, [pathname]);

  if (pathname === "/ai") return null; // that page is the assistant itself
  const [roman, english] = suggestion(pathname);
  const example = reply === "en" ? english : roman;

  // the assistant is the heart of the app: on every screen it is one press away, with something worth asking
  if (!open) {
    return (
      <div className={`dock-cta${pathname === "/pos" ? " dock-cta--left" : ""}`}>
        {hint && (
          <div className="dock-cta__hint">
            <button type="button" className="dock-cta__try" onClick={() => onOpen(example)}>
              Try: <strong>{example}</strong>
            </button>
            <button type="button" className="dock-cta__close" aria-label="Hide this suggestion" onClick={() => setHint(false)}>×</button>
          </div>
        )}
        <div className="dock-cta__row">
          <button type="button" className="dock-cta__main" onClick={() => onOpen("")}>
            <Icon name="ai" size={22} /> Ask your assistant
          </button>
          <button type="button" className="dock-cta__mic" aria-label="Speak to the assistant" onClick={onSpeak}>
            <Icon name="mic" size={22} />
          </button>
        </div>
      </div>
    );
  }

  return (
    <aside className="dock-panel" aria-label="Assistant">
      <div className="dock-panel__head">
        <strong>Assistant</strong>
        <button type="button" className="btn btn--ghost btn--sm" aria-label="Speak to the assistant"
          onClick={onSpeak}>Speak</button>
        <Link className="small" to="/ai" onClick={onClose}>Full page</Link>
        {staff && <Link className="small" to="/ai-access" onClick={onClose}>Access</Link>}
        <button type="button" className="btn btn--ghost btn--sm" aria-label="Close assistant"
          onClick={onClose}>✕</button>
      </div>
      <Suspense fallback={<Spinner />}>
        <Assistant key={`${listen}:${starter}`} docked autoListen={listen > 0} starter={starter} />
      </Suspense>
    </aside>
  );
}
