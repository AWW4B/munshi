"""Answers about the app itself, all taken from ``app_map``: where things are, how a job is
done (shown on screen step by step), and what to say when a request cannot be handled.
Nothing here is written by a model.
"""
import re

from .app_map import ABOUT, CONCEPTS, NOTES, SCREENS, TASKS, screen, where

HOWTO = re.compile(
    r"\bhow (?:do|can|to|should|would)\b|\bwhere (?:do|is|are|can|to|would)\b|\bwhich button\b|\bshow me (?:how|where)\b"
    r"|\bguide me\b|\bteach me\b|\bsteps? (?:to|for)\b|\bi (?:want|need) to\b|\bkaise\b|\bkese\b|\bkahan\b|\bkidhar\b|\btareeqa\b"
    r"|کیسے|کہاں|کدھر|طریقہ|کس طرح")
_OPEN = (
    r"(?:please )?(?:open|go to|goto|show|take me to)(?: me)?(?: the| my)? (?P<name>.+?)(?: screen| page| tab)?(?: please)?",
    r"(?P<name>.+?) (?:kholo|kholen|kholein|khol do|dikhao|dikhayein|کھولو|کھولیں|کھولو جی|دکھاؤ|دکھائیں|وکھاؤ|پرانیزه|پرانیزئ|خلاص کړه)",
)
_CONTROL = (
    r"(?:what (?:does|is)|explain) (?:the )?(?P<name>.+?) (?:button|option|tab|do|for)(?: (?:do|mean|for))?",
    r"(?P<name>.+?) (?:button )?(?:kya karta hai|ka kya matlab(?: hai)?|kis liye hai)",
)
_DATA_QUESTION = re.compile(r"\b(?:who|which|what|how much|how many|top|most|best|total|kitn\w*|kaun\w*)\b|کتن|کون")


def find_screen(said: str):
    """The screen a few words name: "past sales", "staff", "backup"."""
    wanted = re.sub(r"\b(?:the|my|screen|page|tab)\b", " ", said)
    wanted = " ".join(wanted.split())
    return next((s for s in SCREENS if wanted in s["say"]), None)


