"""Utilitaires partagés pour les scrapers modulaires LudoRadar."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from urllib.parse import urlparse

import httpx

DEFAULT_BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

LOCAL_COVER_POOL = {
    "deduction": "/src/assets/images/cover_deduction_clockwork_1795545329455.jpg",
    "trickTaking": "/src/assets/images/cover_trick_taking_ocean_1795545328976.jpg",
    "coop": "/src/assets/images/cover_coop_observatory_1795545329218.jpg",
    "deckbuilding": "/src/assets/images/cover_deckbuilding_botanical_1795545329097.jpg",
    "rollWrite": "/src/assets/images/cover_rollwrite_architect_1795545328687.jpg",
    "strategy": "/src/assets/images/cover_strategy_railways_1795545328975.jpg",
}


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFD", text or "")
    return "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")


def normalize_key(text: str) -> str:
    cleaned = strip_accents(text).lower()
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def normalize_title_strict(title: str) -> str:
    """Normalisation stricte d'un titre pour exclusion des jeux déjà possédés."""
    s = strip_accents(title or "").lower()
    s = re.sub(r"\((vf|fr|french|edition francaise|jeu de societe|extension|occasion|boite abimee)\)", " ", s)
    s = re.sub(r"\b(vf|fr|edition francaise|version francaise|jeu rescape|boite abimee|destockage)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def make_stable_id(prefix: str, title: str, shop: str = "") -> str:
    key = f"{prefix}:{normalize_key(title)}:{shop.lower().strip()}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{digest}"


def parse_price_eur(raw: str | None) -> float | None:
    if not raw:
        return None
    cleaned = raw.replace("\xa0", "").replace("\u202f", "").replace(" ", "").replace(",", ".")
    match = re.search(r"(\d+(?:\.\d{1,2})?)", cleaned)
    if not match:
        return None
    try:
        val = float(match.group(1))
    except ValueError:
        return None
    return round(val, 2) if 0.5 < val < 500 else None


def extract_ean_from_text(text: str | None) -> str:
    if not text:
        return ""
    match = re.search(r"(?<!\d)(\d{13})(?!\d)", text)
    return match.group(1) if match else ""


def validate_safe_http_url(raw_url: str, fallback: str = "https://www.myludo.fr") -> str:
    try:
        parsed = urlparse(raw_url.strip())
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return parsed.geturl()
    except Exception:
        pass
    return fallback


def is_bot_challenge(html: str, status_code: int) -> bool:
    """Détecte proprement une page anti-bot/Cloudflare pour la contourner sans jamais forcer."""
    if status_code in (403, 429, 503):
        return True
    sample = (html or "")[:6000].lower()
    markers = (
        "just a moment...",
        "checking your browser",
        "cf-browser-verification",
        "challenge-platform",
        "turnstile",
        "verify you are human",
        "datadome",
        "captcha",
    )
    return any(m in sample for m in markers)


def pick_fallback_cover(mechanics: list[str] | None = None, title: str = "") -> str:
    joined = " ".join([*(mechanics or []), title]).lower()
    if re.search(r"déduction|deduction|logique|enquête|enquete|code|crypt|turing|alchim|exit|key", joined):
        return LOCAL_COVER_POOL["deduction"]
    if re.search(r"pli|trick|carte|scout|crew|océan|abyss|sea salt", joined):
        return LOCAL_COVER_POOL["trickTaking"]
    if re.search(r"coop|communication|sky|hanabi|observatoire|mission|bomb|pandem", joined):
        return LOCAL_COVER_POOL["coop"]
    if re.search(r"deck|bag-building|botan|forêt|nature|jardin|verdant|dune|clank|dragon|wyrm", joined):
        return LOCAL_COVER_POOL["deckbuilding"]
    if re.search(r"roll|flip|write|cocher|dés|architect|cité|cartograph", joined):
        return LOCAL_COVER_POOL["rollWrite"]
    return LOCAL_COVER_POOL["strategy"]


def infer_mechanics_from_text(title: str, text: str = "") -> list[str]:
    corpus = f"{title} {text}".lower()
    rules: list[tuple[str, str]] = [
        (r"déduction|deduction|logique|enquête|enquete|mystère|suspect|indice|exit|escape", "Déduction"),
        (r"\bplis?\b|trick[- ]taking|atout", "Plis"),
        (r"coopératif|cooperatif|\bcoop\b|ensemble|équipe", "Coopération"),
        (r"communication limitée|sans parler|silencieux", "Communication limitée"),
        (r"deck[\s-]?building|construction de deck", "Deck-building"),
        (r"roll\s*&\s*write|flip\s*&\s*write|cocher|feuille", "Roll & Write"),
        (r"placement d['’]?ouvriers|worker placement", "Placement d'ouvriers"),
        (r"placement de tuiles|tuiles|polyomino", "Placement de tuiles"),
        (r"placement de dés|lancer de dés|\bdés\b", "Placement de dés"),
        (r"\bdraft\b", "Draft"),
        (r"construction de tableau|tableau|combo|synergie|moteur", "Construction de tableau"),
        (r"stop ou encore|push your luck|prise de risque", "Stop ou encore"),
        (r"gestion de main|cartes en main", "Gestion de main"),
        (r"gestion de ressources|ressources|économie", "Gestion de ressources"),
        (r"collection|familles|sets?", "Collection"),
        (r"affrontement|duel|combat|escarmouche", "Affrontement"),
        (r"exploration|donjon|aventure|campagne", "Exploration"),
        (r"bluff|enchères|négociation", "Bluff & Enchères"),
    ]
    hits: list[str] = []
    for pattern, label in rules:
        if re.search(pattern, corpus) and label not in hits:
            hits.append(label)
    return hits[:4] if hits else ["Stratégie", "Gestion de main"]


def clean_html_summary(raw_html: str | None, max_chars: int = 290) -> str:
    if not raw_html:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw_html)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    # Coupe proprement à la fin d'une phrase si possible
    cut = text[:max_chars]
    last_dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if last_dot > 120:
        return cut[: last_dot + 1].strip()
    return cut.rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def create_http_client(timeout_seconds: float = 12.0, user_agent: str | None = None) -> httpx.AsyncClient:
    headers = {
        "User-Agent": user_agent or DEFAULT_BROWSER_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5",
    }
    return httpx.AsyncClient(headers=headers, timeout=timeout_seconds, follow_redirects=True)


