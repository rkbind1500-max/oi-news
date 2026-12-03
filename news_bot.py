"""
News Watch Bot (news_bot.py)
-----------------------------
Khabar ke feeds (Google News + kuch news sites) dekhta hai. Agar koi khabar
kisi F&O stock se judi ho ya poore market / sector ko hila sakti ho, to
Telegram par alert bhejta hai ki kaunsa stock upar ya neeche ja sakta hai.

NOTE: Ye rule-based (shabdon par based) andaza hai. Ye pakka nahi hota.
Trade se pehle khabar khud padhein.

Modes:
    python news_bot.py --run     (asli kaam, ye schedule me chalta hai)
    python news_bot.py --check   (har feed chal raha hai ya nahi, Telegram par report)
    python news_bot.py --test    (Telegram par ek test message)

Zaroori settings (GitHub Secrets):  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
"""

import os
import re
import sys
import json
import time
import html
import hashlib
import urllib.parse
import datetime as dt
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests

IST = ZoneInfo("Asia/Kolkata")
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TG_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

STATE_FILE = "seen.json"
MAX_AGE_MIN = 120          # isse purani khabar ignore
MAX_ALERTS = 8             # ek run me max alert
STOCK_COOLDOWN_MIN = 60    # ek hi stock ka alert 60 min me dobara nahi
SCRIP_MASTER_URL = (
    "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def gnews(q):
    return ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q) +
            "&hl=en-IN&gl=IN&ceid=IN:en")