def mentioned_screen(said: str):
    names = sorted(((word, s) for s in SCREENS for word in s["say"]), key=lambda pair: -len(pair[0]))
    return next((s for word, s in names if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", said)), None)


def find_task(said: str):
    return next((t for t in TASKS if re.search(t["match"], said)), None)


# screens that are not a tab of their own
_VIA_ASSISTANT = {"/ai": ("Assistant", "Full page"), "/ai-access": ("Assistant", "Access")}
_VIA = {
    "/categories": (("Products", "tabs"), ("Categories", "main")),
    "/orders": (("Buying", "tabs"),),
    "/paper-ledger": (("Import paper register", "main"),),
    "/expenses": (("Money in and out", "tabs"),),
    "/income": (("Money in and out", "tabs"), ("Other income", "main")),
}


def _way_to(target: dict) -> list:
    """Press the area in the sidebar, then the screen's tab."""
    area, name, path = target["area"], target["name"], target["path"]
    if path in _VIA_ASSISTANT:
        return [{"press": label, "in": "body", "say": f"Press {label}."} for label in _VIA_ASSISTANT[path]]
    steps = [{"press": area, "in": "nav", "say": f"Press {area} in the menu."}]
    if area == "Settings":  # a side list beside the page, not tabs
        steps.append({"press": name, "in": "main", "say": f"Press {name} in the list."})
    elif path in _VIA:
        steps += [{"press": label, "in": where_, "say": f"Press {label}."} for label, where_ in _VIA[path]]
    elif sum(1 for s in SCREENS if s["area"] == area) > 1 and area not in ("Home", "Customers"):
        steps.append({"press": name, "in": "tabs", "say": f"Press the {name} tab."})
    return steps


def open_screen(target: dict, role: str) -> dict:
    if role not in target["roles"]:
        return {"tool": "help", "answer": f"Your role cannot open {where(target['path'])}."}
    return {"tool": "open_screen", "path": target["path"],
            "answer": f"Opening {where(target['path'])}: {target['what']}."}


def locate(target: dict, role: str) -> dict:
    if role not in target["roles"]:
        return {"tool": "help", "answer": f"Your role cannot open {where(target['path'])}."}
    steps = _way_to(target)
    return {"tool": "guide", "path": target["path"], "at": target["path"], "guide": steps,
            "answer": f"{where(target['path'])}: {target['what']}.\n{ABOUT[target['path']]}\n" + "\n".join(
                f"{i}. {s['say']}" for i, s in enumerate(steps, 1))}


def guide(task: dict, role: str) -> dict:
    if role not in task["roles"]:
        return {"tool": "help", "answer": f"Your role cannot do this ({task['title'].lower()}). Ask the shop owner."}
    target = screen(task["path"])
    steps = _way_to(target)
    for control, say in task["steps"]:
        if not control:
            steps.append({"say": say})
        elif control.startswith("css:"):
            steps.append({"css": control[4:], "say": say})
        else:
            steps.append({"press": control, "say": say})
    lead = (f"{task['title']} is sensitive, so you do it yourself. I will show each step:"
            if task["sensitive"] else f"{task['title']}:")
    return {"tool": "guide", "path": task["path"], "at": target["path"], "guide": steps, "task": task["key"],
            "answer": lead + "\n" + "\n".join(f"{i}. {s['say']}" for i, s in enumerate(steps, 1)) + "\n" + NOTES[task["key"]]}


def control(said: str, page: dict | None):
    """What one named button does, preferring the screen being looked at."""
    for pattern in _CONTROL:
        match = re.fullmatch(pattern, said)
        if not match:
            continue
        wanted = match["name"].strip(" '\"")
        here = screen((page or {}).get("path", ""))
        found = [(s, label, meaning) for s in ([here] if here else []) + list(SCREENS)
                 for label, meaning in s["controls"].items() if label.lower().strip("+‹›… ") == wanted]
        if found:
            target, label, meaning = found[0]
            return {"tool": "explain", "answer": f"“{label}” on {where(target['path'])}: {meaning}."}
    return None


# "what is udhaar", "shift kya hai", "analytics screen kis liye hai"
_MEANING = (
    r"(?:what(?:'s| is| are| does)|explain|tell me about|meaning of)(?: a| an| the| my)? (?P<name>.+?)(?P<place> screen| page| tab)?(?P<use> for| do| mean| means)?",
    r"(?P<name>.+?)(?P<place> screen| page| tab| wala safha)? (?:kya (?:hai|hota hai|hoti hai|hain)|ka (?:kya )?matlab(?: kya)?(?: hai)?|samjha(?:o|yein|ein|do| dein)|کیا ہے|کیا ہوتا ہے)",
    r"(?P<name>.+?)(?P<place> screen| page| tab)? (?P<use>(?:kis liye|kis kaam ke liye) (?:hai|hota hai)|kya karta hai)",
)


def meaning(said: str, role: str) -> dict | None:
    """A word or a screen explained in everyday language; nothing is looked up in the records."""
    for pattern in _MEANING:
        match = re.fullmatch(pattern, said)
        if not match:
            continue
        name = " ".join(match["name"].strip(" '\"").split())
        asked_screen = bool(match["place"] or match.groupdict().get("use"))
        entry = next((text for names, text in CONCEPTS.values() if name in names.split("|")), None)
        if entry and not match["place"]:
            return {"tool": "explain", "answer": entry}
        target = find_screen(name) if asked_screen else None
        if target and role in target["roles"]:
            return {"tool": "explain", "answer": f"{where(target['path'])}: {target['what']}.\n{ABOUT[target['path']]}"}
    return None


_FORGOT = re.compile(r"(forgot|forgotten|bhool\w*).*password|password.*(forgot|forgotten|bhool)|پاس ورڈ بھول")


def route(said: str, role: str, is_command: bool):
    """App questions that need no data. ``is_command``: the words are a complete action the
    assistant can propose, so only an explicit "how/where" turns them into instructions."""
    how = bool(HOWTO.search(said))
    if _FORGOT.search(said):
        return {"tool": "explain", "answer": CONCEPTS["recovery_code"][1]}
    for pattern in _OPEN:
        match = re.fullmatch(pattern, said)
        if match and (target := find_screen(match["name"])):
            return open_screen(target, role)
    if not how and (explained := meaning(said, role)):
        return explained
    if is_command and not how:
        return None
    task = find_task(said)
    if task and (how or task["sensitive"]):
        return guide(task, role)
    if how and (target := mentioned_screen(said)):
        return locate(target, role)
    return None


def short_task(said: str, role: str):
    """A bare job name such as "take a backup" (not a question about the shop's figures)."""
    if len(said.split()) <= 7 and not _DATA_QUESTION.search(said) and (task := find_task(said)):
        return guide(task, role)
    return None


def fallback(said: str, role: str, why: str = "") -> dict:
    """Never a shrug: say why, then name real things that can be asked, closest first."""
    def words_of(value):
        return set(re.findall(r"\w{4,}", value.lower())) - {"with", "what", "this", "that", "your", "shop", "from", "have"}
    words = words_of(said)
    mine = [t for t in TASKS if role in t["roles"]]
    scored = sorted(mine, key=lambda t: -len(words & words_of(t["title"])))
    near = [t for t in scored if words & words_of(t["title"])][:3]
    examples = [f"how do I {t['title'].lower()}" for t in near] or ["how do I make a sale", "open past sales", "what is on this page"]
    return {"tool": "help", "answer": (f"{why} " if why else "I did not understand that. ")
            + "You can ask: " + "; ".join(f"“{e}”" for e in examples)
            + ". I can also open any screen or do a task like “add expense 500 for tea”."}