SHOP_FREE_SHIPPING_EUR: dict[str, int] = {
    "philibert": 60,
    "ludum": 60,
    "play in": 35,
    "playin": 35,
    "parkage": 60,
    "esprit jeu": 59,
    "agorajeux": 60,
    "bcd jeux": 60,
    "ultrajeux": 60,
    "le passe temps": 60,
    "ludocortex": 60,
    "l'oeuf cube": 60,
    "oeuf cube": 60,
    "golden meeple": 60,
    "mille et un jeux": 60,
}


def get_free_shipping_eur(shop_name: str) -> int | None:
    low = (shop_name or "").lower()
    for key, threshold in SHOP_FREE_SHIPPING_EUR.items():
        if key in low:
            return threshold
    return None


def is_english_vo_title(title: str, language_hint: str = "") -> bool:
    """Détecte les versions anglaises / VO pour les exclure quand french_only est activé."""
    lang = (language_hint or "").strip().lower()
    if lang:
        if any(k in lang for k in ("anglais", "english", "vo", "allemand", "german", "espagnol", "spanish")):
            if "français" not in lang and "francais" not in lang and "french" not in lang and "multilingue" not in lang:
                return True
        if "français" in lang or "francais" in lang or "french" in lang:
            return False

    t = title or ""
    if re.search(
        r"(\(|\[|\s-\s|\b)(vo|en|eng|english|anglais|version anglaise|english edition|uk edition|us edition)(\)|\]|\b)",
        t,
        flags=re.IGNORECASE,
    ):
        if not re.search(r"\b(vf|fr|français|francais|édition française)\b", t, flags=re.IGNORECASE):
            return True
    return False


def is_accessory_title(title: str) -> bool:
    """Exclut les accessoires non-jeux (pièces métal, sleeves, inserts, playmats, dés seuls...)."""
    low = (title or "").lower()
    patterns = (
        r"\bmetal coins?\b",
        r"\bpièces?\s+(en\s+)?métal\b",
        r"\bsleeves?\b",
        r"\bprotège[- ]cartes?\b",
        r"\bplaymat\b",
        r"\btapis de jeu\b",
        r"\binsert\b",
        r"\borganizer\b",
        r"\borganiseur\b",
        r"\bcard sleeves?\b",
        r"\bdeck box\b",
        r"\bupgrade pack\b",
        r"\bdeluxe tokens?\b",
        r"\bboîte de rangement\b",
        r"\bset de dés\b",
    )
    return any(re.search(p, low) for p in patterns)