FEEDS = [
    ("Google: shares/NSE", gnews("NSE shares stock India when:1h")),
    ("Google: Sensex Nifty", gnews("Sensex OR Nifty when:1h")),
    ("Google: RBI SEBI", gnews("RBI OR SEBI when:1h")),
    ("Google: results", gnews("quarterly results net profit India shares when:1h")),
    ("Google: orders/deals", gnews("bags order OR block deal OR buyback OR acquisition India shares when:1h")),
    ("Google: crude/rupee", gnews("crude oil OR Brent OR rupee dollar when:1h")),
    ("Google: global", gnews("Federal Reserve OR tariff OR Wall Street OR Iran OR Israel OR Russia when:1h")),
    ("ET Markets", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
    ("ET Stocks", "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms"),
    ("Moneycontrol", "https://www.moneycontrol.com/rss/latestnews.xml"),
    ("Moneycontrol Market", "https://www.moneycontrol.com/rss/marketreports.xml"),
    ("Mint Markets", "https://www.livemint.com/rss/markets"),
    ("Business Standard", "https://www.business-standard.com/rss/markets-106.rss"),
    ("BusinessLine", "https://www.thehindubusinessline.com/markets/feeder/default.rss"),
]

# ------------------------------------------------------------------
# F&O stock -> khabar me aane wale naam
# ------------------------------------------------------------------
ALIASES = {
    "ABB": "abb india", "ABCAPITAL": "aditya birla capital", "ABFRL": "aditya birla fashion",
    "ACC": "acc ltd|acc cement", "ADANIENSOL": "adani energy solutions",
    "ADANIENT": "adani enterprises", "ADANIGREEN": "adani green", "ADANIPORTS": "adani ports",
    "ADANIPOWER": "adani power", "ALKEM": "alkem laboratories|alkem labs",
    "AMBUJACEM": "ambuja cement", "ANGELONE": "angel one", "APLAPOLLO": "apl apollo",
    "APOLLOHOSP": "apollo hospitals", "APOLLOTYRE": "apollo tyres", "ASHOKLEY": "ashok leyland",
    "ASIANPAINT": "asian paints", "ASTRAL": "astral ltd|astral pipes", "AUBANK": "au small finance",
    "AUROPHARMA": "aurobindo pharma", "AXISBANK": "axis bank", "BAJAJ-AUTO": "bajaj auto",
    "BAJAJFINSV": "bajaj finserv", "BAJFINANCE": "bajaj finance", "BALKRISIND": "balkrishna industries",
    "BANDHANBNK": "bandhan bank", "BANKBARODA": "bank of baroda", "BANKINDIA": "bank of india",
    "BATAINDIA": "bata india", "BDL": "bharat dynamics", "BEL": "bharat electronics",
    "BERGEPAINT": "berger paints", "BHARATFORG": "bharat forge", "BHARTIARTL": "bharti airtel|airtel",
    "BHEL": "bhel|bharat heavy electricals", "BIOCON": "biocon", "BLUESTARCO": "blue star",
    "BOSCHLTD": "bosch ltd|bosch india", "BPCL": "bpcl|bharat petroleum", "BRITANNIA": "britannia",
    "BSE": "bse ltd", "CAMS": "computer age management", "CANBK": "canara bank",
    "CDSL": "cdsl|central depository services", "CESC": "cesc", "CGPOWER": "cg power",
    "CHAMBLFERT": "chambal fertilisers", "CHOLAFIN": "cholamandalam", "CIPLA": "cipla",
    "COALINDIA": "coal india", "COCHINSHIP": "cochin shipyard", "COFORGE": "coforge",
    "COLPAL": "colgate-palmolive|colgate palmolive|colgate", "CONCOR": "container corporation|concor",
    "COROMANDEL": "coromandel international", "CROMPTON": "crompton greaves",
    "CUMMINSIND": "cummins india", "CYIENT": "cyient", "DABUR": "dabur", "DALBHARAT": "dalmia bharat",
    "DEEPAKNTR": "deepak nitrite", "DELHIVERY": "delhivery",
    "DIVISLAB": "divi's laboratories|divis laboratories|divi's labs|divis labs",
    "DIXON": "dixon technologies", "DLF": "dlf", "DMART": "avenue supermarts|dmart",
    "DRREDDY": "dr reddy's|dr reddys|dr. reddy's", "EICHERMOT": "eicher motors|royal enfield",
    "ESCORTS": "escorts kubota", "ETERNAL": "eternal ltd|zomato", "EXIDEIND": "exide industries",
    "FEDERALBNK": "federal bank", "FORTIS": "fortis healthcare", "GAIL": "gail",
    "GLENMARK": "glenmark", "GMRAIRPORT": "gmr airports", "GODREJCP": "godrej consumer",
    "GODREJPROP": "godrej properties", "GRANULES": "granules india", "GRASIM": "grasim",
    "GUJGASLTD": "gujarat gas", "HAL": "hindustan aeronautics", "HAVELLS": "havells",
    "HCLTECH": "hcl technologies|hcltech|hcl tech", "HDFCAMC": "hdfc amc|hdfc asset management",
    "HDFCBANK": "hdfc bank", "HDFCLIFE": "hdfc life", "HEROMOTOCO": "hero motocorp", "HFCL": "hfcl",
    "HINDALCO": "hindalco", "HINDCOPPER": "hindustan copper", "HINDPETRO": "hpcl|hindustan petroleum",
    "HINDUNILVR": "hindustan unilever", "HINDZINC": "hindustan zinc", "HUDCO": "hudco",
    "ICICIBANK": "icici bank", "ICICIGI": "icici lombard", "ICICIPRULI": "icici prudential life",
    "IDEA": "vodafone idea", "IDFCFIRSTB": "idfc first bank", "IEX": "indian energy exchange",
    "IGL": "indraprastha gas", "IIFL": "iifl finance", "INDHOTEL": "indian hotels",
    "INDIANB": "indian bank", "INDIGO": "indigo|interglobe aviation", "INDUSINDBK": "indusind bank",
    "INDUSTOWER": "indus towers", "INFY": "infosys", "INOXWIND": "inox wind",
    "IOC": "indian oil|iocl", "IPCALAB": "ipca laboratories", "IRB": "irb infrastructure",
    "IRCTC": "irctc", "IREDA": "ireda", "IRFC": "irfc", "ITC": "itc ltd|itc share|itc stock",
    "JINDALSTEL": "jindal steel", "JIOFIN": "jio financial", "JKCEMENT": "jk cement",
    "JSL": "jindal stainless", "JSWENERGY": "jsw energy", "JSWSTEEL": "jsw steel",
    "JUBLFOOD": "jubilant foodworks", "KALYANKJIL": "kalyan jewellers",
    "KAYNES": "kaynes technology", "KEC": "kec international", "KEI": "kei industries",
    "KFINTECH": "kfin technologies", "KOTAKBANK": "kotak mahindra bank|kotak bank",
    "KPITTECH": "kpit technologies", "LALPATHLAB": "dr lal pathlabs", "LAURUSLABS": "laurus labs",
    "LICHSGFIN": "lic housing", "LICI": "life insurance corporation|lic share",
    "LODHA": "macrotech|lodha", "LT": "larsen & toubro|larsen and toubro|l&t",
    "LTF": "l&t finance", "LTIM": "ltimindtree|lti mindtree", "LUPIN": "lupin",
    "M&M": "mahindra & mahindra|mahindra and mahindra", "M&MFIN": "mahindra finance|m&m financial",
    "MANAPPURAM": "manappuram", "MANKIND": "mankind pharma", "MARICO": "marico",
    "MARUTI": "maruti suzuki|maruti", "MAXHEALTH": "max healthcare", "MAZDOCK": "mazagon dock",
    "MCX": "multi commodity exchange|mcx", "MFSL": "max financial", "MGL": "mahanagar gas",
    "MOTHERSON": "samvardhana motherson|motherson sumi", "MPHASIS": "mphasis",
    "MRF": "mrf ltd|mrf share", "MUTHOOTFIN": "muthoot finance",
    "NAM-INDIA": "nippon life india asset", "NATIONALUM": "national aluminium|nalco",
    "NAUKRI": "info edge|naukri", "NAVINFLUOR": "navin fluorine", "NBCC": "nbcc", "NCC": "ncc ltd",
    "NESTLEIND": "nestle india", "NHPC": "nhpc", "NMDC": "nmdc", "NTPC": "ntpc", "NUVAMA": "nuvama",
    "NYKAA": "nykaa|fsn e-commerce", "OBEROIRLTY": "oberoi realty",
    "OFSS": "oracle financial services", "OIL": "oil india", "ONGC": "ongc|oil and natural gas",
    "PAGEIND": "page industries", "PATANJALI": "patanjali foods", "PAYTM": "paytm|one97",
    "PEL": "piramal enterprises", "PERSISTENT": "persistent systems", "PETRONET": "petronet lng",
    "PFC": "power finance corporation", "PGEL": "pg electroplast", "PHOENIXLTD": "phoenix mills",
    "PIDILITIND": "pidilite", "PIIND": "pi industries", "PNB": "punjab national bank",
    "PNBHOUSING": "pnb housing", "POLICYBZR": "pb fintech|policybazaar", "POLYCAB": "polycab",
    "POWERGRID": "power grid", "POWERINDIA": "hitachi energy india", "PPLPHARMA": "piramal pharma",
    "PRESTIGE": "prestige estates", "PVRINOX": "pvr inox", "RAMCOCEM": "ramco cements",
    "RBLBANK": "rbl bank", "RECLTD": "rec ltd|rural electrification",
    "RELIANCE": "reliance industries|ril|reliance retail|jio platforms",
    "RVNL": "rail vikas nigam|rvnl", "SAIL": "steel authority of india",
    "SAMMAANCAP": "sammaan capital", "SBICARD": "sbi cards|sbi card", "SBILIFE": "sbi life",
    "SBIN": "state bank of india|sbi", "SHREECEM": "shree cement", "SHRIRAMFIN": "shriram finance",
    "SIEMENS": "siemens ltd|siemens india", "SJVN": "sjvn", "SOLARINDS": "solar industries",
    "SONACOMS": "sona blw|sona comstar", "SRF": "srf ltd", "SUNPHARMA": "sun pharma",
    "SUNTV": "sun tv", "SUPREMEIND": "supreme industries", "SUZLON": "suzlon", "SWIGGY": "swiggy",
    "SYNGENE": "syngene", "SYRMA": "syrma sgs", "TATACHEM": "tata chemicals",
    "TATACOMM": "tata communications", "TATACONSUM": "tata consumer", "TATAELXSI": "tata elxsi",
    "TATAPOWER": "tata power", "TATASTEEL": "tata steel", "TATATECH": "tata technologies",
    "TCS": "tcs|tata consultancy", "TECHM": "tech mahindra", "TIINDIA": "tube investments",
    "TITAGARH": "titagarh", "TITAN": "titan company|titan share|titan stock",
    "TMPV": "tata motors", "TORNTPHARM": "torrent pharma", "TORNTPOWER": "torrent power",
    "TRENT": "trent ltd|trent share|westside", "TVSMOTOR": "tvs motor",
    "UBL": "united breweries", "ULTRACEMCO": "ultratech cement|ultratech",
    "UNIONBANK": "union bank of india", "UNITDSPR": "united spirits", "UNOMINDA": "uno minda",
    "UPL": "upl ltd|upl share", "VBL": "varun beverages", "VEDL": "vedanta", "VOLTAS": "voltas",
    "WAAREEENER": "waaree energies", "WIPRO": "wipro", "YESBANK": "yes bank",
    "ZYDUSLIFE": "zydus lifesciences|zydus life", "ACUTAAS": "acutaas", "APARINDS": "apar industries",
    "AMBER": "amber enterprises", "360ONE": "360 one wam", "ZEEL": "zee entertainment",
    "INDIAMART": "indiamart", "METROPOLIS": "metropolis healthcare",
}

GROUPS = {
    "adani group": ["ADANIENT", "ADANIPORTS", "ADANIGREEN", "ADANIENSOL", "ADANIPOWER"],
    "tata group": ["TCS", "TATASTEEL", "TATAPOWER", "TITAN", "TATACONSUM", "TATACHEM", "TRENT", "TMPV"],
}

IT = ["TCS", "INFY", "WIPRO", "HCLTECH", "TECHM", "LTIM", "COFORGE", "PERSISTENT", "MPHASIS"]
BANKS = ["HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK", "KOTAKBANK", "BAJFINANCE", "SHRIRAMFIN"]
OMC = ["BPCL", "HINDPETRO", "IOC"]
UP_W = r"(?:surge[sd]?|jump[s]?|spike[sd]?|soar[s]?|climb[s]?|ris(?:e|es|ing)|rall(?:y|ies)|hit[s]?)"
DN_W = r"(?:fall[s]?|drop[s]?|slump[s]?|tumble[s]?|slide[s]?|declin\w+|cool\w*|plunge[s]?|ease[s]?)"
CRUDE = r"(?:crude|brent|oil prices?)"

MACRO_RULES = [
    (rf"{CRUDE}\W.*?\b{UP_W}\b|\b{UP_W}\b.*?\b{CRUDE}",
     "Crude tel mehnga: OMC/paint/airline par dabav, ONGC/OIL ko fayda",
     [(s, "NEG") for s in OMC + ["ASIANPAINT", "INDIGO"]] + [("ONGC", "POS"), ("OIL", "POS")]),
    (rf"{CRUDE}\W.*?\b{DN_W}\b|\b{DN_W}\b.*?\b{CRUDE}",
     "Crude tel sasta: OMC/paint/airline ko fayda, ONGC/OIL par dabav",
     [(s, "POS") for s in OMC + ["ASIANPAINT", "INDIGO"]] + [("ONGC", "NEG"), ("OIL", "NEG")]),
    (r"rbi\W.*?\b(?:cuts?|lowers?|reduces?)\b.*?\b(?:repo|rates?)\b|repo rate cut",
     "RBI rate cut: bank/NBFC/auto/real estate ko fayda",
     [(s, "POS") for s in BANKS + ["DLF", "MARUTI"]]),
    (r"rbi\W.*?\b(?:hikes?|raises?|increases?)\b.*?\b(?:repo|rates?)\b|repo rate hike",
     "RBI rate hike: bank/NBFC/auto/real estate par dabav",
     [(s, "NEG") for s in BANKS + ["DLF", "MARUTI"]]),
    (r"rupee\W.*?\b(?:falls?|slumps?|weakens?|tumbles?|record low|hits? low)\b",
     "Rupee kamzor: IT/pharma exporters ko fayda, OMC/airline par dabav",
     [(s, "POS") for s in IT + ["SUNPHARMA"]] + [(s, "NEG") for s in OMC + ["INDIGO"]]),
    (r"rupee\W.*?\b(?:rises?|gains?|strengthens?|jumps?)\b",
     "Rupee mazboot: IT exporters par dabav, OMC/airline ko fayda",
     [(s, "NEG") for s in IT] + [(s, "POS") for s in OMC + ["INDIGO"]]),
    (r"\b(?:war|missile strikes?|airstrikes?|military strikes?|escalation)\b.*?\b(?:israel|iran|russia|ukraine|china|taiwan|pakistan)\b",
     "Jung/tanav: poore market par dabav, defence stocks me tezi ka andaza",
     [("INDIGO", "NEG")] + [(s, "POS") for s in ("HAL", "BEL", "BDL", "MAZDOCK", "BHARATFORG")]),
    (r"\bfed(?:eral reserve)?\b.*?\b(?:cuts?|lowers?)\b.*?\brates?\b",
     "US Fed rate cut: IT aur bank stocks ke liye positive",
     [(s, "POS") for s in IT + BANKS]),
    (r"\bfed(?:eral reserve)?\b.*?\b(?:hikes?|raises?)\b.*?\brates?\b",
     "US Fed rate hike: IT aur bank stocks par dabav",
     [(s, "NEG") for s in IT + BANKS]),
    (r"h-?1b|visa fee|outsourcing tax",
     "US visa/tax khabar: IT stocks par dabav",
     [(s, "NEG") for s in IT]),
    (r"\bgold\b.*?\b(?:record|surges?|jumps?|rall(?:y|ies)|soars?)\b",
     "Sona mehnga: gold-loan NBFC ko fayda, jewellery par dabav",
     [("MUTHOOTFIN", "POS"), ("MANAPPURAM", "POS"), ("TITAN", "NEG"), ("KALYANKJIL", "NEG")]),
]

POS_RE = re.compile(
    r"\b(surge[sd]?|soar[s]?|jump[s]?|rall(?:y|ies)|gain[s]?|climb[s]?|rise[s]?|record high|"
    r"beat[s]?|tops? estimates|strong|robust|upgrade[sd]?|buy rating|raises? target|target raised|"
    r"bags?|wins?|secures?|order win|buyback|dividend|bonus|approval|approved|outperform\w*|"
    r"upbeat|growth|profit (?:rises|jumps|surges|up))\b", re.I)
NEG_RE = re.compile(
    r"\b(plunge[sd]?|tumble[sd]?|slump[sd]?|fall[s]?|drop[s]?|slide[s]?|sink[s]?|crash\w*|"
    r"loss|losses|net loss|miss(?:es|ed)?|weak|downgrade[sd]?|sell rating|cuts? target|target cut|"
    r"slash\w* target|probe|fraud|raid(?:s|ed)?|penalty|fined?|show[- ]cause|sebi order|banned|"
    r"resign\w*|default\w*|recall\w*|shutdown|halt(?:s|ed)?|disappoint\w*|decline[sd]?|lawsuit|"
    r"tax demand|scam|insolvency|bankruptcy|slowdown)\b", re.I)
EVENT_RE = re.compile(
    r"\b(results?|earnings|q[1-4]|orders?|acquir\w+|merger|demerger|buyout|block deal|bulk deal|"
    r"stake|bonus|split|dividend|buyback|sebi|cbi|raid|resign\w*|ceo|ipo|qip|ofs|guidance|"
    r"usfda|fda|recall|approval|penalty|probe|fraud)\b", re.I)


# ------------------------------------------------------------------
# state (seen.json) - purani khabar dobara na bhejne ke liye
# ------------------------------------------------------------------
def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            s = json.load(f)
    except Exception:
        s = {}
    s.setdefault("seen", {})
    s.setdefault("stock_cd", {})
    s.setdefault("fno", {"ts": 0, "symbols": []})
    return s


def save_state(s):
    cutoff = time.time() - 3 * 86400
    s["seen"] = {k: v for k, v in s["seen"].items() if v > cutoff}
    s["stock_cd"] = {k: v for k, v in s["stock_cd"].items() if v > cutoff}
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f)


