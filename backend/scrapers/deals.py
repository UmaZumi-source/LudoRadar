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

    def __init__(self, rss_feeds: list[str] | None = None) -> None:
        self.rss_feeds = rss_feeds or []

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        from backend.smart_fetcher import fetch_with_fallbacks

        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            result = await fetch_with_fallbacks(
                self.BASE_URL,
                rss_candidates=self.rss_feeds,
                min_delay=0.6,
                max_delay=max(1.4, delay_seconds),
            )
            if not result.ok:
                return [], {
                    "source": self.shop_label,
                    "category": "deals",
                    "status": "fallback",
                    "itemsFound": 0,
                    "durationMs": int((time.monotonic() - t0) * 1000),
                    "message": f"[{result.method_used}] {result.error or 'Accès temporairement protégé — cache conservé'}",
                }

            soup = BeautifulSoup(result.content, "lxml")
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
                "message": f"[{result.method_used}] {len(items)} promotions extraites en direct (notes BGG & résumés VF)",
            }
        except Exception as exc:
            logger.warning("Meeple Malin erreur : %s", exc)
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "error",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Erreur réseau Meeple Malin : {exc}",
            }


class KnapixScraper(BaseDealScraper):
    """Agrégateur Knapix (/baisses-de-prix) couvrant Philibert, Esprit Jeu, Ludum, Play In, AgoraJeux, Parkage..."""

    source_key = "knapix"
    shop_label = "Knapix"
    URL = "https://www.knapix.com/baisses-de-prix"

    def __init__(self, rss_feeds: list[str] | None = None) -> None:
        self.rss_feeds = rss_feeds or []

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        from backend.smart_fetcher import fetch_with_fallbacks

        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            result = await fetch_with_fallbacks(
                self.URL,
                rss_candidates=self.rss_feeds,
                min_delay=0.6,
                max_delay=max(1.4, delay_seconds),
            )
            if not result.ok:
                return [], {
                    "source": self.shop_label,
                    "category": "deals",
                    "status": "fallback",
                    "itemsFound": 0,
                    "durationMs": int((time.monotonic() - t0) * 1000),
                    "message": f"[{result.method_used}] {result.error or 'Accès Knapix protégé — cache conservé'}",
                }

            soup = BeautifulSoup(result.content, "lxml")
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
                "message": f"[{result.method_used}] {len(items)} baisses de prix extraites sur knapix.com",
            }
        except Exception as exc:
            logger.warning("Knapix erreur : %s", exc)
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "error",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Erreur Knapix : {exc}",
            }


class LudumPromoScraper(BaseDealScraper):
    """Scraper dédié aux promotions Ludum (ludum.fr/35-promotions)."""

    source_key = "ludum"
    shop_label = "Ludum"
    URL = "https://www.ludum.fr/35-promotions"

    def __init__(self, rss_feeds: list[str] | None = None) -> None:
        self.rss_feeds = rss_feeds or []

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        from backend.smart_fetcher import fetch_with_fallbacks

        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            result = await fetch_with_fallbacks(
                self.URL,
                rss_candidates=self.rss_feeds,
                min_delay=0.6,
                max_delay=max(1.4, delay_seconds),
            )
            if not result.ok:
                return [], {
                    "source": f"{self.shop_label} (Promos)",
                    "category": "deals",
                    "status": "fallback",
                    "itemsFound": 0,
                    "durationMs": int((time.monotonic() - t0) * 1000),
                    "message": f"[{result.method_used}] {result.error or 'Page promotions Ludum protégée'}",
                }

            soup = BeautifulSoup(result.content, "lxml")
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
                "message": f"[{result.method_used}] {len(items)} offres promotionnelles extraites sur ludum.fr",
            }
        except Exception as exc:
            logger.warning("Ludum promos erreur : %s", exc)
            return [], {
                "source": f"{self.shop_label} (Promos)",
                "category": "deals",
                "status": "error",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Erreur Ludum : {exc}",
            }


