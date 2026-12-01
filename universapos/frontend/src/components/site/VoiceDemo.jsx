import { useEffect, useRef, useState } from "react";

// An illustration of the assistant at work: a voice, the steps it takes on its own, and the result.
// The shop, names and amounts are made up for the picture.
const SCENES = [
  { say: "Bilal ka udhaar kitna hai?", steps: ["Opening Customers", "Finding Bilal Ahmed", "Reading his balance"], done: "Bilal Ahmed owes Rs. 1,350", tag: "Customers" },
  { say: "Add expense 500 for tea", steps: ["Opening Money in and out", "Typing amount 500, note “tea”", "Waiting for your Confirm"], done: "Expense saved: Rs. 500, tea", tag: "Expenses" },
  { say: "Aaj ki sale batao", steps: ["Opening Home", "Adding up today's bills"], done: "Rs. 12,400 today from 18 bills", tag: "Home" },
  { say: "Show me what is running out", steps: ["Opening Stock", "Filtering low and out items"], done: "5 items need ordering", tag: "Stock" },
];
const BARS = 28;

export function VoiceDemo() {
  const [scene, setScene] = useState(0);
  const [typed, setTyped] = useState(0); // letters of the spoken line shown
  const [phase, setPhase] = useState("listen"); // listen -> work -> done
  const [step, setStep] = useState(0);
  const [onscreen, setOnscreen] = useState(false);
  const holder = useRef(null);
  const quiet = useRef(typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const now = SCENES[scene];

  useEffect(() => {
    const watch = new IntersectionObserver(([entry]) => setOnscreen(entry.isIntersecting), { threshold: 0.25 });
    watch.observe(holder.current);
    return () => watch.disconnect();
  }, []);

  useEffect(() => {
    if (!onscreen || quiet.current) return undefined;
    let timer;
    if (phase === "listen") {
      timer = typed < now.say.length
        ? setTimeout(() => setTyped((n) => n + 1), 55)
        : setTimeout(() => { setPhase("work"); setStep(0); }, 500);
    } else if (phase === "work") {
      timer = step < now.steps.length
        ? setTimeout(() => setStep((n) => n + 1), 750)
        : setTimeout(() => setPhase("done"), 400);
    } else {
      timer = setTimeout(() => { setScene((s) => (s + 1) % SCENES.length); setTyped(0); setStep(0); setPhase("listen"); }, 2600);
    }
    return () => clearTimeout(timer);
  }, [onscreen, phase, typed, step, now]);

  // nothing moves when asked for less motion: show one finished scene
  const still = quiet.current;
  const say = still ? now.say : now.say.slice(0, typed);
  const shown = still ? now.steps.length : step;
  const finished = still || phase === "done";

  return (
    <div className="voice" ref={holder} role="img" aria-label={`The assistant hears “${now.say}”, opens ${now.tag} by itself and answers: ${now.done}`}>
      <div className={`voice__orb${phase === "listen" && !still ? " voice__orb--live" : ""}`} aria-hidden="true">
        <div className="voice__bars">
          {Array.from({ length: BARS }, (_, i) => (
            <i key={i} style={{ "--i": i, "--h": 0.35 + ((i * 37) % 11) / 16 }} />
          ))}
        </div>
      </div>
      <p className="voice__say" aria-hidden="true">“{say}<span className="voice__caret" />”</p>
      <ul className="voice__steps" aria-hidden="true">
        {now.steps.map((text, i) => (
          <li key={text} className={i < shown ? "is-on" : ""}>
            <span className="voice__tick">{i < shown - (finished ? 0 : 1) || finished ? "✓" : ""}</span>{text}
          </li>
        ))}
      </ul>
      <p className={`voice__done${finished ? " is-on" : ""}`} aria-hidden="true"><b>{now.tag}</b> {now.done}</p>
    </div>
  );
}
