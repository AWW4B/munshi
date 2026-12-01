"""The assistant speaks Roman Urdu unless the person chose English.

Replies are composed in English by code, then worded here: whole sentences from the app map (``roman_text``), and
the assistant's own sentences by pattern. Names of screens, buttons, products and people stay as they are on screen,
and no figure is ever changed.
"""
import re

from .roman_text import TEXT

FIXED = {
    "Press": "", "I did not understand that.": "Main samajh nahi saka.",
    "Your role cannot see these figures.": "Aap ka role yeh hisaab nahi dekh sakta.",
    "Your role does not allow that.": "Aap ke role ko is ki ijazat nahi.",
    "Say what to sell, for example \"sell 2 rice to Ali\".": "Batayein kya bechna hai, jaise \"sell 2 rice to Ali\".",
    "Your shop's records cannot answer that.": "Aap ki dukan ke record se is ka jawab nahi milta.",
    "I could not work that out from your records.": "Main aap ke record se yeh nikaal nahi saka.",
    "The online assistant could not be reached just now.": "Online assistant se abhi rabta nahi ho saka.",
    "The internet or the online service is not reachable.": "Internet ya online service tak rasai nahi.",
    "The online service is not reachable.": "Online service tak rasai nahi.",
    "Access has not been requested yet. The shop Owner can request it in the assistant on the shop computer.":
        "Abhi ijazat nahi mangi gayi. Dukan ka malik dukan ke computer par assistant mein maang sakta hai.",
    "Access was requested and is waiting for approval.": "Ijazat mangi gayi hai, manzoori ka intezar hai.",
    "Your own list": "Aap ki apni list", "This screen": "Yeh screen", "no description yet": "abhi koi tafseel nahi",
    "one of your own lists: add, edit, import or export records": "aap ki apni list: record daalein, badlein, import ya export karein",
    "Buttons here:": "Yahan ke button:", "No matching records were found.": "Koi matching record nahi mila.",
}

# (English pattern, Roman Urdu) — {0}, {1} are the matched parts, translated again on the way
PATTERNS = [
    (r"Press (.+) in the menu\.", "Menu mein {0} dabayein."),
    (r"Press (.+) in the list\.", "List mein {0} dabayein."),
    (r"Press the (.+) tab\.", "{0} wala tab dabayein."),
    (r"Opening (.+?): (.+)\.", "{0} khol raha hoon: {1}."),
    (r"Your role cannot open (.+)\.", "Aap ka role {0} nahi khol sakta."),
    (r"Your role cannot do this \((.+)\)\. Ask the shop owner\.", "Aap ka role yeh kaam nahi kar sakta ({0}). Dukan ke malik se kahein."),
    (r"(.+) is sensitive, so you do it yourself\. I will show each step:", "{0}: yeh hassas kaam hai, is liye aap khud karenge. Main har qadam dikhata hoon:"),
    (r"“(.+)” on (.+): (.+)\.", "{1} par “{0}”: {2}."),
    (r"I did not understand that\. You can ask: (.+)\. I can also open any screen or do a task like (.+)\.",
     "Main samajh nahi saka. Aap pooch sakte hain: {0}. Main koi bhi screen khol sakta hoon ya {1} jaisa kaam kar sakta hoon."),
    (r"(.+?) You can ask: (.+)\. I can also open any screen or do a task like (.+)\.",
     "{0} Aap pooch sakte hain: {1}. Main koi bhi screen khol sakta hoon ya {2} jaisa kaam kar sakta hoon."),
    (r"A window called \"(.+)\" is open on the (.+) screen\.", "{1} screen par \"{0}\" ki window khuli hai."),
    (r"This is (.+?): (.+)\.", "Yeh {0} hai: {1}."),
    (r"The coloured bars are a chart \((.+)\): each bar is one day's sales, (.+)", "Rangeen bars chart hain ({0}): har bar ek din ki sale hai, {1}"),
    (r"(.*?) ?(\d+) days are shown\. Highest: (.+) with (.+?)\. Lowest: (.+) with (.+?)\.", "{0} {1} din dikh rahe hain. Sab se zyada: {2}, {3}. Sab se kam: {4}, {5}."),
    (r"• The coloured label \"(.+)\" \(shown (\d+)×\) means (.+)\.", "• Rangeen nishan \"{0}\" ({1} baar) ka matlab hai: {2}."),
    (r"• A table(.*) with (\d+) row\(s\): (.+)\.", "• Ek table{0}, {1} lines: {2}."),
    (r"I find no chart or coloured label on the (.+) screen\. Buttons in a strong colour are (.+)", "{0} screen par koi chart ya rangeen nishan nahi. Gehre rang ke button {1}"),
    (r"add expense (.+), category (.+)", "kharcha {0} likhein, category {1}"),
    (r"receive (.+) cash from (.+)", "{1} se {0} naqad wasool karein"),
    (r"add product (.+), price (.+)", "naya product {0} daalein, qeemat {1}"),
    (r"change the price of (.+) from (.+) to (.+)", "{0} ki qeemat {1} se {2} karein"),
    (r"record a purchase of (.+) at (.+) each(?: from (.+?))?(?:, total (.+))?", "khareedari likhein: {0}, {1} fi adad, supplier {2}, total {3}"),
    (r"sell (.+), total (.+?), (.+)", "{0} bechein, total {1}, {2}"),
    (r"create the list (.+) with text fields: (.+)", "{0} naam ki list banayein, khaane: {1}"),
    (r"add (customer|supplier) (.+?)(?:, phone (.+))?", "{0} {1} daalein, phone {2}"),
    (r"add (-?[\d.,]+) (.+) to stock(.*)", "{1} ka {0} stock mein daalein{2}"),
    (r"remove ([\d.,]+) (.+) from stock(.*)", "{1} ka {0} stock se nikalein{2}"),
    (r"paid in cash", "naqad adaigi"), (r"all on udhaar", "poora udhaar"), (r"paid (.+) in cash, rest on udhaar", "{0} naqad, baqi udhaar"),
    (r"(.+) is named twice\.", "{0} ka naam do baar aaya hai."),
    (r"Only (.+) of (.+) are in stock\. Nothing was changed\.", "{1} ka sirf {0} stock mein hai. Kuch tabdeel nahi hua."),
    (r"Only (.+) of (.+) are in stock\.", "{1} ka sirf {0} stock mein hai."),
    (r"A product called (.+) already exists\.", "{0} naam ka product pehle se hai."),
    (r"I cannot answer questions yet\. (.+)", "Main abhi sawalon ka jawab nahi de sakta. {0}"),
    (r"I can open a screen \(say \"open stock\"\): (.+?)\. I can also (.+)\. I always ask you to confirm before changing anything, and you can watch and stop me\. Ask \"how do I …\" and I show you which buttons to press\. When the assistant is online I answer other questions about your data\.",
     "Main screen khol sakta hoon (kahein \"stock kholo\"): {0}. Main yeh bhi kar sakta hoon: {1}. Kuch bhi badalne se pehle main aap se tasdeeq karta hoon, aur aap dekh kar mujhe rok sakte hain. \"... kaise karein\" poochein to main button dikhata hoon. Assistant online ho to aap ke record ke doosre sawalon ka jawab bhi deta hoon."),
    (r"record an expense \((.+?)\), add a customer, receive a payment \((.+?)\), make a sale \((.+?)\), tell you what a customer owes(.*)",
     "kharcha likhna ({0}), gahak daalna, payment lena ({1}), sale karna ({2}), gahak ka baqaya batana{3}"),
    (r", change stock \((.+?)\), add a product or change its price, record a purchase, explain figures \((.+?)\)(.*)",
     ", stock badalna ({0}), cheez daalna ya qeemat badalna, khareedari likhna, hisaab samjhana ({1}){2}"),
    (r", create a list \((.+)\)", ", list banana ({0})"),
    (r"(.+) See (.+)\.", "{0} {1} dekhein."),
]
_PATTERNS = [(re.compile(pattern), words) for pattern, words in PATTERNS]