def fno_symbols(state):
    """Angel One ke scrip master se F&O stock list (hafte me ek baar)."""
    if time.time() - state["fno"]["ts"] < 7 * 86400 and state["fno"]["symbols"]:
        return set(state["fno"]["symbols"])
    try:
        data = requests.get(SCRIP_MASTER_URL, timeout=90).json()
        syms = sorted({d["name"] for d in data
                       if d.get("exch_seg") == "NFO" and d.get("instrumenttype") == "FUTSTK"})
        if syms:
            state["fno"] = {"ts": time.time(), "symbols": syms}
            return set(syms)
    except Exception as ex:
        print(f"F&O list nahi mili: {ex}")
    return set(state["fno"]["symbols"]) or None


# ------------------------------------------------------------------
# khabar utha kar samajhna
# ------------------------------------------------------------------
def fetch_feed(name, url):
    r = requests.get(url, headers={"User-Agent": UA}, timeout=25)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    out = []
    for it in root.iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        if not title:
            continue
        pub = it.findtext("pubDate")
        ts = None
        if pub:
            try:
                ts = parsedate_to_datetime(pub)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=dt.timezone.utc)
            except Exception:
                ts = None
        desc = re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or ""))
        out.append({
            "title": title, "link": (it.findtext("link") or "").strip(),
            "ts": ts, "desc": re.sub(r"\s+", " ", desc).strip()[:300],
            "src": (it.findtext("source") or name).strip(),
        })
    return out


