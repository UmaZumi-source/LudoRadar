"""Scrapers modulaires des promotions et bons plans de jeux de société en France."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup

from backend.scrapers.common import (
    clean_html_summary,
    create_http_client,
    extract_ean_from_text,
    infer_mechanics_from_text,
    is_bot_challenge,
    make_stable_id,
    parse_price_eur,
    pick_fallback_cover,
    validate_safe_http_url,
)

logger = logging.getLogger("ludoradar.scrapers.deals")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_int_range(raw: str, default_min: int, default_max: int) -> tuple[int, int]:
    nums = [int(n) for n in re.findall(r"\d+", raw or "")]
    if not nums:
        return default_min, default_max
    if len(nums) == 1:
        return nums[0], nums[0]
    return min(nums[0], nums[1]), max(nums[0], nums[1])


class BaseDealScraper:
    source_key: str = "base"
    shop_label: str = "Boutique"

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        raise NotImplementedError


class MeepleMalinScraper(BaseDealScraper):
    """Agrégateur français quotidien (Philibert, Ludum, Esprit Jeu, Play In...) avec notes BGG & résumés VF."""

    source_key = "meeple_malin"
    shop_label = "Meeple Malin"
    BASE_URL = "https://meeplemalin.fr/"

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            async with create_http_client(timeout_seconds) as client:
                resp = await client.get(self.BASE_URL)
                if is_bot_challenge(resp.text, resp.status_code):
                    return [], {
                        "source": self.shop_label,
                        "category": "deals",
                        "status": "fallback",
                        "itemsFound": 0,
                        "durationMs": int((time.monotonic() - t0) * 1000),
                        "message": "Accès temporairement protégé — cache conservé",
                    }
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code}")

                soup = BeautifulSoup(resp.text, "lxml")
                cards = soup.select("article.game-card")

                for card in cards[:45]:
                    title_el = card.select_one(".game-card-title a")
                    if not title_el:
                        continue
                    title = title_el.get_text(" ", strip=True)
                    if not title:
                        continue

                    promo_price = parse_price_eur(
                        card.get("data-price") or (card.select_one(".offer-price").get_text() if card.select_one(".offer-price") else "")
                    )
                    before_el = card.select_one(".offer-before s, .offer-before")
                    original_price = parse_price_eur(before_el.get_text() if before_el else "")
                    discount_attr = card.get("data-discount")
                    discount_pct = int(discount_attr) if discount_attr and str(discount_attr).isdigit() else None

                    if not promo_price:
                        continue
                    if not original_price and discount_pct and 0 < discount_pct < 95:
                        original_price = round(promo_price / (1 - discount_pct / 100.0), 2)
                    if not original_price or original_price <= promo_price:
                        continue
                    if discount_pct is None:
                        discount_pct = max(1, round(((original_price - promo_price) / original_price) * 100))

                    merchant_el = card.select_one(".offer-merchant")
                    merchant = merchant_el.get_text(" ", strip=True) if merchant_el else (card.get("data-merchant") or "Meeple Malin").title()

                    offer_link_el = card.select_one("a.offer-link[href]")
                    raw_href = offer_link_el.get("href") if offer_link_el else title_el.get("href", self.BASE_URL)
                    offer_url = validate_safe_http_url(urljoin(self.BASE_URL, str(raw_href)), self.BASE_URL)
                    ean = extract_ean_from_text(offer_url)

                    # Image haute qualité
                    img_el = card.select_one(".game-card-photo img")
                    cover_src = ""
                    if img_el:
                        srcset = str(img_el.get("srcset") or "")
                        jpg_480 = re.search(r"([^\s,]+\.jpg)\s+480w", srcset)
                        raw_img = jpg_480.group(1) if jpg_480 else str(img_el.get("src") or "")
                        if raw_img:
                            cover_src = urljoin(self.BASE_URL, raw_img)

                    # Faits structurés (<dl class="game-card-facts">)
                    facts: dict[str, str] = {}
                    for div in card.select(".game-card-facts > div"):
                        dt = div.select_one("dt")
                        dd = div.select_one("dd")
                        if dt and dd:
                            facts[dt.get_text(" ", strip=True).lower()] = dd.get_text(" ", strip=True)

                    publisher = facts.get("éditeur", "").strip()
                    players_raw = facts.get("joueurs", "")
                    duration_raw = facts.get("durée", "")
                    age_raw = facts.get("âge", "")

                    p_min = int(card.get("data-players-min") or 0) or _parse_int_range(players_raw, 2, 4)[0]
                    p_max = int(card.get("data-players-max") or 0) or _parse_int_range(players_raw, 2, 4)[1]
                    d_min, d_max = _parse_int_range(duration_raw, 30, 60)
                    age_match = re.search(r"\d+", age_raw)
                    age_label = f"{age_match.group(0)}+" if age_match else "10+"

                    bgg_rating_raw = card.get("data-rating")
                    bgg_rating = float(bgg_rating_raw) if bgg_rating_raw else None
                    bgg_link = card.select_one('a[href*="boardgamegeek.com/boardgame/"]')
                    bgg_id = None
                    if bgg_link:
                        m_bgg = re.search(r"/boardgame/(\d+)", str(bgg_link.get("href") or ""))
                        if m_bgg:
                            bgg_id = int(m_bgg.group(1))

                    desc_el = card.select_one(".game-card-description")
                    summary_fr = clean_html_summary(desc_el.get_text(" ", strip=True) if desc_el else "", 290)
                    mechanics = infer_mechanics_from_text(title, summary_fr)

                    # Autres boutiques listées sur Meeple Malin
                    other_offers: list[dict[str, Any]] = []
                    for oa in card.select(".offer-others li a[href]")[:4]:
                        o_shop = str(oa.get("data-boutique") or "").strip()
                        o_price = parse_price_eur(oa.get_text(" ", strip=True))
                        o_url = validate_safe_http_url(urljoin(self.BASE_URL, str(oa.get("href") or "")), self.BASE_URL)
                        if o_shop and o_price:
                            other_offers.append({"shop": o_shop, "price": o_price, "url": o_url})

                    items.append(
                        {
                            "id": make_stable_id("mm", title, merchant),
                            "title": title,
                            "ean": ean,
                            "shop": merchant,
                            "promoPrice": promo_price,
                            "originalPrice": original_price,
                            "discountPercent": discount_pct,
                            "condition": "neuf",
                            "inStock": True,
                            "url": offer_url,
                            "source": self.source_key,
                            "scrapedAt": _utc_now(),
                            "specs": {
                                "playersLabel": f"{p_min} – {p_max} joueurs" if p_min != p_max else f"{p_min} joueurs",
                                "minPlayers": p_min,
                                "maxPlayers": p_max,
                                "durationLabel": f"{d_min} – {d_max} min" if d_min != d_max else f"{d_min} min",
                                "minDuration": d_min,
                                "maxDuration": d_max,
                                "ageLabel": age_label,
                                "mechanics": mechanics,
                                "themes": [],
                                "authors": [],
                                "publishers": [publisher] if publisher else [],
                                "summaryFr": summary_fr,
                                "coverUrl": cover_src or pick_fallback_cover(mechanics, title),
                                "fallbackCoverUrl": pick_fallback_cover(mechanics, title),
                                "bggId": bgg_id,
                                "bggRating": round(bgg_rating, 1) if bgg_rating else None,
                                "ean": ean,
                                "otherOffers": other_offers,
                                "language": "fr",
                            },
                        }
                    )

            return items, {
                "source": self.shop_label,
                "category": "deals",
                "status": "ok" if items else "partial",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"{len(items)} promotions extraites en direct (avec notes BGG & résumés VF)",
            }
        except Exception as exc:
            logger.warning("Meeple Malin erreur : %s", exc)
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "error",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"Erreur réseau Meeple Malin : {exc}",
            }


class KnapixScraper(BaseDealScraper):
    """Agrégateur Knapix (/baisses-de-prix) couvrant Philibert, Esprit Jeu, Ludum, Play In, AgoraJeux, Parkage..."""

    source_key = "knapix"
    shop_label = "Knapix"
    URL = "https://www.knapix.com/baisses-de-prix"

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            async with create_http_client(timeout_seconds) as client:
                resp = await client.get(self.URL)
                if is_bot_challenge(resp.text, resp.status_code):
                    return [], {
                        "source": self.shop_label,
                        "category": "deals",
                        "status": "fallback",
                        "itemsFound": 0,
                        "durationMs": int((time.monotonic() - t0) * 1000),
                        "message": "Accès Knapix protégé — cache conservé",
                    }
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code}")

                soup = BeautifulSoup(resp.text, "lxml")
                for card in soup.select("a.mam")[:40]:
                    title_el = card.select_one(".header-jeu h3, h3")
                    price_el = card.select_one(".prix-jeu")
                    shop_el = card.select_one(".boutique-jeu")
                    pct_el = card.select_one(".pourcentage")
                    img_el = card.select_one(".image-jeu img, img")

                    if not (title_el and price_el):
                        continue

                    title = title_el.get_text(" ", strip=True)
                    promo_price = parse_price_eur(price_el.get_text(" ", strip=True))
                    if not title or not promo_price:
                        continue

                    pct_match = re.search(r"(\d+)\s*%", pct_el.get_text() if pct_el else "")
                    discount_pct = int(pct_match.group(1)) if pct_match else 20
                    if discount_pct <= 0 or discount_pct >= 95:
                        continue

                    original_price = round(promo_price / (1.0 - discount_pct / 100.0), 2)
                    shop_raw = shop_el.get_text(" ", strip=True) if shop_el else "Partenaire Knapix"
                    shop = re.sub(r"^Chez\s+", "", shop_raw, flags=re.IGNORECASE).strip() or "Partenaire Knapix"
                    href = validate_safe_http_url(urljoin("https://www.knapix.com", str(card.get("href") or "")), self.URL)
                    cover_url = str(img_el.get("src") or "") if img_el else ""
                    if cover_url and not cover_url.startswith("http"):
                        cover_url = urljoin("https://www.knapix.com", cover_url)

                    items.append(
                        {
                            "id": make_stable_id("knapix", title, shop),
                            "title": title,
                            "ean": "",
                            "shop": shop,
                            "promoPrice": promo_price,
                            "originalPrice": original_price,
                            "discountPercent": discount_pct,
                            "condition": "neuf",
                            "inStock": True,
                            "url": href,
                            "source": self.source_key,
                            "scrapedAt": _utc_now(),
                            "specs": {
                                "coverUrl": cover_url or pick_fallback_cover([], title),
                                "fallbackCoverUrl": pick_fallback_cover([], title),
                            },
                        }
                    )

            return items, {
                "source": self.shop_label,
                "category": "deals",
                "status": "ok" if items else "partial",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"{len(items)} baisses de prix extraites sur knapix.com/baisses-de-prix",
            }
        except Exception as exc:
            logger.warning("Knapix erreur : %s", exc)
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "error",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"Erreur Knapix : {exc}",
            }


class LudumPromoScraper(BaseDealScraper):
    """Scraper dédié aux promotions Ludum (ludum.fr/35-promotions)."""

    source_key = "ludum"
    shop_label = "Ludum"
    URL = "https://www.ludum.fr/35-promotions"

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            async with create_http_client(timeout_seconds) as client:
                resp = await client.get(self.URL)
                if is_bot_challenge(resp.text, resp.status_code):
                    return [], {
                        "source": self.shop_label,
                        "category": "deals",
                        "status": "fallback",
                        "itemsFound": 0,
                        "durationMs": int((time.monotonic() - t0) * 1000),
                        "message": "Page promotions Ludum protégée — cache conservé",
                    }
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code}")

                soup = BeautifulSoup(resp.text, "lxml")
                for card in soup.select("article.product-miniature")[:24]:
                    link_el = card.select_one(".product-title a[href]")
                    if not link_el:
                        continue
                    title = link_el.get_text(" ", strip=True)
                    url = validate_safe_http_url(urljoin(self.URL, str(link_el.get("href") or "")), self.URL)

                    # Exclure les ruptures explicites
                    oos = card.select_one(".out-of-stock, .product-unavailable, .rupture")
                    if oos:
                        continue

                    reg_el = card.select_one(".regular-price")
                    price_el = card.select_one(".price")
                    ludo_el = card.select_one(".miniludoreduc")

                    base_price = parse_price_eur(price_el.get("content") or (price_el.get_text() if price_el else ""))
                    reg_price = parse_price_eur(reg_el.get_text() if reg_el else "")
                    ludo_price = parse_price_eur(ludo_el.get_text() if ludo_el else "")

                    if reg_price and base_price and reg_price > base_price:
                        promo_price, original_price = base_price, reg_price
                    elif base_price and ludo_price and base_price > ludo_price:
                        promo_price, original_price = ludo_price, base_price
                    else:
                        continue

                    discount_pct = max(1, round(((original_price - promo_price) / original_price) * 100))
                    img_el = card.select_one("img")
                    cover = ""
                    if img_el:
                        cover = str(
                            img_el.get("data-image-large-src")
                            or img_el.get("data-image-home-src")
                            or img_el.get("src")
                            or ""
                        )

                    items.append(
                        {
                            "id": make_stable_id("ludum", title, self.shop_label),
                            "title": title,
                            "ean": extract_ean_from_text(url + " " + cover),
                            "shop": self.shop_label,
                            "promoPrice": promo_price,
                            "originalPrice": original_price,
                            "discountPercent": discount_pct,
                            "condition": "neuf",
                            "inStock": True,
                            "url": url,
                            "source": self.source_key,
                            "scrapedAt": _utc_now(),
                            "specs": {
                                "coverUrl": cover if cover.startswith("http") else pick_fallback_cover([], title),
                                "fallbackCoverUrl": pick_fallback_cover([], title),
                            },
                        }
                    )

            return items, {
                "source": f"{self.shop_label} (Promos)",
                "category": "deals",
                "status": "ok" if items else "partial",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"{len(items)} offres promotionnelles extraites sur ludum.fr",
            }
        except Exception as exc:
            logger.warning("Ludum promos erreur : %s", exc)
            return [], {
                "source": f"{self.shop_label} (Promos)",
                "category": "deals",
                "status": "error",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"Erreur Ludum : {exc}",
            }


class PrestaShopPromoScraper(BaseDealScraper):
    """Module dédié pour boutiques spécialisées (Le Passe Temps, Ludocortex, Esprit Jeu, BCD Jeux...)."""

    def __init__(
        self,
        source_key: str,
        shop_label: str,
        promo_url: str,
        rss_candidates: list[str] | None = None,
    ) -> None:
        self.source_key = source_key
        self.shop_label = shop_label
        self.promo_url = promo_url
        self.rss_candidates = rss_candidates or []

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        import feedparser
        from backend.smart_fetcher import fetch_with_fallbacks

        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            result = await fetch_with_fallbacks(
                self.promo_url,
                rss_candidates=self.rss_candidates,
                min_delay=max(1.2, delay_seconds),
                max_delay=max(2.8, delay_seconds + 1.5),
            )
            if not result.ok:
                return [], {
                    "source": self.shop_label,
                    "category": "deals",
                    "status": "fallback",
                    "itemsFound": 0,
                    "durationMs": int((time.monotonic() - t0) * 1000),
                    "message": result.error or f"Accès bloqué ({result.method_used}) — couvert via agrégateurs",
                }

            if result.method_used == "rss_feed":
                feed = feedparser.parse(result.content)
                for entry in getattr(feed, "entries", [])[:20]:
                    title = str(entry.get("title") or "").strip()
                    summary = str(entry.get("summary") or entry.get("description") or "")
                    prices = [
                        p
                        for p in (parse_price_eur(m.group(0)) for m in re.finditer(r"\d+[.,]\d{2}\s*€?", summary))
                        if p
                    ]
                    if not title or len(prices) < 2:
                        continue
                    promo_price, original_price = min(prices), max(prices)
                    if original_price <= promo_price:
                        continue
                    discount_pct = max(1, round(((original_price - promo_price) / original_price) * 100))
                    href = validate_safe_http_url(str(entry.get("link") or self.promo_url), self.promo_url)
                    items.append(
                        {
                            "id": make_stable_id(self.source_key, title, self.shop_label),
                            "title": title,
                            "ean": extract_ean_from_text(href + " " + summary),
                            "shop": self.shop_label,
                            "promoPrice": promo_price,
                            "originalPrice": original_price,
                            "discountPercent": discount_pct,
                            "condition": "neuf",
                            "inStock": True,
                            "url": href,
                            "source": self.source_key,
                            "scrapedAt": _utc_now(),
                            "specs": {
                                "coverUrl": pick_fallback_cover([], title),
                                "fallbackCoverUrl": pick_fallback_cover([], title),
                            },
                        }
                    )
            else:
                if len(result.content) < 1000:
                    return [], {
                        "source": self.shop_label,
                        "category": "deals",
                        "status": "fallback",
                        "itemsFound": 0,
                        "durationMs": int((time.monotonic() - t0) * 1000),
                        "message": f"Contenu insuffisant via {result.method_used} — couvert via agrégateurs",
                    }

                soup = BeautifulSoup(result.content, "lxml")
                cards = soup.select("article.product-miniature, .product-container, .product-item, .product-card")[:20]
                for card in cards:
                    title_el = card.select_one("h2 a, h3 a, .product-title a, .product-card__title")
                    promo_el = card.select_one(".price, .product-price")
                    old_el = card.select_one(".regular-price, .old-price, del, s")
                    if not (title_el and promo_el and old_el):
                        continue
                    title = title_el.get_text(" ", strip=True)
                    promo_price = parse_price_eur(promo_el.get_text())
                    original_price = parse_price_eur(old_el.get_text())
                    if not title or not promo_price or not original_price or original_price <= promo_price:
                        continue
                    discount_pct = max(1, round(((original_price - promo_price) / original_price) * 100))
                    href = validate_safe_http_url(urljoin(self.promo_url, str(title_el.get("href") or "")), self.promo_url)
                    img_el = card.select_one("img")
                    cover = str((img_el.get("data-src") or img_el.get("src") or "") if img_el else "")
                    if cover and not cover.startswith("http"):
                        cover = urljoin(self.promo_url, cover)

                    items.append(
                        {
                            "id": make_stable_id(self.source_key, title, self.shop_label),
                            "title": title,
                            "ean": extract_ean_from_text(href + " " + cover),
                            "shop": self.shop_label,
                            "promoPrice": promo_price,
                            "originalPrice": original_price,
                            "discountPercent": discount_pct,
                            "condition": "neuf",
                            "inStock": True,
                            "url": href,
                            "source": self.source_key,
                            "scrapedAt": _utc_now(),
                            "specs": {
                                "coverUrl": cover if cover.startswith("http") else pick_fallback_cover([], title),
                                "fallbackCoverUrl": pick_fallback_cover([], title),
                            },
                        }
                    )

            return items, {
                "source": self.shop_label,
                "category": "deals",
                "status": "ok" if items else "fallback",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": (
                    f"{len(items)} promotions extraites sur {self.shop_label} ({result.method_used})"
                    if items
                    else f"Aucune promo directe détectée ({result.method_used}) — suivi assuré via Knapix / Meeple Malin"
                ),
            }
        except Exception as exc:
            logger.debug("Boutique %s ignorée : %s", self.shop_label, exc)
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "fallback",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"Indisponible temporairement ({exc})",
            }


class OkkazeoScraper(BaseDealScraper):
    """Surveillance occasion Okkazéo ciblée sur la Wishlist (respecte strictement les protections anti-bot)."""

    source_key = "okkazeo"
    shop_label = "Okkazéo (Occasion)"

    def __init__(self, rss_candidates: list[str] | None = None) -> None:
        self.rss_candidates = rss_candidates or []

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.5,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        from backend.smart_fetcher import fetch_with_fallbacks

        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        titles = (wishlist_titles or [])[:5]
        if not titles:
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "ok",
                "itemsFound": 0,
                "durationMs": 0,
                "message": "Aucun titre en wishlist à surveiller sur Okkazéo",
            }

        last_method = "http_standard"
        try:
            for idx, title in enumerate(titles):
                url = f"https://www.okkazeo.com/jeux/recherche?recherche={quote_plus(title)}"
                result = await fetch_with_fallbacks(
                    url,
                    rss_candidates=self.rss_candidates if idx == 0 else None,
                    min_delay=max(1.5, delay_seconds),
                    max_delay=max(3.0, delay_seconds + 1.5),
                )
                last_method = result.method_used
                if not result.ok:
                    return items, {
                        "source": self.shop_label,
                        "category": "deals",
                        "status": "fallback",
                        "itemsFound": len(items),
                        "durationMs": int((time.monotonic() - t0) * 1000),
                        "message": result.error
                        or "Okkazéo protégé par anti-bot (non contourné conformément à la politesse scraping)",
                    }
                soup = BeautifulSoup(result.content, "lxml")
                annonce = soup.select_one(".annonce, .offer-item, tr.annonce")
                if not annonce:
                    continue
                price = parse_price_eur(annonce.get_text(" ", strip=True))
                if not price:
                    continue
                link_el = annonce.select_one("a[href]")
                offer_url = validate_safe_http_url(
                    urljoin("https://www.okkazeo.com", str(link_el.get("href"))) if link_el else url,
                    url,
                )
                ref_price = round(price * 1.35, 2)
                items.append(
                    {
                        "id": make_stable_id("okkazeo", title, self.shop_label),
                        "title": title,
                        "ean": "",
                        "shop": self.shop_label,
                        "promoPrice": price,
                        "originalPrice": ref_price,
                        "discountPercent": round(((ref_price - price) / ref_price) * 100),
                        "condition": "occasion",
                        "inStock": True,
                        "url": offer_url,
                        "source": self.source_key,
                        "scrapedAt": _utc_now(),
                        "specs": {
                            "coverUrl": pick_fallback_cover([], title),
                            "fallbackCoverUrl": pick_fallback_cover([], title),
                        },
                    }
                )

            return items, {
                "source": self.shop_label,
                "category": "deals",
                "status": "ok" if items else "partial",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"{len(items)} annonce(s) d'occasion repérée(s) sur votre wishlist ({last_method})",
            }
        except Exception as exc:
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "fallback",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"Okkazéo temporairement indisponible ({exc})",
            }


DEDICATED_SHOP_PROMOS: list[tuple[str, str, str]] = [
    ("le_passe_temps", "Le Passe Temps", "https://www.lepassetemps.com/promotions"),
    ("ludocortex", "Ludocortex", "https://www.ludocortex.fr/fr/promotions"),
    ("esprit_jeu", "Esprit Jeu", "https://www.espritjeu.com/promotions.html"),
    ("bcd_jeux", "BCD Jeux", "https://www.bcd-jeux.fr/promotions"),
]
