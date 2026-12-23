import os, re, json, base64
import requests

CID = os.environ["EBAY_CLIENT_ID"]
SECRET = os.environ["EBAY_CLIENT_SECRET"]
TG_TOKEN = os.environ["TELEGRAM_TOKEN"]
TG_CHAT = os.environ["TELEGRAM_CHAT_ID"]

MAX_FEEDBACK = 150
MIN_PERCENT = 90
MAX_ALERTS = 15

MARKETS = {
    "EBAY_IT": ("EUR", 80, "it"), "EBAY_DE": ("EUR", 80, "de"),
    "EBAY_AT": ("EUR", 80, "de"), "EBAY_FR": ("EUR", 80, "fr"),
    "EBAY_BE": ("EUR", 80, "fr"), "EBAY_ES": ("EUR", 80, "es"),
    "EBAY_NL": ("EUR", 80, "nl"), "EBAY_IE": ("EUR", 80, "en"),
    "EBAY_GB": ("GBP", 68, "en"), "EBAY_US": ("USD", 90, "en"),
    "EBAY_CA": ("CAD", 125, "en"), "EBAY_AU": ("AUD", 135, "en"),
    "EBAY_PL": ("PLN", 340, "pl"), "EBAY_CH": ("CHF", 75, "de"),
}

QUERIES = {
    "it": ["orologio vintage donna", "orologio meccanico carica manuale",
           "bracciale punzonato", "catenina punzonata", "anello punzone",
           "gioielli lotto eredità"],
    "de": ["Damenuhr Handaufzug vintage", "Armbanduhr Damen 585",
           "Goldkette 585", "Ring 585 gestempelt",
           "Schmuck Konvolut Nachlass", "Armband gestempelt alt"],
    "fr": ["montre ancienne femme", "montre mécanique vintage",
           "bracelet poinçon", "chaîne poinçon", "bague poinçon",
           "lot bijoux anciens"],
    "es": ["reloj antiguo mujer", "reloj cuerda vintage",
           "pulsera punzonada", "cadena oro 18k", "anillo sello oro",
           "lote joyas antiguas"],
    "nl": ["dames horloge vintage", "horloge handopwind",
           "armband gestempeld", "ketting 585", "ring 585",
           "sieraden kavel erfenis"],
    "pl": ["zegarek damski vintage", "zegarek mechaniczny",
           "bransoletka próba 585", "łańcuszek próba 585",
           "pierścionek próba 585", "biżuteria zestaw po babci"],
    "en": ["vintage ladies watch mechanical", "ladies cocktail watch bracelet",
           "hallmarked bracelet", "hallmarked chain", "hallmarked ring",
           "estate jewellery lot"],
}

BAD = re.compile(
    r"\b(plated|filled|gold ?tone|goldtone|gf|gp|hge|gep|rolled gold|"
    r"doubl[ée]e?|plaqu[ée]e?|vergoldet|chapado|placcato|dorato|dor[ée]e?|"
    r"dorado|pozłacany|złocony|verguld\w*|quartz|quarz|quarzo|cuarzo|"
    r"kwarc\w*|costume|fashion|replica|imitation|faux|fake|silver ?tone)\b",
    re.I)
PURITY = re.compile(
    r"\b(750|585|583|375|916|875|18 ?k|18 ?kt|14 ?k|14 ?kt|9 ?ct|9 ?k|10 ?k|"
    r"22 ?k|21 ?k|18 ?carat\w*|14 ?carat\w*|9 ?carat\w*|18 ?karat|14 ?karat)\b",
    re.I)
HALL = re.compile(
    r"punz\w*|poin[cç]on\w*|hallmark\w*|gestempelt|gestempeld|stamped|"
    r"\bmarked\b|próba", re.I)
OLD = re.compile(
    r"vintage|antique|antik\w*|antiq\w*|ancien\w*|antiguo|antigua|"
    r"d'epoca|antic[oai]\b|vecch\w*|eredit\w*|nachla\w*|estate|erfenis|po babci", re.I)


def get_token():
    auth = base64.b64encode(f"{CID}:{SECRET}".encode()).decode()
    r = requests.post(
        "https://api.ebay.com/identity/v1/oauth2/token",
        headers={"Authorization": f"Basic {auth}",
                 "Content-Type": "application/x-www-form-urlencoded"},
        data={"grant_type": "client_credentials",
              "scope": "https://api.ebay.com/oauth/api_scope"},
        timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def search(token, market, cur, maxp, q):
    flt = (f"price:[..{maxp}],priceCurrency:{cur},"
           f"sellerAccountTypes:{{INDIVIDUAL}},deliveryCountry:IT")
    r = requests.get(
        "https://api.ebay.com/buy/browse/v1/item_summary/search",
        headers={"Authorization": f"Bearer {token}",
                 "X-EBAY-C-MARKETPLACE-ID": market,
                 "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=IT"},
        params={"q": q, "filter": flt, "sort": "newlyListed", "limit": 50},
        timeout=30)
    if r.status_code != 200:
        print("ERRORE", market, q, r.status_code, r.text[:300])
        return []
    return r.json().get("itemSummaries", [])


def send(text):
    requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                  data={"chat_id": TG_CHAT, "text": text}, timeout=30)