class PrestaShopPromoScraper(BaseDealScraper):
    """Module dédié pour boutiques spécialisées (Ludocortex, Esprit Jeu, BCD Jeux...) avec repli PromoJDS."""

    def __init__(
        self,
        source_key: str,
        shop_label: str,
        promo_url: str,
        rss_feeds: list[str] | None = None,
        aggregator_fallback_url: str | None = None,
    ) -> None:
        self.source_key = source_key
        self.shop_label = shop_label
        self.promo_url = promo_url
        self.rss_feeds = rss_feeds or []
        self.aggregator_fallback_url = (aggregator_fallback_url or "").strip() or None

    async def _try_aggregator_fallback(
        self,
        t0: float,
        delay_seconds: float,
        direct_reason: str,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if self.aggregator_fallback_url:
            fb_items, fb_note = await fetch_promojds_shop_fallback(
                self.source_key,
                self.shop_label,
                self.aggregator_fallback_url,
                delay_seconds=delay_seconds,
            )
            if fb_items:
                return fb_items, {
                    "source": self.shop_label,
                    "category": "deals",
                    "status": "ok",
                    "itemsFound": len(fb_items),
                    "durationMs": int((time.monotonic() - t0) * 1000),
                    "message": f"[aggregator_fallback (promojds)] {len(fb_items)} promotions extraites pour {self.shop_label} via PromoJDS",
                }
            direct_reason = f"{direct_reason} ; PromoJDS: {fb_note}"
        return [], {
            "source": self.shop_label,
            "category": "deals",
            "status": "fallback",
            "itemsFound": 0,
            "durationMs": int((time.monotonic() - t0) * 1000),
            "message": direct_reason,
        }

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
                rss_candidates=self.rss_feeds,
                min_delay=max(1.2, delay_seconds),
                max_delay=max(2.8, delay_seconds + 1.5),
            )
            if not result.ok:
                return await self._try_aggregator_fallback(
                    t0,
                    delay_seconds,
                    f"[{result.method_used}] {result.error or 'Accès bloqué — couvert via agrégateurs'}",
                )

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
                    return await self._try_aggregator_fallback(
                        t0,
                        delay_seconds,
                        f"[{result.method_used}] Contenu insuffisant — couvert via agrégateurs",
                    )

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

            if not items:
                return await self._try_aggregator_fallback(
                    t0,
                    delay_seconds,
                    f"[{result.method_used}] Aucune promo directe détectée — suivi assuré via agrégateurs",
                )

            return items, {
                "source": self.shop_label,
                "category": "deals",
                "status": "ok",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[{result.method_used}] {len(items)} promotions extraites sur {self.shop_label}",
            }
        except Exception as exc:
            logger.debug("Boutique %s ignorée : %s", self.shop_label, exc)
            return await self._try_aggregator_fallback(
                t0,
                delay_seconds,
                f"[blocked] Indisponible temporairement ({exc})",
            )


class OkkazeoScraper(BaseDealScraper):
    """Surveillance occasion Okkazéo ciblée sur la Wishlist (respecte strictement les protections anti-bot)."""

    source_key = "okkazeo"
    shop_label = "Okkazéo (Occasion)"

    def __init__(self, rss_feeds: list[str] | None = None) -> None:
        self.rss_feeds = rss_feeds or []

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
                "message": "[http_standard] Aucun titre en wishlist à surveiller sur Okkazéo",
            }

        last_method = "http_standard"
        try:
            for idx, title in enumerate(titles):
                url = f"https://www.okkazeo.com/jeux/recherche?recherche={quote_plus(title)}"
                result = await fetch_with_fallbacks(
                    url,
                    rss_candidates=self.rss_feeds if idx == 0 else None,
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
                        "message": f"[{result.method_used}] {result.error or 'Okkazéo protégé par anti-bot'}",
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
                "message": f"[{last_method}] {len(items)} annonce(s) d'occasion repérée(s) sur votre wishlist",
            }
        except Exception as exc:
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "fallback",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Okkazéo temporairement indisponible ({exc})",
            }


