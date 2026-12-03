"""Scrapers modulaires des futures sorties et précommandes (Philibert, Ludum, MyLudo, LudoVox, Play In)."""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin

import feedparser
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

logger = logging.getLogger("ludoradar.scrapers.upcoming")

FR_MONTHS = {
    "janvier": "01",
    "janv": "01",
    "jan": "01",
    "février": "02",
    "fevrier": "02",
    "févr": "02",
    "fev": "02",
    "mars": "03",
    "avril": "04",
    "avr": "04",
    "mai": "05",
    "juin": "06",
    "juillet": "07",
    "juil": "07",
    "août": "08",
    "aout": "08",
    "septembre": "09",
    "sept": "09",
    "sep": "09",
    "octobre": "10",
    "oct": "10",
    "novembre": "11",
    "nov": "11",
    "décembre": "12",
    "decembre": "12",
    "déc": "12",
    "dec": "12",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _estimate_sort_date(raw_label: str) -> str:
    now = datetime.now(timezone.utc)
    lower = (raw_label or "").lower()
    year_m = re.search(r"(202[5-9])", lower)
    year = int(year_m.group(1)) if year_m else now.year
    for name, mm in FR_MONTHS.items():
        if name in lower:
            day_m = re.search(r"\b([0-2]?\d|3[01])\b", lower)
            day = f"{int(day_m.group(1)):02d}" if day_m else ("15" if "mi-" in lower else ("28" if "fin" in lower else "05"))
            m_int = int(mm)
            if not year_m and m_int < now.month:
                year += 1
            return f"{year}-{mm}-{day}"
    return now.strftime("%Y-%m-%d")


class PhilibertPreorderScraper:
    """Précommandes jeux de société Philibert (JSON datalayer + badges de disponibilité + EAN)."""

    source_key = "philibert"
    shop_label = "Philibert"
    URL = "https://www.philibertnet.com/fr/578-precommandes/s-3/categorie-jeux_de_societe"

    def __init__(self, rss_feeds: list[str] | None = None) -> None:
        self.rss_feeds = rss_feeds or []

    async def scrape(self, timeout_seconds: float = 12.0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        from backend.smart_fetcher import fetch_with_fallbacks

        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            result = await fetch_with_fallbacks(
                self.URL,
                rss_candidates=self.rss_feeds,
                min_delay=0.6,
                max_delay=1.6,
            )
            if not result.ok:
                return [], {
                    "source": "Philibert (Précommandes)",
                    "category": "upcoming",
                    "status": "fallback",
                    "itemsFound": 0,
                    "durationMs": int((time.monotonic() - t0) * 1000),
                    "message": f"[{result.method_used}] {result.error or 'Page précommandes Philibert indisponible'}",
                }

            soup = BeautifulSoup(result.content, "lxml")
            for card in soup.select(".product-card")[:28]:
                raw_dl = card.get("data-datalayer-event")
                dl: dict[str, Any] = {}
                if raw_dl:
                    try:
                        dl = json.loads(str(raw_dl))
                    except Exception:
                        dl = {}

                title_el = card.select_one("a.product-card__title[href]")
                title = str(dl.get("item_name") or (title_el.get_text(" ", strip=True) if title_el else "")).strip()
                if not title:
                    continue

                href = validate_safe_http_url(
                    urljoin("https://www.philibertnet.com", str(title_el.get("href") or "")) if title_el else self.URL,
                    self.URL,
                )
                publisher = str(dl.get("item_brand") or "Éditeur VF").strip()
                price_val = dl.get("price")
                preorder_price = round(float(price_val), 2) if isinstance(price_val, (int, float)) and price_val > 0 else None

                img_el = card.select_one("img.product-card__thumb, img")
                cover = str((img_el.get("data-src") or img_el.get("src") or "") if img_el else "")
                ean = extract_ean_from_text(href + " " + cover)

                # Date de disponibilité (ex: "DISPO : mi-décembre")
                release_label = "Précommande VF"
                for badge in card.select(".badge-label"):
                    txt = badge.get_text(" ", strip=True)
                    if "dispo" in txt.lower() or any(m in txt.lower() for m in FR_MONTHS):
                        release_label = re.sub(r"^DISPO\s*:\s*", "", txt, flags=re.IGNORECASE).strip().capitalize()
                        break

                # Features rapides sur la carte Philibert (Langue, joueurs, durée, âge)
                features = [f.get_text(" ", strip=True) for f in card.select(".product-card__feature")]
                lang_feat = next(
                    (f for f in features if any(k in f.lower() for k in ("français", "anglais", "english", "allemand", "espagnol", "multilingue"))),
                    "",
                )
                players_feat = next((f for f in features if "joueur" in f.lower()), "")
                dur_feat = next((f for f in features if "min" in f.lower() or "heure" in f.lower()), "")
                age_feat = next((f for f in features if "ans" in f.lower() or "+" in f), "")

                specs: dict[str, Any] = {
                    "publishers": [publisher] if publisher else [],
                    "coverUrl": cover if cover.startswith("http") else pick_fallback_cover([], title),
                    "fallbackCoverUrl": pick_fallback_cover([], title),
                    "ean": ean,
                    "language": lang_feat,
                }
                if players_feat:
                    nums = [int(n) for n in re.findall(r"\d+", players_feat)]
                    if nums:
                        specs["minPlayers"] = nums[0]
                        specs["maxPlayers"] = nums[-1]
                        specs["playersLabel"] = players_feat
                if dur_feat:
                    nums = [int(n) for n in re.findall(r"\d+", dur_feat)]
                    if nums:
                        specs["minDuration"] = nums[0]
                        specs["maxDuration"] = nums[-1]
                        specs["durationLabel"] = dur_feat
                if age_feat:
                    m_age = re.search(r"\d+", age_feat)
                    if m_age:
                        specs["ageLabel"] = f"{m_age.group(0)}+"

                items.append(
                    {
                        "id": make_stable_id("philibert-pre", title, self.shop_label),
                        "title": title,
                        "ean": ean,
                        "releaseDate": release_label,
                        "releaseDateSort": _estimate_sort_date(release_label),
                        "publisher": publisher,
                        "preorderPrice": preorder_price,
                        "shop": "Philibert (Précommande)",
                        "url": href,
                        "source": self.source_key,
                        "scrapedAt": _utc_now(),
                        "specs": specs,
                    }
                )

            return items, {
                "source": "Philibert (Précommandes)",
                "category": "upcoming",
                "status": "ok" if items else "partial",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[{result.method_used}] {len(items)} précommandes jeux de société extraites sur philibertnet.com",
            }
        except Exception as exc:
            logger.warning("Philibert précommandes erreur : %s", exc)
            return [], {
                "source": "Philibert (Précommandes)",
                "category": "upcoming",
                "status": "error",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Erreur Philibert : {exc}",
            }


class LudumPreorderScraper:
    """Prochaines sorties & précommandes Ludum (ludum.fr/30-prochaines-sorties)."""

    source_key = "ludum"
    shop_label = "Ludum"
    URL = "https://www.ludum.fr/30-prochaines-sorties"

    def __init__(self, rss_feeds: list[str] | None = None) -> None:
        self.rss_feeds = rss_feeds or []

    async def scrape(self, timeout_seconds: float = 12.0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        from backend.smart_fetcher import fetch_with_fallbacks

        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            result = await fetch_with_fallbacks(
                self.URL,
                rss_candidates=self.rss_feeds,
                min_delay=0.6,
                max_delay=1.6,
            )
            if not result.ok:
                return [], {
                    "source": "Ludum (Précommandes)",
                    "category": "upcoming",
                    "status": "fallback",
                    "itemsFound": 0,
                    "durationMs": int((time.monotonic() - t0) * 1000),
                    "message": f"[{result.method_used}] {result.error or 'Page prochaines sorties Ludum indisponible'}",
                }

            soup = BeautifulSoup(result.content, "lxml")
            for card in soup.select("article.product-miniature")[:24]:
                link_el = card.select_one(".product-title a[href]")
                if not link_el:
                    continue
                title = link_el.get_text(" ", strip=True)
                if not title:
                    continue

                url = validate_safe_http_url(urljoin(self.URL, str(link_el.get("href") or "")), self.URL)
                price_el = card.select_one(".price")
                preorder_price = parse_price_eur(price_el.get("content") or (price_el.get_text() if price_el else ""))

                img_el = card.select_one("img")
                cover = ""
                if img_el:
                    cover = str(
                        img_el.get("data-image-large-src")
                        or img_el.get("data-image-home-src")
                        or img_el.get("src")
                        or ""
                    )

                flag_el = card.select_one(".product-flag, .availability, .release-date")
                release_label = "Prochaine sortie"
                if flag_el:
                    ftxt = flag_el.get_text(" ", strip=True)
                    if ftxt and len(ftxt) <= 40:
                        release_label = ftxt

                items.append(
                    {
                        "id": make_stable_id("ludum-pre", title, self.shop_label),
                        "title": title,
                        "ean": extract_ean_from_text(url + " " + cover),
                        "releaseDate": release_label,
                        "releaseDateSort": _estimate_sort_date(release_label),
                        "publisher": "Précommande VF",
                        "preorderPrice": preorder_price,
                        "shop": "Ludum (Précommande)",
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
                "source": "Ludum (Précommandes)",
                "category": "upcoming",
                "status": "ok" if items else "partial",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[{result.method_used}] {len(items)} prochaines sorties extraites sur ludum.fr",
            }
        except Exception as exc:
            logger.warning("Ludum précommandes erreur : %s", exc)
            return [], {
                "source": "Ludum (Précommandes)",
                "category": "upcoming",
                "status": "error",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Erreur Ludum : {exc}",
            }


class MyLudoUpcomingScraper:
    """Sorties à venir et nouveautés annoncées sur MyLudo via Playwright."""

    source_key = "myludo_releases"
    shop_label = "MyLudo (Sorties)"

    async def scrape(self, timeout_seconds: float = 20.0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            from playwright.async_api import async_playwright

            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page(locale="fr-FR")
                try:
                    await page.goto("https://www.myludo.fr/#!/games/news", wait_until="domcontentloaded", timeout=int(timeout_seconds * 1000))
                    await page.wait_for_timeout(1800)
                    raw_list = await page.evaluate(
                        """async () => {
                            const tok = (await (await fetch('/views/login/datas.php?type=token')).json()).token;
                            const h = { 'X-Csrf-Token': tok, 'X-Requested-With': 'XMLHttpRequest' };
                            const res = await fetch('/views/games/datas.php?type=news&page=1&limit=30&order=bydate', { headers: h });
                            if (!res.ok) return [];
                            const data = await res.json();
                            return Array.isArray(data.list) ? data.list : [];
                        }"""
                    )
                finally:
                    await browser.close()

            for g in (raw_list or [])[:18]:
                title = str(g.get("title") or "").strip()
                if not title:
                    continue
                subtitle = str(g.get("subtitle") or "").strip()
                full_title = f"{title} - {subtitle}" if subtitle and subtitle.lower() not in title.lower() else title
                rel = g.get("release") if isinstance(g.get("release"), dict) else {}
                release_date = str(rel.get("date") or rel.get("dateshort") or "Sortie VF").strip()
                img = g.get("image") if isinstance(g.get("image"), dict) else {}
                cover = str(img.get("S300") or img.get("S160") or "")
                code = str(g.get("code") or "")
                gid = str(g.get("id") or "")
                url = f"https://www.myludo.fr/#!/game/{code}-{gid}" if code and gid else "https://www.myludo.fr/#!/games/news"

                t_min = int(g.get("time_min") or 30)
                t_max = int(g.get("time_max") or max(t_min, 45))

                items.append(
                    {
                        "id": make_stable_id("myludo-rel", full_title, "MyLudo"),
                        "title": full_title,
                        "ean": "",
                        "releaseDate": release_date,
                        "releaseDateSort": _estimate_sort_date(release_date),
                        "publisher": "Sortie MyLudo VF",
                        "preorderPrice": None,
                        "shop": "MyLudo (Calendrier VF)",
                        "url": url,
                        "source": self.source_key,
                        "scrapedAt": _utc_now(),
                        "specs": {
                            "minDuration": t_min,
                            "maxDuration": t_max,
                            "durationLabel": f"{t_min} min" if t_min == t_max else f"{t_min} – {t_max} min",
                            "coverUrl": cover or pick_fallback_cover([], full_title),
                            "fallbackCoverUrl": pick_fallback_cover([], full_title),
                        },
                    }
                )

            return items, {
                "source": "MyLudo (Sorties VF)",
                "category": "upcoming",
                "status": "ok" if items else "partial",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[playwright_local] {len(items)} sorties et nouveautés VF extraites depuis MyLudo",
            }
        except Exception as exc:
            logger.warning("MyLudo sorties erreur : %s", exc)
            return [], {
                "source": "MyLudo (Sorties VF)",
                "category": "upcoming",
                "status": "fallback",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Sorties MyLudo indisponibles ({exc})",
            }


class LudovoxRssScraper:
    """Flux RSS LudoVox pour les annonces salons, prototypes et localisations VF."""

    source_key = "ludovox"
    shop_label = "LudoVox"
    FEED_URL = "https://ludovox.fr/feed/"

    def __init__(self, rss_feeds: list[str] | None = None) -> None:
        self.rss_feeds = rss_feeds or [self.FEED_URL]

    async def scrape(self, timeout_seconds: float = 12.0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        from backend.smart_fetcher import fetch_with_fallbacks

        t0 = time.monotonic()
        items: list[dict[str, Any]] = []
        try:
            result = await fetch_with_fallbacks(
                self.FEED_URL,
                rss_candidates=self.rss_feeds,
                min_delay=0.5,
                max_delay=1.2,
            )
            if not result.ok:
                return [], {
                    "source": "LudoVox (RSS VF)",
                    "category": "upcoming",
                    "status": "fallback",
                    "itemsFound": 0,
                    "durationMs": int((time.monotonic() - t0) * 1000),
                    "message": f"[{result.method_used}] {result.error or 'Flux RSS LudoVox indisponible'}",
                }

            feed = feedparser.parse(result.content)
            for entry in feed.entries[:16]:
                raw_title = str(entry.get("title") or "").strip()
                summary_html = str(entry.get("summary") or entry.get("description") or "")
                summary_text = clean_html_summary(summary_html, 260)
                if not raw_title:
                    continue
                if not re.search(
                    r"sortie|vf|précommande|annonce|salon|extension|jeu|arrive|éditeur|ludique|cannes|essen|test|news",
                    f"{raw_title} {summary_text}",
                    re.IGNORECASE,
                ):
                    continue

                link = validate_safe_http_url(str(entry.get("link") or "https://ludovox.fr"), "https://ludovox.fr")
                img_m = re.search(r'src=["\'](https?://[^"\']+\.(?:jpg|jpeg|png|webp))["\']', summary_html, re.IGNORECASE)
                cover = img_m.group(1) if img_m else ""

                pub_parsed = entry.get("published_parsed")
                if pub_parsed:
                    dt = datetime(*pub_parsed[:6], tzinfo=timezone.utc)
                    month_names = [
                        "janvier", "février", "mars", "avril", "mai", "juin",
                        "juillet", "août", "septembre", "octobre", "novembre", "décembre",
                    ]
                    release_label = f"Annonce {month_names[dt.month - 1]} {dt.year}"
                    sort_date = dt.strftime("%Y-%m-%d")
                else:
                    release_label = "Annonce VF"
                    sort_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

                mechanics = infer_mechanics_from_text(raw_title, summary_text)
                items.append(
                    {
                        "id": make_stable_id("ludovox", raw_title, "LudoVox"),
                        "title": raw_title[:105],
                        "ean": "",
                        "releaseDate": release_label,
                        "releaseDateSort": sort_date,
                        "publisher": "Actualité LudoVox VF",
                        "preorderPrice": None,
                        "shop": "LudoVox (RSS VF)",
                        "url": link,
                        "source": self.source_key,
                        "scrapedAt": _utc_now(),
                        "specs": {
                            "mechanics": mechanics,
                            "summaryFr": summary_text,
                            "coverUrl": cover or pick_fallback_cover(mechanics, raw_title),
                            "fallbackCoverUrl": pick_fallback_cover(mechanics, raw_title),
                        },
                    }
                )
                if len(items) >= 8:
                    break

            return items, {
                "source": "LudoVox (RSS VF)",
                "category": "upcoming",
                "status": "ok" if items else "partial",
                "itemsFound": len(items),
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[{result.method_used}] {len(items)} annonces & localisations VF extraites du flux RSS",
            }
        except Exception as exc:
            logger.warning("LudoVox RSS erreur : %s", exc)
            return [], {
                "source": "LudoVox (RSS VF)",
                "category": "upcoming",
                "status": "error",
                "itemsFound": 0,
                "durationMs": int((time.monotonic() - t0) * 1000),
                "message": f"[blocked] Erreur RSS LudoVox : {exc}",
            }
