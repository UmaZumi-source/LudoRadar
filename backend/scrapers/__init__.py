"""Orchestrateur des scrapers modulaires LudoRadar (Promos + Futures Sorties + Enrichissement SQLite)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from backend.db import LudoDatabase
from backend.scrapers.deals import (
    DEDICATED_SHOP_PROMOS,
    KnapixScraper,
    LePasseTempsScraper,
    LudumPromoScraper,
    MeepleMalinScraper,
    OkkazeoScraper,
    PrestaShopPromoScraper,
    PromoJdsShopScraper,
)
from backend.scrapers.upcoming import (
    LudovoxRssScraper,
    LudumPreorderScraper,
    MyLudoUpcomingScraper,
    PhilibertPreorderScraper,
)

logger = logging.getLogger("ludoradar.scrapers")


async def run_full_live_scan(config: dict[str, Any], db: LudoDatabase) -> list[dict[str, Any]]:
    """
    Exécute tous les scrapers activés dans config.yaml en parallèle avec isolation d'erreurs,
    enrichit les fiches via MyLudo + cache SQLite, puis persiste les résultats.
    """
    from backend.enrichment import enrich_batch_with_myludo
    shops_cfg = config.get("shops", {})
    scraping_cfg = config.get("scraping", {})
    filters_cfg = config.get("filters", {})

    timeout_s = float(scraping_cfg.get("timeout_seconds", 12))
    delay_s = float(scraping_cfg.get("request_delay_seconds", 1.2))
    ttl_hours = int(scraping_cfg.get("cache_ttl_hours", 168))

    wishlist_titles = [w["title"] for w in db.get_wishlist_games()]

    deal_tasks = []
    if shops_cfg.get("meeple_malin", {}).get("enabled", True):
        deal_tasks.append(
            MeepleMalinScraper(rss_feeds=shops_cfg.get("meeple_malin", {}).get("rss_feeds")).scrape(
                timeout_s, delay_s, wishlist_titles
            )
        )
    if shops_cfg.get("knapix", {}).get("enabled", True):
        deal_tasks.append(
            KnapixScraper(rss_feeds=shops_cfg.get("knapix", {}).get("rss_feeds")).scrape(
                timeout_s, delay_s, wishlist_titles
            )
        )
    if shops_cfg.get("ludum", {}).get("enabled", True):
        deal_tasks.append(
            LudumPromoScraper(rss_feeds=shops_cfg.get("ludum", {}).get("rss_feeds")).scrape(
                timeout_s, delay_s, wishlist_titles
            )
        )
    if shops_cfg.get("le_passe_temps", {}).get("enabled", True):
        lpt_cfg = shops_cfg.get("le_passe_temps", {})
        deal_tasks.append(
            LePasseTempsScraper(
                rss_feeds=lpt_cfg.get("rss_feeds"),
                aggregator_fallback_url=lpt_cfg.get("aggregator_fallback_url"),
            ).scrape(timeout_s, delay_s, wishlist_titles)
        )
    if shops_cfg.get("okkazeo", {}).get("enabled", True) and filters_cfg.get("include_okkazeo_used", True):
        deal_tasks.append(
            OkkazeoScraper(rss_feeds=shops_cfg.get("okkazeo", {}).get("rss_feeds")).scrape(
                timeout_s, delay_s, wishlist_titles
            )
        )

    handled_shop_keys = {"meeple_malin", "knapix", "ludum", "le_passe_temps", "okkazeo"}
    for key, label, url in DEDICATED_SHOP_PROMOS:
        handled_shop_keys.add(key)
        if shops_cfg.get(key, {}).get("enabled", True):
            shop_entry = shops_cfg.get(key, {})
            deal_tasks.append(
                PrestaShopPromoScraper(
                    key,
                    label,
                    url,
                    rss_feeds=shop_entry.get("rss_feeds"),
                    aggregator_fallback_url=shop_entry.get("aggregator_fallback_url"),
                ).scrape(timeout_s, delay_s, wishlist_titles)
            )

    # Boutiques activées sans scraper direct mais dotées d'un repli PromoJDS (ex. Play In, UltraJeux)
    for key, shop_entry in shops_cfg.items():
        if key in handled_shop_keys or not shop_entry.get("enabled", True):
            continue
        if shop_entry.get("type") not in ("deals", "both"):
            continue
        fb_url = (shop_entry.get("aggregator_fallback_url") or "").strip()
        if fb_url and key != "philibert":
            deal_tasks.append(
                PromoJdsShopScraper(
                    key,
                    str(shop_entry.get("label") or key),
                    fb_url,
                ).scrape(timeout_s, delay_s, wishlist_titles)
            )

    upcoming_tasks = []
    if shops_cfg.get("philibert", {}).get("enabled", True):
        upcoming_tasks.append(
            PhilibertPreorderScraper(rss_feeds=shops_cfg.get("philibert", {}).get("rss_feeds")).scrape(timeout_s)
        )
    if shops_cfg.get("ludum", {}).get("enabled", True):
        upcoming_tasks.append(
            LudumPreorderScraper(rss_feeds=shops_cfg.get("ludum", {}).get("rss_feeds")).scrape(timeout_s)
        )
    if shops_cfg.get("myludo_releases", {}).get("enabled", True):
        upcoming_tasks.append(MyLudoUpcomingScraper().scrape(max(18.0, timeout_s)))
    if shops_cfg.get("ludovox", {}).get("enabled", True):
        upcoming_tasks.append(
            LudovoxRssScraper(rss_feeds=shops_cfg.get("ludovox", {}).get("rss_feeds")).scrape(timeout_s)
        )

    deal_results, upcoming_results = await asyncio.gather(
        asyncio.gather(*deal_tasks, return_exceptions=True),
        asyncio.gather(*upcoming_tasks, return_exceptions=True),
    )

    all_deals: list[dict[str, Any]] = []
    all_upcoming: list[dict[str, Any]] = []
    logs: list[dict[str, Any]] = []

    for res in deal_results:
        if isinstance(res, Exception):
            logger.warning("Scraper deal exception : %s", res)
            continue
        items, log = res
        all_deals.extend(items)
        logs.append(log)

    for res in upcoming_results:
        if isinstance(res, Exception):
            logger.warning("Scraper upcoming exception : %s", res)
            continue
        items, log = res
        all_upcoming.extend(items)
        logs.append(log)

    # Enrichissement SQLite + MyLudo pour mécaniques, auteurs, éditeurs, EAN, résumés VF
    await enrich_batch_with_myludo(all_deals, db, ttl_hours=ttl_hours, max_remote_lookups=28)
    await enrich_batch_with_myludo(all_upcoming, db, ttl_hours=ttl_hours, max_remote_lookups=24)

    from backend.scrapers.common import normalize_title_strict

    if all_deals:
        db.replace_deals_for_sources(all_deals, clear_all=True)
        db.record_prices(
            [
                (normalize_title_strict(d["title"]), d["shop"], float(d["promoPrice"]))
                for d in all_deals
            ]
        )
    if all_upcoming:
        db.replace_upcoming_for_sources(all_upcoming, clear_all=True)

    db.save_scan_logs(logs)
    return logs