def _parse_promojds_json_items(
    html: str,
    source_key: str,
    shop_label: str,
    fallback_url: str,
) -> list[dict[str, Any]]:
    """Tente d'extraire des promos structurées si la page PromoJDS embarque __NEXT_DATA__ ou JSON-LD."""
    import json as _json

    soup = BeautifulSoup(html, "lxml")
    items: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    def _walk(obj: Any) -> None:
        if len(items) >= 35:
            return
        if isinstance(obj, list):
            for entry in obj:
                _walk(entry)
            return
        if not isinstance(obj, dict):
            return

        # Détecter un objet promo JSON typique (title/name + price/newPrice + oldPrice/regularPrice)
        raw_title = obj.get("title") or obj.get("name") or obj.get("gameName") or obj.get("productName")
        raw_price = obj.get("price") or obj.get("promoPrice") or obj.get("newPrice") or obj.get("currentPrice")
        raw_old = obj.get("oldPrice") or obj.get("originalPrice") or obj.get("regularPrice") or obj.get("usualPrice")
        if raw_title and raw_price is not None and raw_old is not None and isinstance(raw_title, str):
            promo_price = parse_price_eur(str(raw_price))
            original_price = parse_price_eur(str(raw_old))
            title = raw_title.strip()
            norm = title.lower()
            if title and norm not in seen_titles and promo_price and original_price and original_price > promo_price:
                seen_titles.add(norm)
                discount_pct = max(1, round(((original_price - promo_price) / original_price) * 100))
                raw_url = str(obj.get("url") or obj.get("offerUrl") or obj.get("link") or fallback_url)
                href = validate_safe_http_url(urljoin("https://promojds.fr", raw_url), fallback_url)
                raw_img = str(obj.get("image") or obj.get("imageUrl") or obj.get("cover") or obj.get("thumbnail") or "")
                if raw_img and not raw_img.startswith("http"):
                    raw_img = urljoin("https://promojds.fr", raw_img)
                items.append(
                    {
                        "id": make_stable_id(source_key, title, shop_label),
                        "title": title,
                        "ean": extract_ean_from_text(str(obj.get("ean") or "") + " " + href),
                        "shop": shop_label,
                        "promoPrice": promo_price,
                        "originalPrice": original_price,
                        "discountPercent": discount_pct,
                        "condition": "neuf",
                        "inStock": True,
                        "url": href,
                        "source": source_key,
                        "scrapedAt": _utc_now(),
                        "specs": {
                            "coverUrl": raw_img if raw_img.startswith("http") else pick_fallback_cover([], title),
                            "fallbackCoverUrl": pick_fallback_cover([], title),
                        },
                    }
                )
                return

        for val in obj.values():
            if isinstance(val, (dict, list)):
                _walk(val)

    for script in soup.select("script#__NEXT_DATA__, script[type='application/ld+json']"):
        raw = (script.string or script.get_text() or "").strip()
        if not raw or len(raw) < 20:
            continue
        try:
            _walk(_json.loads(raw))
        except Exception:
            continue
    return items