def load_seen():
    try:
        with open("seen.json") as f:
            return json.load(f)
    except Exception:
        return []


def main():
    token = get_token()
    seen_list = load_seen()
    seen = set(seen_list)
    found, batch = [], set()

    def mark(iid):
        if iid not in seen:
            seen.add(iid)
            seen_list.append(iid)

    for market, (cur, maxp, lang) in MARKETS.items():
        for q in QUERIES[lang]:
            for it in search(token, market, cur, maxp, q):
                iid = it.get("itemId")
                if not iid or iid in seen or iid in batch:
                    continue
                try:
                    title = it.get("title", "")
                    s = it.get("seller", {})
                    fb = int(s.get("feedbackScore", 0))
                    pct = float(s.get("feedbackPercentage", 100))
                    price = float(it["price"]["value"])
                    opts = it.get("shippingOptions") or []
                    ship = 0.0
                    if opts:
                        ship = float(opts[0].get("shippingCost", {})
                                     .get("value", 0))
                except Exception:
                    mark(iid)
                    continue
                score = 0
                if PURITY.search(title): score += 3
                if HALL.search(title): score += 2
                if OLD.search(title): score += 1
                if fb <= 30: score += 1
                if (BAD.search(title) or fb > MAX_FEEDBACK
                        or pct < MIN_PERCENT or price + ship > maxp
                        or score < 2):
                    mark(iid)
                    continue
                batch.add(iid)
                found.append({"score": score, "it": it, "market": market,
                              "cur": cur, "price": price, "ship": ship,
                              "fb": fb, "pct": pct, "iid": iid})

    found.sort(key=lambda x: (-x["score"], x["price"] + x["ship"]))
    for f in found[:MAX_ALERTS]:
        it, s = f["it"], f["it"].get("seller", {})
        asta = " [ASTA]" if "AUCTION" in (it.get("buyingOptions") or []) else ""
        send(f"{f['score']} punti{asta} - {it.get('title', '')}\n"
             f"{f['market'][5:]}: {f['price']:.0f} {f['cur']} + "
             f"sped. {f['ship']:.0f}\n"
             f"Venditore: {s.get('username', '?')} "
             f"({f['fb']} recensioni, {f['pct']:.0f}%)\n"
             f"{it.get('itemWebUrl', '')}")
        mark(f["iid"])

    with open("seen.json", "w") as f:
        json.dump(seen_list[-20000:], f)
    print("Trovati:", len(found), "- inviati:", min(len(found), MAX_ALERTS))


if __name__ == "__main__":
    main()
 QUERIES = {
    "it": ["orologio vintage donna", "orologio meccanico carica manuale",
           "bracciale punzonato", "catenina punzonata", "anello punzone",
           "gioielli lotto eredità"],
    "de": ["Damenuhr Handaufzug vintage", "Armbanduhr Damen antik",
           "Halskette alt Nachlass", "Ring gestempelt alt",
           "Schmuck Konvolut Nachlass", "Armband gestempelt alt"],
    "fr": ["montre ancienne femme", "montre mécanique vintage",
           "bracelet poinçon", "chaîne poinçon", "bague poinçon",
           "lot bijoux anciens"],
    "es": ["reloj antiguo mujer", "reloj cuerda vintage",
           "pulsera punzonada", "cadena antigua", "anillo sello antiguo",
           "lote joyas antiguas"],
    "nl": ["dames horloge vintage", "horloge handopwind",
           "armband gestempeld", "ketting antiek", "ring antiek",
           "sieraden kavel erfenis"],
    "pl": ["zegarek damski vintage", "zegarek mechaniczny",
           "bransoletka stara", "łańcuszek stary",
           "pierścionek stary", "biżuteria zestaw po babci"],
    "en": ["vintage ladies watch mechanical", "ladies cocktail watch bracelet",
           "hallmarked bracelet", "hallmarked chain", "hallmarked ring",
           "estate jewellery lot"],
}

BAD = re.compile(BAD.pattern + "|" + PURITY.pattern, re.I)
