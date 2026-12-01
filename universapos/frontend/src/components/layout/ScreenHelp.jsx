import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { showGuide } from "../../lib/guide";
import { locate } from "../../lib/operator";
import { Button } from "../ui/Button";

const seen = (user) => {
  try {
    return JSON.parse(localStorage.getItem(`upos_help:${user}`) || "[]");
  } catch {
    return [];
  }
};

const remember = (user, path) => {
  try {
    localStorage.setItem(`upos_help:${user}`, JSON.stringify([...new Set([...seen(user), path])]));
  } catch { /* private storage: the tip will simply show again */ }
};

/**
 * The tip for the current screen, from the same map the assistant uses. It appears the first time,
 * stays away once dismissed, and comes back from the Help button.
 */
export function ScreenHelp({ user, path, asked, onClose }) {
  const [tip, setTip] = useState(null);
  useEffect(() => {
    let current = true;
    setTip(null);
    if (!asked && seen(user).includes(path)) return undefined;
    endpoints.screenHelp(path).then((reply) => {
      if (!current) return;
      setTip(reply.screen && { ...reply.screen, style: reply.style });
      remember(user, path); // shown once; after that it is under Help
    }, () => {});
    return () => { current = false; };
  }, [user, path, asked]);
  if (!tip) return null;

  const dismiss = () => {
    remember(user, path);
    setTip(null);
    onClose();
  };
  // only what is really on the screen now is pointed at
  const tour = () => {
    const steps = Object.entries(tip.controls)
      .filter(([label]) => locate({ click: label, in: "main" }))
      .map(([label, meaning]) => ({ press: label, in: "main", say: `${label}: ${meaning}.` }));
    const urdu = tip.style !== "en";
    showGuide({ style: tip.style, guide: [
      { css: "a", in: "nav", say: urdu ? "Menu: Home, Sell, Stock, Customers, Money aur Settings. Screen ke upar wale tab us ke hisse kholte hain." : "The menu: Home, Sell, Stock, Customers, Money and Settings. The tabs above a screen open its parts." },
      ...steps,
      { css: ".dock-cta__main, .topbar__assistant", in: "body", say: urdu ? "Ask your assistant: har screen par neeche daayein. Likh kar ya bol kar batayein kya karna hai; woh dikhayega ya kar dega." : "Ask your assistant, at the bottom right of every screen: type or say what you want to do and it shows you or does it." },
    ] });
    dismiss();
  };

  return (
    <aside className="screen-help" aria-label="About this screen">
      <p className="grow"><strong>{tip.name}:</strong> {tip.about}</p>
      <Button size="sm" onClick={tour}>Show me</Button>
      <Button size="sm" variant="ghost" onClick={dismiss}>Got it</Button>
    </aside>
  );
}