def parse_promojds_shop_html(
    html: str,
    source_key: str,
    shop_label: str,
    fallback_url: str,
) -> list[dict[str, Any]]:
    """
    Parse une page magasin PromoJDS (`https://promojds.fr/magasin/<slug>`) en attribuant
    strictement `shop: shop_label` (jamais "PromoJDS") et en conservant jaquette et lien produit.
    """
    json_items = _parse_promojds_json_items(html, source_key, shop_label, fallback_url)
    if json_items:
        return json_items

    soup = BeautifulSoup(html, "lxml")
    items: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    seen_containers: set[int] = set()
    candidate_cards: list[tuple[Any, Any | None]] = []

    # Passe 1 : remonter depuis chaque bouton/lien "Voir l'offre" jusqu'à la carte contenant jaquette + titre + prix
    def _is_offer_cta(el: Any) -> bool:
        txt = el.get_text(" ", strip=True).lower().replace("’", "'")
        return "voir l'offre" in txt or "voir l offre" in txt

    for cta in soup.select("a[href], button"):
        if not _is_offer_cta(cta):
            continue
        node = cta.parent
        best_card = None
        for _ in range(9):
            if not node or getattr(node, "name", None) in ("body", "html", "main"):
                break
            ctas_in_node = [x for x in node.select("a[href], button") if _is_offer_cta(x)]
            if len(ctas_in_node) > 1:
                break
            txt = node.get_text(" ", strip=True)
            has_img = bool(node.select_one("img"))
            price_count = len(re.findall(r"\d+(?:[.,]\d{1,2})?\s*€", txt))
            if has_img and price_count >= 1:
                best_card = node
                if price_count >= 2:
                    break
            node = node.parent
        if best_card is not None and id(best_card) not in seen_containers:
            seen_containers.add(id(best_card))
            candidate_cards.append((best_card, cta if cta.name == "a" else cta.find_parent("a", href=True)))

    # Passe 2 : repli via les images PromoJDS ("promotions jeux de société pour ...")
    if not candidate_cards:
        for img in soup.select("img[alt]"):
            alt = str(img.get("alt") or "").lower()
            if "promotion" not in alt and "files.promojds.fr" not in str(img.get("src") or ""):
                continue
            node = img.parent
            best_card = None
            for _ in range(7):
                if not node or getattr(node, "name", None) in ("body", "html", "main"):
                    break
                if len(node.select("img")) > 3:
                    break
                txt = node.get_text(" ", strip=True)
                if len(re.findall(r"\d+(?:[.,]\d{1,2})?\s*€", txt)) >= 2:
                    best_card = node
                    break
                node = node.parent
            if best_card is not None and id(best_card) not in seen_containers:
                seen_containers.add(id(best_card))
                candidate_cards.append((best_card, None))

    for card, offer_anchor in candidate_cards[:60]:
        if len(items) >= 35:
            break

        # Exclure les tags explicites Accessoire / JCC de PromoJDS
        badge_tokens = {
            el.get_text(" ", strip=True).lower()
            for el in card.select("span, div, p, li")
            if len(el.get_text(" ", strip=True)) <= 16
        }
        if "accessoire" in badge_tokens or "jcc" in badge_tokens:
            continue

        # Extraction du titre
        title = ""
        title_el = card.select_one("h2, h3, h4, [class*='title'], [class*='name']")
        if title_el:
            title = title_el.get_text(" ", strip=True)

        if not title:
            for a in card.select("a[href]"):
                t_cand = a.get_text(" ", strip=True)
                low_t = t_cand.lower().replace("’", "'")
                if t_cand and len(t_cand) >= 2 and "voir l'offre" not in low_t and "€" not in t_cand:
                    title = t_cand
                    break

        img_el = card.select_one("img")
        if not title and img_el:
            alt = str(img_el.get("alt") or "").strip()
            alt = re.sub(r"^promotions?\s+jeux?\s+de\s+soci[eé]t[eé]\s+pour\s+", "", alt, flags=re.IGNORECASE).strip()
            if alt:
                title = alt.title() if alt.islower() else alt

        if not title or len(title) < 2:
            continue
        norm_title = title.lower()
        if norm_title in seen_titles:
            continue

        # Extraction prix promo, prix initial & pourcentage de remise (supporte − Unicode et -)
        card_text = card.get_text(" ", strip=True)
        prices = sorted(
            {
                p
                for p in (
                    parse_price_eur(m.group(0))
                    for m in re.finditer(r"\d+(?:[.,]\d{1,2})?\s*€", card_text)
                )
                if p
            }
        )
        promo_price: float | None = None
        original_price: float | None = None
        discount_pct: int | None = None

        if len(prices) >= 2:
            promo_price, original_price = prices[0], prices[-1]
            discount_pct = max(1, round(((original_price - promo_price) / original_price) * 100))
        elif len(prices) == 1:
            promo_price = prices[0]
            pct_m = re.search(r"[-−]\s*(\d{1,2})\s*%", card_text)
            if pct_m:
                pct_val = int(pct_m.group(1))
                if 5 <= pct_val <= 90:
                    discount_pct = pct_val
                    original_price = round(promo_price / (1.0 - pct_val / 100.0), 2)

        if not (promo_price and original_price and discount_pct and original_price > promo_price):
            continue

        # Lien vers le produit (priorité au bouton "Voir l'offre" ou lien externe boutique)
        raw_href = ""
        if offer_anchor and offer_anchor.get("href"):
            raw_href = str(offer_anchor.get("href")).strip()
        if not raw_href:
            for a in card.select("a[href]"):
                cand_h = str(a.get("href") or "").strip()
                if cand_h and ("http" in cand_h or "/promo" in cand_h or "/jeu" in cand_h):
                    raw_href = cand_h
                    break
        if not raw_href:
            any_a = card.select_one("a[href]")
            if any_a:
                raw_href = str(any_a.get("href") or "").strip()
        href = validate_safe_http_url(urljoin("https://promojds.fr", raw_href) if raw_href else fallback_url, fallback_url)

        # Jaquette (files.promojds.fr ou image du produit)
        cover = ""
        if img_el:
            for attr in ("data-src", "src", "data-original"):
                raw_c = str(img_el.get(attr) or "").strip()
                if raw_c and not raw_c.startswith("data:image"):
                    cover = raw_c if raw_c.startswith("http") else urljoin("https://promojds.fr", raw_c)
                    break

        seen_titles.add(norm_title)
        items.append(
            {
                "id": make_stable_id(source_key, title, shop_label),
                "title": title,
                "ean": extract_ean_from_text(href + " " + cover),
                "shop": shop_label,
                "promoPrice": promo_price,
                "originalPrice": original_price,
                "discountPercent": discount_pct,
                "condition": "neuf",
                "inStock": True,
                "url": href,
                "source": source_key,
                "scrapedAt": _utc_now(),
                "specs": {
                    "coverUrl": cover if cover.startswith("http") else pick_fallback_cover([], title),
                    "fallbackCoverUrl": pick_fallback_cover([], title),
                },
            }
        )

    return items