def title_key(title):
    t = re.sub(r"\s[-|–]\s[^-|–]{2,40}$", "", title).lower()   # " - Source" hatao
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return hashlib.md5(t.encode()).hexdigest()[:16]


def build_matchers(fno):
    pairs = []
    for sym, al in ALIASES.items():
        if fno is not None and sym not in fno:
            continue
        for a in al.split("|"):
            pairs.append((a.strip().lower(), sym))
    pairs.sort(key=lambda p: -len(p[0]))   # lamba naam pehle (SBI Life > SBI)
    return [(re.compile(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])"), a, s) for a, s in pairs]


def find_stocks(text, matchers):
    low = " " + text.lower() + " "
    found = []
    for rx, alias, sym in matchers:
        if rx.search(low):
            if sym not in found:
                found.append(sym)
            low = rx.sub(" " * len(alias), low)   # dobara match na ho
    for g, syms in GROUPS.items():
        if g in text.lower():
            for s in syms:
                if s not in found:
                    found.append(s)
    return found


def analyze(item, matchers, fno):
    text = item["title"]
    full = text + " " + item["desc"]
    stocks = find_stocks(text, matchers)
    pos = len(POS_RE.findall(full))
    neg = len(NEG_RE.findall(full))
    event = bool(EVENT_RE.search(text))
    res = {"stocks": [], "dir": "NEU", "score": 0, "macro": None, "effects": []}
    if stocks and (pos != neg or event):
        res["stocks"] = stocks[:4]
        res["dir"] = "POS" if pos > neg else ("NEG" if neg > pos else "NEU")
        res["score"] = abs(pos - neg) + (1 if event else 0)
    low = text.lower()
    for pat, note, effects in MACRO_RULES:
        if re.search(pat, low):
            res["macro"] = note
            res["effects"] = [(s, d) for s, d in effects if fno is None or s in fno]
            res["score"] = max(res["score"], 2)
            break
    if not res["stocks"] and not res["macro"]:
        return None
    return res


def fmt_time(ts):
    return ts.astimezone(IST).strftime("%d-%b %I:%M %p") if ts else "samay pata nahi"


def alert_text(item, a):
    arrow = {"POS": "🟢 UPAR ja sakta hai", "NEG": "🔴 NEECHE ja sakta hai", "NEU": "⚪ asar pakka nahi (dhyan rakhein)"}
    lines = []
    if a["stocks"]:
        lines.append("🔔 KHABAR ALERT")
        lines.append("Stock: " + ", ".join(a["stocks"]))
        lines.append("Asar (andaza): " + arrow[a["dir"]])
    else:
        lines.append("🌐 MACRO KHABAR")
    if a["macro"]:
        lines.append("Sector/market asar: " + a["macro"])
        up = [s for s, d in a["effects"] if d == "POS"]
        dn = [s for s, d in a["effects"] if d == "NEG"]
        if up:
            lines.append("🟢 Upar: " + ", ".join(up))
        if dn:
            lines.append("🔴 Neeche: " + ", ".join(dn))
    lines.append("")
    lines.append("Khabar: " + item["title"])
    lines.append(f"Source: {item['src']} | {fmt_time(item['ts'])}")
    if item["link"]:
        lines.append(item["link"])
    lines.append("⚠️ Shabdon se banaya andaza hai, pakka nahi. Khabar khud padhein.")
    return "\n".join(lines)


def tg(text):
    if not TG_TOKEN or not TG_CHAT_ID:
        print("Telegram settings nahi mili.")
        print(text)
        return
    try:
        r = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                          data={"chat_id": TG_CHAT_ID, "text": text[:4000],
                                "disable_web_page_preview": "true"}, timeout=30)
        if r.status_code != 200:
            print("Telegram error:", r.status_code)
    except Exception as ex:
        print(f"Telegram error: {type(ex).__name__}")


