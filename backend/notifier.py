"""Notifications automatiques Telegram Bot & Webhook Discord avec déduplication SQLite."""
from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from backend.db import LudoDatabase

logger = logging.getLogger("ludoradar.notifier")


async def send_alerts(
    deals: list[dict[str, Any]],
    upcoming: list[dict[str, Any]],
    config: dict[str, Any],
    db: LudoDatabase,
) -> int:
    notif_cfg = config.get("notifications", {})
    threshold = int(
        config.get("filters", {}).get(
            "min_affinity_alert_percent",
            notif_cfg.get("high_affinity_threshold", 85),
        )
    )
    notify_wish = bool(notif_cfg.get("notify_on_wishlist", True))
    notify_high = bool(notif_cfg.get("notify_on_high_affinity", True))

    lines: list[tuple[str, str]] = []

    for d in deals:
        qualifies = (notify_wish and d["isWishlist"]) or (notify_high and d["affinityScore"] >= threshold)
        if not qualifies:
            continue
        key = f"deal:{d['id']}:{d['promoPrice']:.2f}"
        if db.was_alert_sent(key):
            continue
        badge = "⭐ WISHLIST" if d["isWishlist"] else f"✨ Affinité {d['affinityScore']}%"
        lines.append(
            (
                key,
                f"🏷️ [{badge}] {d['title']} — {d['promoPrice']:.2f} € (-{d['discountPercent']}%) chez {d['shop']}\n"
                f"   ↳ {d['matchReason']}\n   ↳ {d['url']}",
            )
        )

    for u in upcoming:
        qualifies = (notify_wish and u["isWishlist"]) or (notify_high and u["affinityScore"] >= threshold)
        if not qualifies:
            continue
        key = f"upcoming:{u['id']}"
        if db.was_alert_sent(key):
            continue
        badge = "⭐ WISHLIST" if u["isWishlist"] else f"✨ Affinité {u['affinityScore']}%"
        lines.append(
            (
                key,
                f"🔮 [{badge}] {u['title']} ({u['releaseDate']}) — {u['shop']}\n"
                f"   ↳ {u['matchReason']}\n   ↳ {u['url']}",
            )
        )

    if not lines:
        return 0

    message = "🎲 LudoRadar — Alertes du jour\n\n" + "\n\n".join(text for _, text in lines[:12])
    sent_any = False

    async with httpx.AsyncClient(timeout=15.0) as client:
        tg_token = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
        tg_chat = (os.getenv("TELEGRAM_CHAT_ID") or "").strip()
        if notif_cfg.get("telegram_enabled", True) and tg_token and tg_chat:
            try:
                resp = await client.post(
                    f"https://api.telegram.org/bot{tg_token}/sendMessage",
                    json={"chat_id": tg_chat, "text": message, "disable_web_page_preview": False},
                )
                if resp.is_success:
                    sent_any = True
            except Exception as exc:
                logger.warning("Erreur envoi Telegram : %s", exc)

        discord_url = (os.getenv("DISCORD_WEBHOOK_URL") or "").strip()
        if notif_cfg.get("discord_enabled", True) and discord_url:
            try:
                resp = await client.post(discord_url, json={"content": message[:1950]})
                if resp.is_success:
                    sent_any = True
            except Exception as exc:
                logger.warning("Erreur envoi Discord : %s", exc)

    if sent_any:
        for key, _ in lines[:12]:
            db.mark_alert_sent(key)
        return len(lines[:12])
    return 0