async def fetch_promojds_shop_fallback(
    source_key: str,
    shop_label: str,
    fallback_url: str,
    delay_seconds: float = 1.0,
) -> tuple[list[dict[str, Any]], str]:
    """Récupère les promotions d'une boutique via sa page publique PromoJDS (HTTP puis rendu JS SPA si nécessaire)."""
    from backend.smart_fetcher import DEFAULT_HEADERS, _is_challenge_page, fetch_with_fallbacks

    res = await fetch_with_fallbacks(
        fallback_url,
        use_playwright_fallback=False,
        min_delay=max(0.8, delay_seconds * 0.6),
        max_delay=max(1.8, delay_seconds + 0.6),
    )
    if not res.ok or len(res.content) < 500:
        return [], f"{res.method_used} (HTTP {res.status_code})"

    items = parse_promojds_shop_html(res.content, source_key, shop_label, fallback_url)
    if items:
        return items, f"{len(items)} offres ({res.method_used})"

    # PromoJDS est une application web rendue côté client (SPA ~55 ko en HTTP brut) :
    # si la page publique répond 200 OK sans blocage, on attend son rendu DOM via Playwright.
    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                locale="fr-FR",
                user_agent=DEFAULT_HEADERS["User-Agent"],
                viewport={"width": 1280, "height": 900},
            )
            try:
                page = await context.new_page()
                await page.goto(fallback_url, wait_until="domcontentloaded", timeout=25000)
                try:
                    await page.wait_for_selector("a:has-text('Voir l')", timeout=9000)
                except Exception:
                    await page.wait_for_timeout(3500)
                rendered_html = await page.content()
            finally:
                await browser.close()

        if rendered_html and not _is_challenge_page(rendered_html):
            items = parse_promojds_shop_html(rendered_html, source_key, shop_label, fallback_url)
            if items:
                return items, f"{len(items)} offres (spa_render)"
            logger.info("PromoJDS SPA %s (%s): 0 offre après rendu (%d o)", shop_label, fallback_url, len(rendered_html))
            return [], f"0 offre après rendu JS ({len(rendered_html)} o)"
    except Exception as exc:
        logger.debug("PromoJDS SPA fallback erreur %s : %s", shop_label, exc)
        return [], f"erreur rendu JS ({exc})"

    return [], f"0 offre détectée ({len(res.content)} o)"


class PromoJdsShopScraper(BaseDealScraper):
    """Scraper de repli basé directement sur une page magasin PromoJDS pour les boutiques sans scraper direct."""

    def __init__(self, source_key: str, shop_label: str, aggregator_fallback_url: str) -> None:
        self.source_key = source_key
        self.shop_label = shop_label
        self.aggregator_fallback_url = aggregator_fallback_url

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        t0 = time.monotonic()
        try:
            items, note = await fetch_promojds_shop_fallback(
                self.source_key,
                self.shop_label,
                self.aggregator_fallback_url,
                delay_seconds=delay_seconds,
            )
            return items, {
                "source": self.shop_label,
                "category": "deals",
                "status": "ok" if items else "fallback",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": (
                    f"[aggregator_fallback (promojds)] {len(items)} promotions extraites pour {self.shop_label} via PromoJDS"
                    if items
                    else f"[aggregator_fallback (promojds)] Aucune promo extraite via PromoJDS ({note})"
                ),
            }
        except Exception as exc:
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "fallback",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Échec PromoJDS pour {self.shop_label} ({exc})",
            }