# ------------------------------------------------------------------
# modes
# ------------------------------------------------------------------
def run():
    state = load_state()
    fno = fno_symbols(state)
    matchers = build_matchers(fno)
    now_ts = time.time()
    utc_now = dt.datetime.now(dt.timezone.utc)

    items, ok, bad = [], 0, 0
    for name, url in FEEDS:
        try:
            items.extend(fetch_feed(name, url))
            ok += 1
        except Exception as ex:
            bad += 1
            print(f"FEED FAIL {name}: {type(ex).__name__}")
    print(f"Feeds chale: {ok}, fail: {bad}, total khabrein: {len(items)}")

    cands = []
    for it in items:
        key = title_key(it["title"])
        if key in state["seen"]:
            continue
        state["seen"][key] = now_ts
        if it["ts"] and (utc_now - it["ts"]).total_seconds() > MAX_AGE_MIN * 60:
            continue
        a = analyze(it, matchers, fno)
        if a:
            cands.append((a["score"], it, a))

    cands.sort(key=lambda c: -c[0])
    sent, skipped, used_stocks = 0, 0, set()
    for score, it, a in cands:
        if a["stocks"]:
            fresh = [s for s in a["stocks"]
                     if now_ts - state["stock_cd"].get(s, 0) > STOCK_COOLDOWN_MIN * 60
                     and s not in used_stocks]
            if not fresh and not a["macro"]:
                continue
            if fresh:
                a["stocks"] = fresh
            elif a["macro"]:
                a["stocks"] = []
        if sent >= MAX_ALERTS:
            skipped += 1
            continue
        tg(alert_text(it, a))
        sent += 1
        for s in a["stocks"]:
            state["stock_cd"][s] = now_ts
            used_stocks.add(s)
        time.sleep(0.6)
    if skipped:
        tg(f"ℹ️ Aur {skipped} khabrein bhi thi jo is baar nahi bheji (limit {MAX_ALERTS}).")
    print(f"Alert bheje: {sent}")
    save_state(state)


def check():
    lines = ["🧪 NEWS BOT FEED CHECK"]
    total = 0
    for name, url in FEEDS:
        try:
            n = len(fetch_feed(name, url))
            total += n
            lines.append(f"✅ {name}: {n} khabrein")
        except Exception as ex:
            lines.append(f"❌ {name}: {type(ex).__name__}")
    state = load_state()
    fno = fno_symbols(state)
    save_state(state)
    lines.append("")
    lines.append(f"F&O stock list: {len(fno) if fno else 'nahi mili'}")
    lines.append(f"Total khabrein: {total}")
    msg = "\n".join(lines)
    print(msg)
    tg(msg)


def test():
    tg("✅ News bot test OK. Ab F&O stocks aur market ki khabrein yahin aayengi.")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    elif "--test" in sys.argv:
        test()
    else:
        run()