def _one(line: str, depth: int = 0) -> str:
    if not line or depth > 3:
        return line
    if line in TEXT:
        return TEXT[line]
    if line in FIXED:
        return FIXED[line] or line
    stripped = line.rstrip(".:")
    for known in (stripped, stripped + "."):
        if known in TEXT:
            return TEXT[known].rstrip(".") + line[len(stripped):]
    # "• Button: meaning" and "• Figure: value – meaning": the label stays, the meaning is worded
    labelled = re.match(r"(• .+?)( – |: )([^–:]+?)(\.?)$", line)
    if labelled and (labelled[3] in TEXT or labelled[3] in FIXED):
        return labelled[1] + labelled[2] + _one(labelled[3], depth + 1) + labelled[4]
    marker = re.match(r"(\d+\. |• )(.+)", line)
    if marker and not any(p.fullmatch(line) for p, _ in _PATTERNS):
        return marker[1] + _one(marker[2], depth + 1)
    for pattern, words in _PATTERNS:
        found = pattern.fullmatch(line)
        if found:
            parts = [_one(part or "", depth + 1) for part in found.groups()]
            done = words.format(*parts)
            # an optional part that was not there leaves its label behind
            return re.sub(r", (?:supplier|total|phone) (?=,|$)", "", done).strip()
    # "Screen: what it is for."
    place = re.fullmatch(r"([^:]{2,40}): (.+?)(\.?)", line)
    if place and (place[2] in TEXT or place[2].rstrip(".") in TEXT):
        return f"{place[1]}: {TEXT.get(place[2]) or TEXT[place[2].rstrip('.')]}{place[3]}"
    return line


def tr(text: str) -> str:
    return "\n".join(_one(line, 0) for line in str(text).split("\n"))


def reply(payload: dict, style: str) -> dict:
    """A finished assistant reply in the person's language. Product data and button names are not touched."""
    if style == "en" or not isinstance(payload, dict):
        return payload
    out = dict(payload)
    if out.get("answer") and out.get("tool") != "query":
        out["answer"] = tr(out["answer"])
    if out.get("guide"):
        out["guide"] = [{**step, "say": tr(step["say"])} for step in out["guide"]]
    return out