class LePasseTempsScraper(BaseDealScraper):
    """Scraper dédié à Le Passe Temps (Toulouse — www.le-passe-temps.com) avec repli PromoJDS."""

    source_key = "le_passe_temps"
    shop_label = "Le Passe Temps"
    BASE_URL = "https://www.le-passe-temps.com/"
    CANDIDATE_URLS = (
        "https://www.le-passe-temps.com/promotions",
        "https://www.le-passe-temps.com/480-nos-bonnes-affaires",
    )

    def __init__(
        self,
        rss_feeds: list[str] | None = None,
        aggregator_fallback_url: str | None = None,
    ) -> None:
        self.rss_feeds = rss_feeds or []
        self.aggregator_fallback_url = (aggregator_fallback_url or "").strip() or None

    @staticmethod
    def _extract_cover(card: Any, page_url: str) -> str:
        img_el = card.select_one("img")
        if not img_el:
            return ""
        # Privilégier les miniatures Web/Home légères avant l'image haute définition (plus rapide sur mobile)
        for attr in (
            "data-image-medium-src",
            "data-image-home-src",
            "data-src",
            "data-original",
            "data-lazy",
            "src",
            "data-image-large-src",
            "data-full-size-image-url",
        ):
            raw = str(img_el.get(attr) or "").strip()
            if not raw or raw.startswith("data:image") or "blank." in raw.lower():
                continue
            return raw if raw.startswith("http") else urljoin(page_url, raw)
        return ""

    @staticmethod
    def _is_hidden_el(el: Any) -> bool:
        classes = " ".join(el.get("class") or []).lower()
        style = str(el.get("style") or "").replace(" ", "").lower()
        return any(c in classes.split() for c in ("d-none", "hidden", "hide", "sr-only")) or "display:none" in style

    @classmethod
    def _is_out_of_stock(cls, card: Any) -> bool:
        for el in card.select(".out-of-stock, .product-unavailable, .rupture, .sold-out, .product-flag.out_of_stock"):
            if not cls._is_hidden_el(el):
                return True
        flag_text = " ".join(
            el.get_text(" ", strip=True).lower()
            for el in card.select(".product-flag, .product-flags, .availability, .stock")
            if not cls._is_hidden_el(el)
        )
        if any(m in flag_text for m in ("rupture", "hors stock", "indisponible", "épuisé", "epuise")):
            if "bientôt" not in flag_text and "bientot" not in flag_text:
                return True
        return False

    def _parse_cards(self, html: str, page_url: str, seen_urls: set[str]) -> tuple[list[dict[str, Any]], int, str | None, str]:
        soup = BeautifulSoup(html, "lxml")
        cards: list[Any] = []
        matched_selector = "none"
        for selector in (
            "article.product-miniature",
            ".js-product-miniature",
            "li.ajax_block_product",
            ".product-container",
            ".product-item",
            ".product-card",
            "[itemtype*='schema.org/Product']",
        ):
            found_cards = soup.select(selector)
            if found_cards:
                cards = found_cards
                matched_selector = selector
                break

        extracted: list[dict[str, Any]] = []
        skip_oos = 0
        skip_title = 0
        skip_price = 0

        for card in cards[:60]:
            if self._is_out_of_stock(card):
                skip_oos += 1
                continue

            # Extraction titre + lien (gère <h2><a>, <a><h2>, <h4>, .product-title, img[alt])
            title_el = card.select_one(
                "h2.product-title a[href], h3.product-title a[href], h4.product-title a[href], "
                ".product-title a[href], .product-name a[href], a.product-name[href], a.product-title[href], "
                "h2 a[href], h3 a[href], h4 a[href], .product-card__title"
            )
            link_el = title_el if (title_el and title_el.name == "a" and title_el.get("href")) else None

            if not title_el:
                title_el = card.select_one(".product-title, .product-name, [itemprop='name'], h2, h3, h4, h5, .title")
                if title_el:
                    link_el = title_el.find_parent("a", href=True) or title_el.select_one("a[href]")

            if not link_el:
                link_el = card.select_one("a[href*='.html'], a.thumbnail[href], a.product_img_link[href], a[href]")

            visible_title = title_el.get_text(" ", strip=True) if title_el else ""
            attr_title = str((title_el.get("title") if title_el else "") or (link_el.get("title") if link_el else "") or "").strip()
            if not visible_title and not attr_title:
                img_for_alt = card.select_one("img[alt]")
                if img_for_alt:
                    visible_title = str(img_for_alt.get("alt") or "").strip()

            title = (
                attr_title
                if (attr_title and (not visible_title or visible_title.endswith(("...", "…")) or len(attr_title) > len(visible_title)))
                else visible_title
            )
            raw_href = str(link_el.get("href") or "").strip() if link_el else ""
            if not title or not raw_href:
                skip_title += 1
                continue

            href = validate_safe_http_url(urljoin(page_url, raw_href), page_url)
            if href in seen_urls:
                continue

            # Extraction prix promo & prix barré (toutes variantes PrestaShop + repli texte complet de la carte)
            promo_el = card.select_one(
                ".product-price-and-shipping .price:not(.regular-price):not(.old-price), "
                ".current-price .price, .price:not(.regular-price):not(.old-price), "
                ".product-price, [itemprop='price']"
            )
            old_el = card.select_one(".regular-price, .old-price, .price-old, del, s, .was-price, .line-through")
            disc_el = card.select_one(
                ".discount-percentage, .discount-amount, .product-flag.discount, "
                ".product-flag.on-sale, .reduction_percent, .badge-discount, .promo-badge"
            )

            promo_price = parse_price_eur(
                (promo_el.get("content") or promo_el.get_text(" ", strip=True)) if promo_el else ""
            )
            original_price = parse_price_eur(old_el.get_text(" ", strip=True) if old_el else "")

            # Repli 1 : scanner tous les prix € dans le bloc prix ou dans la carte entière
            if not (promo_price and original_price and original_price > promo_price):
                price_scope = card.select_one(
                    ".product-price-and-shipping, .product-prices, .content_price, .prices, .price-box"
                ) or card
                scope_text = price_scope.get_text(" ", strip=True)
                all_prices = sorted(
                    {
                        p
                        for p in (
                            parse_price_eur(m.group(0))
                            for m in re.finditer(r"(?:\d+(?:[.,]\d{1,2})?\s*€|€\s*\d+(?:[.,]\d{1,2})?)", scope_text)
                        )
                        if p
                    }
                )
                if len(all_prices) < 2 and price_scope is not card:
                    card_text = card.get_text(" ", strip=True)
                    all_prices = sorted(
                        {
                            p
                            for p in (
                                parse_price_eur(m.group(0))
                                for m in re.finditer(r"(?:\d+(?:[.,]\d{1,2})?\s*€|€\s*\d+(?:[.,]\d{1,2})?)", card_text)
                            )
                            if p
                        }
                    )
                if len(all_prices) >= 2:
                    promo_price, original_price = all_prices[0], all_prices[-1]
                elif len(all_prices) == 1 and not promo_price:
                    promo_price = all_prices[0]

            discount_pct: int | None = None
            if promo_price and original_price and original_price > promo_price:
                discount_pct = max(1, round(((original_price - promo_price) / original_price) * 100))
            elif promo_price:
                disc_txt = disc_el.get_text(" ", strip=True) if disc_el else card.get_text(" ", strip=True)
                pct_m = re.search(r"-\s*(\d{1,2})\s*%", disc_txt)
                if not pct_m and disc_el:
                    pct_m = re.search(r"(\d{1,2})\s*%", disc_txt)
                if pct_m:
                    pct_val = int(pct_m.group(1))
                    if 5 <= pct_val <= 90:
                        discount_pct = pct_val
                        original_price = round(promo_price / (1.0 - pct_val / 100.0), 2)
                else:
                    amt_m = re.search(r"-\s*(\d+(?:[.,]\d{1,2})?)\s*€", disc_txt)
                    amt_val = parse_price_eur(amt_m.group(1)) if amt_m else None
                    if amt_val and amt_val > 0.5:
                        original_price = round(promo_price + amt_val, 2)
                        discount_pct = max(1, round((amt_val / original_price) * 100))

            if not (promo_price and original_price and discount_pct and original_price > promo_price):
                skip_price += 1
                continue

            seen_urls.add(href)
            cover = self._extract_cover(card, page_url)
            ean = extract_ean_from_text(
                href + " " + cover + " " + str(card.get("data-ean") or "") + " " + str(card.get("data-gtin") or "")
            )

            extracted.append(
                {
                    "id": make_stable_id(self.source_key, title, self.shop_label),
                    "title": title,
                    "ean": ean,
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

        if cards and not extracted:
            sample_html = re.sub(r"\s+", " ", str(cards[0]))[:700]
            logger.info(
                "Le Passe Temps debug (%s, sel=%s, oos=%d, no_title=%d, no_price=%d): %s",
                page_url,
                matched_selector,
                skip_oos,
                skip_title,
                skip_price,
                sample_html,
            )

        next_url: str | None = None
        next_el = soup.select_one("a.next[href], a[rel='next'][href], li.pagination_next a[href]")
        if next_el:
            raw_next = str(next_el.get("href") or "").strip()
            if raw_next and not raw_next.startswith("#") and "javascript:" not in raw_next.lower():
                candidate_next = validate_safe_http_url(urljoin(page_url, raw_next), "")
                if candidate_next and candidate_next != page_url:
                    next_url = candidate_next

        diag = f"sel={matched_selector},oos={skip_oos},title={skip_title},price={skip_price}"
        return extracted, len(cards), next_url, diag

    async def scrape(
        self,
        timeout_seconds: float = 12.0,
        delay_seconds: float = 1.0,
        wishlist_titles: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        from backend.smart_fetcher import fetch_with_fallbacks

        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        visited_pages: set[str] = set()
        last_method = "http_standard"
        diagnostics: list[str] = []

        try:
            # 1) Explorer les pages promos / bonnes affaires officielles (avec pagination jusqu'à 2 pages par section)
            urls_to_check: list[str] = list(self.CANDIDATE_URLS)

            for idx, start_url in enumerate(urls_to_check):
                if len(items) >= 70:
                    break
                current_url: str | None = start_url
                pages_for_section = 0

                while current_url and pages_for_section < 2 and len(items) < 70:
                    if current_url in visited_pages:
                        break
                    visited_pages.add(current_url)
                    pages_for_section += 1

                    result = await fetch_with_fallbacks(
                        current_url,
                        rss_candidates=self.rss_feeds if (idx == 0 and pages_for_section == 1) else None,
                        min_delay=max(1.0, delay_seconds * 0.8),
                        max_delay=max(2.2, delay_seconds + 1.0),
                    )
                    last_method = result.method_used
                    if not result.ok or len(result.content) < 1000:
                        diagnostics.append(f"{current_url} -> {result.method_used} ({result.status_code})")
                        break

                    found, raw_cards, next_url, diag = self._parse_cards(result.content, current_url, seen_urls)
                    items.extend(found)
                    diagnostics.append(f"{current_url} -> {len(found)}/{raw_cards} ({diag})")
                    current_url = next_url if found else None

            # 2) Repli découverte dynamique depuis l'accueil si les URLs connues ont changé
            if not items:
                home_res = await fetch_with_fallbacks(
                    self.BASE_URL,
                    min_delay=max(1.0, delay_seconds * 0.8),
                    max_delay=max(2.2, delay_seconds + 1.0),
                )
                last_method = home_res.method_used
                if home_res.ok and len(home_res.content) >= 1000:
                    home_soup = BeautifulSoup(home_res.content, "lxml")
                    discovered: list[str] = []
                    for a in home_soup.select("a[href]"):
                        href_raw = str(a.get("href") or "").strip()
                        label = a.get_text(" ", strip=True).lower()
                        combined = f"{href_raw.lower()} {label}"
                        if any(k in combined for k in ("bonnes-affaires", "bonnes affaires", "promotion", "destock", "solde", "bons-plans")):
                            full = validate_safe_http_url(urljoin(self.BASE_URL, href_raw), "")
                            if (
                                full
                                and "le-passe-temps.com" in full
                                and not full.endswith(".html")
                                and full not in visited_pages
                                and full not in discovered
                            ):
                                discovered.append(full)
                    for d_url in discovered[:2]:
                        visited_pages.add(d_url)
                        d_res = await fetch_with_fallbacks(
                            d_url,
                            min_delay=max(1.0, delay_seconds * 0.8),
                            max_delay=max(2.2, delay_seconds + 1.0),
                        )
                        last_method = d_res.method_used
                        if d_res.ok and len(d_res.content) >= 1000:
                            found, raw_cards, _, diag = self._parse_cards(d_res.content, d_url, seen_urls)
                            items.extend(found)
                            diagnostics.append(f"{d_url} -> {len(found)}/{raw_cards} ({diag})")

            # 3) Repli automatique sur l'agrégateur public PromoJDS si l'accès direct échoue
            if not items and self.aggregator_fallback_url:
                fb_items, fb_note = await fetch_promojds_shop_fallback(
                    self.source_key,
                    self.shop_label,
                    self.aggregator_fallback_url,
                    delay_seconds=delay_seconds,
                )
                if fb_items:
                    return fb_items, {
                        "source": self.shop_label,
                        "category": "deals",
                        "status": "ok",
                        "itemsFound": len(fb_items),
                        "durationMs": int((time.monotonic() - t0) * 1000),
                        "message": f"[aggregator_fallback (promojds)] {len(fb_items)} promotions extraites pour {self.shop_label} via PromoJDS",
                    }
                diagnostics.append(f"promojds -> {fb_note}")

            logger.info("Le Passe Temps diagnostics: %s", "; ".join(diagnostics))
            return items, {
                "source": self.shop_label,
                "category": "deals",
                "status": "ok" if items else "fallback",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": (
                    f"[{last_method}] {len(items)} promotions extraites sur le-passe-temps.com"
                    if items
                    else f"[{last_method}] Aucune promo extraite sur le-passe-temps.com ({'; '.join(diagnostics[:2])})"
                ),
            }
        except Exception as exc:
            logger.warning("Le Passe Temps erreur : %s", exc)
            if self.aggregator_fallback_url:
                fb_items, _ = await fetch_promojds_shop_fallback(
                    self.source_key,
                    self.shop_label,
                    self.aggregator_fallback_url,
                    delay_seconds=delay_seconds,
                )
                if fb_items:
                    return fb_items, {
                        "source": self.shop_label,
                        "category": "deals",
                        "status": "ok",
                        "itemsFound": len(fb_items),
                        "durationMs": int((time.monotonic() - t0) * 1000),
                        "message": f"[aggregator_fallback (promojds)] {len(fb_items)} promotions extraites pour {self.shop_label} via PromoJDS",
                    }
            return [], {
                "source": self.shop_label,
                "category": "deals",
                "status": "fallback",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Erreur Le Passe Temps ({exc})",
            }


DEDICATED_SHOP_PROMOS: list[tuple[str, str, str]] = [
    ("ludocortex", "Ludocortex", "https://www.ludocortex.fr/fr/promotions"),
    ("esprit_jeu", "Esprit Jeu", "https://www.espritjeu.com/promotions.html"),
    ("bcd_jeux", "BCD Jeux", "https://www.bcd-jeux.fr/promotions"),
]
