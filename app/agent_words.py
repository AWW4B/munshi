"""The assistant's fixed replies, and which of the five forms a message is written in.

The Punjabi (Shahmukhi) and Pashto wording has not been checked by a native speaker.
"""
import re

_PASHTO = re.compile(r"[ټډړږښځڅڼۍېۀ]")
_PUNJABI = re.compile(r"[਀-੿]|(?:^|\s)(?:دا|دی|دیاں|نوں|وچ|اے|نیں|تے|کنا|کنی|کنے|دسو|وکھاؤ|تہانوں|ساڈا|اج)(?=\s|$)")
_ROMAN = re.compile(r"\b(karo|karein|kar do|kholo|dikhao|kharcha|naya|nayi|mein|haan|nahi|likho|kya|hai|diye|becho|udhaar|ka|ki|ko)\b")


def language(text: str) -> str:
    if _PASHTO.search(text):
        return "ps"
    if _PUNJABI.search(text):
        return "pa"
    if re.search(r"[؀-ۿ]{2}", text):
        return "ur"
    if _ROMAN.search(text.lower()):
        return "roman_ur"
    return "en"


_KEYS = ("confirm", "done", "cancel", "working", "failed", "ask_amount", "ask_received", "ask_qty", "ask_name",
         "ask_price", "ask_cost", "ask_fields", "ask_product", "no_product", "ask_customer", "no_customer",
         "ask_supplier", "no_supplier", "which", "expired", "owes", "owes_nothing", "payments", "no_payments")

_TABLE = {
    "en": ("Please confirm: {0}", "Done: {0}", "Cancelled. Nothing was changed.", "Doing it now: {0}",
           "I could not finish. Please check the screen before trying again.",
           "How much was the expense?", "How much did they pay?", "How many units?", "What is the name?",
           "What sale price?", "What was the cost of one unit?", "Which fields? List them with commas.",
           "Which product?", "I found no product called \"{0}\". Which product?",
           "Which customer?", "I found no customer called \"{0}\". Which customer?",
           "Which supplier?", "I found no supplier called \"{0}\". Which supplier?",
           "Which one? Reply with the number:\n{0}", "That request has expired. Nothing was changed.",
           "{0} owes {1}.", "{0} owes nothing.", "Latest payments from {0}:", "{0} has made no udhaar payments."),
    "roman_ur": ("Tasdeeq karein: {0}", "Ho gaya: {0}", "Cancel. Kuch tabdeel nahi hua.", "Kar raha hoon: {0}",
                 "Mukammal nahi ho saka. Dobara karne se pehle screen check karein.",
                 "Kharcha kitna tha?", "Kitne paise diye?", "Kitni quantity?", "Naam kya hai?",
                 "Sale price kya hai?", "Ek unit ki cost kya thi?", "Kaun se fields? Comma se likhein.",
                 "Kaun sa product?", "\"{0}\" naam ka product nahi mila. Kaun sa product?",
                 "Kaun sa customer?", "\"{0}\" naam ka customer nahi mila. Kaun sa customer?",
                 "Kaun sa supplier?", "\"{0}\" naam ka supplier nahi mila. Kaun sa supplier?",
                 "Kaun sa? Number likhein:\n{0}", "Yeh request purani ho gayi. Kuch tabdeel nahi hua.",
                 "{0} ka baqaya {1} hai.", "{0} ka koi baqaya nahi.", "{0} ki aakhri payments:", "{0} ne koi udhaar payment nahi ki."),
    "ur": ("تصدیق کریں: {0}", "ہو گیا: {0}", "منسوخ۔ کچھ تبدیل نہیں ہوا۔", "کر رہا ہوں: {0}",
           "مکمل نہیں ہو سکا۔ دوبارہ کرنے سے پہلے اسکرین دیکھ لیں۔",
           "خرچہ کتنا تھا؟", "کتنے پیسے دیے؟", "کتنی تعداد؟", "نام کیا ہے؟",
           "فروخت کی قیمت کیا ہے؟", "ایک عدد کی لاگت کیا تھی؟", "کون سے خانے؟ کاما لگا کر لکھیں۔",
           "کون سا سامان؟", "\"{0}\" نام کا سامان نہیں ملا۔ کون سا؟",
           "کون سا گاہک؟", "\"{0}\" نام کا گاہک نہیں ملا۔ کون سا گاہک؟",
           "کون سا سپلائر؟", "\"{0}\" نام کا سپلائر نہیں ملا۔ کون سا؟",
           "کون سا؟ نمبر لکھیں:\n{0}", "یہ درخواست پرانی ہو گئی۔ کچھ تبدیل نہیں ہوا۔",
           "{0} کا بقایا {1} ہے۔", "{0} کا کوئی بقایا نہیں۔", "{0} کی آخری ادائیگیاں:", "{0} نے کوئی ادھار ادائیگی نہیں کی۔"),
    "pa": ("پکا کرو: {0}", "ہو گیا: {0}", "منسوخ۔ کجھ نہیں بدلیا۔", "کر رہیا واں: {0}",
           "پورا نہیں ہو سکیا۔ دوبارہ کرن توں پہلاں سکرین ویکھ لوو۔",
           "خرچہ کنا سی؟", "کنے پیسے دتے؟", "کنی گنتی؟", "ناں کیہ اے؟",
           "ویچن دی قیمت کیہ اے؟", "اک دی لاگت کنی سی؟", "کیہڑے خانے؟ کاما لا کے لکھو۔",
           "کیہڑا سودا؟", "\"{0}\" ناں دا سودا نہیں لبھیا۔ کیہڑا؟",
           "کیہڑا گاہک؟", "\"{0}\" ناں دا گاہک نہیں لبھیا۔ کیہڑا؟",
           "کیہڑا سپلائر؟", "\"{0}\" ناں دا سپلائر نہیں لبھیا۔ کیہڑا؟",
           "کیہڑا؟ نمبر لکھو:\n{0}", "ایہہ درخواست پرانی ہو گئی۔ کجھ نہیں بدلیا۔",
           "{0} ول {1} باقی اے۔", "{0} ول کجھ باقی نہیں۔", "{0} دیاں آخری ادائیگیاں:", "{0} نے کوئی ادھار ادائیگی نہیں کیتی۔"),
    "ps": ("تایید یې کړئ: {0}", "وشو: {0}", "لغوه شو. هیڅ بدل نه شو.", "اوس یې کوم: {0}",
           "بشپړ نه شو. بیا هڅې مخکې سکرین وګورئ.",
           "لګښت څومره و؟", "څومره پیسې یې ورکړې؟", "څو دانې؟", "نوم څه دی؟",
           "د پلور بیه څه ده؟", "د یوې دانې لګښت څومره و؟", "کومې خانې؟ په کامه یې ولیکئ.",
           "کوم توکی؟", "د \"{0}\" په نوم توکی ونه موندل شو. کوم یو؟",
           "کوم پیرودونکی؟", "د \"{0}\" په نوم پیرودونکی ونه موندل شو. کوم یو؟",
           "کوم عرضه کوونکی؟", "د \"{0}\" په نوم عرضه کوونکی ونه موندل شو. کوم یو؟",
           "کوم یو؟ شمېره ولیکئ:\n{0}", "دا غوښتنه زړه شوه. هیڅ بدل نه شو.",
           "پر {0} باندې {1} پور دی.", "پر {0} باندې پور نشته.", "د {0} وروستۍ تادیې:", "{0} د پور تادیه نه ده کړې."),
}
WORDS = {code: dict(zip(_KEYS, row, strict=True)) for code, row in _TABLE.items()}
