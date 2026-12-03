"""Enrichissement des fiches de jeux avec cache SQLite (MyLudo API + fiches sources + BGG + Gemini optionnel)."""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from backend.db import LudoDatabase
from backend.myludo_ingestor import _parse_myludo_info_payload
from backend.scrapers.common import (
    clean_html_summary,
    infer_mechanics_from_text,
    normalize_key,
    pick_fallback_cover,
)

logger = logging.getLogger("ludoradar.enrichment")


def is_gemini_configured() -> bool:
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    return bool(key and key != "MY_GEMINI_API_KEY")


def merge_specs_with_defaults(title: str, partial: dict[str, Any] | None = None, cached: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fusionne proprement les métadonnées boutique + cache MyLudo/BGG avec fallback garanti."""
    p = partial or {}
    c = cached or {}

    mechanics = p.get("mechanics") or c.get("mechanics") or infer_mechanics_from_text(
        title, p.get("summaryFr") or c.get("summaryFr") or ""
    )
    themes = p.get("themes") or c.get("themes") or ["Jeu de société moderne"]
    authors = p.get("authors") or c.get("authors") or []
    publishers = p.get("publishers") or c.get("publishers") or []

    min_p = int(p.get("minPlayers") or c.get("minPlayers") or 2)
    max_p = int(p.get("maxPlayers") or c.get("maxPlayers") or max(min_p, 4))
    min_d = int(p.get("minDuration") or c.get("minDuration") or 30)
    max_d = int(p.get("maxDuration") or c.get("maxDuration") or max(min_d, 45))

    players_label = (
        p.get("playersLabel")
        or c.get("playersLabel")
        or (f"{min_p} joueur" if min_p == max_p == 1 else (f"{min_p} joueurs" if min_p == max_p else f"{min_p} – {max_p} joueurs"))
    )
    duration_label = (
        p.get("durationLabel")
        or c.get("durationLabel")
        or (f"{min_d} min" if min_d == max_d else f"{min_d} – {max_d} min")
    )
    age_label = p.get("ageLabel") or c.get("ageLabel") or "10+"

    summary_fr = (
        (p.get("summaryFr") if len(str(p.get("summaryFr") or "")) > 45 else "")
        or c.get("summaryFr")
        or p.get("summaryFr")
        or f"Titre francophone mêlant {', '.join(m.lower() for m in mechanics[:3])} pour {players_label.lower()} ({duration_label})."
    )

    fallback_cover = pick_fallback_cover(mechanics, title)
    cover_url = p.get("coverUrl") or c.get("coverUrl") or fallback_cover

    return {
        "playersLabel": players_label,
        "minPlayers": min_p,
        "maxPlayers": max_p,
        "durationLabel": duration_label,
        "minDuration": min_d,
        "maxDuration": max_d,
        "ageLabel": age_label,
        "mechanics": mechanics[:4],
        "themes": themes[:4],
        "authors": authors[:4],
        "publishers": publishers[:3],
        "summaryFr": clean_html_summary(summary_fr, max_chars=290),
        "coverUrl": cover_url,
        "fallbackCoverUrl": fallback_cover,
        "bggId": p.get("bggId") or c.get("bggId"),
        "bggRating": p.get("bggRating") or c.get("bggRating"),
        "ean": p.get("ean") or c.get("ean") or "",
        "language": p.get("language") or c.get("language") or "",
        "otherOffers": p.get("otherOffers") or c.get("otherOffers") or [],
    }


async def enrich_batch_with_myludo(
    candidates: list[dict[str, Any]],
    db: LudoDatabase,
    ttl_hours: int = 168,
    max_remote_lookups: int = 35,
) -> int:
    """
    Enrichit un lot de candidats (promos ou futures sorties) via le cache SQLite,
    puis interroge l'API MyLudo (via une unique session Playwright légère) uniquement
    pour les titres non présents en cache ou sans mécaniques/auteurs/résumé VF.
    """
    missing: list[tuple[int, str, str]] = []  # (index, norm_key, clean_query)

    for idx, item in enumerate(candidates):
        title = item["title"]
        norm = normalize_key(title)
        cached = db.get_cached_specs(norm, ttl_hours=ttl_hours)
        if cached:
            item["specs"] = merge_specs_with_defaults(title, item.get("specs"), cached)
            if not item.get("ean") and cached.get("ean"):
                item["ean"] = cached["ean"]
            continue

        # Si la fiche source est déjà riche (ex. Meeple Malin a déjà résumé + specs),
        # on enrichit quand même via MyLudo si possible pour récupérer auteurs & mécaniques exactes.
        if len(missing) < max_remote_lookups:
            # Nettoie les suffixes d'édition pour une meilleure recherche MyLudo
            query = re.sub(r"\s*[-–:]\s*(extension|vf|édition française|collector).*$", "", title, flags=re.IGNORECASE).strip()
            query = re.sub(r"\([^)]*\)", "", query).strip()
            missing.append((idx, norm, query[:60] or title[:60]))

    remote_hits = 0
    if missing:
        try:
            from playwright.async_api import async_playwright

            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page(locale="fr-FR")
                try:
                    await page.goto("https://www.myludo.fr/#!/", wait_until="domcontentloaded", timeout=20000)
                    await page.wait_for_timeout(1500)

                    queries_payload = [{"idx": i, "norm": n, "query": q} for i, n, q in missing]
                    results = await page.evaluate(
                        """async (items) => {
                            const tokRes = await fetch('/views/login/datas.php?type=token');
                            const tokJson = await tokRes.json();
                            const headers = {
                                'X-Csrf-Token': tokJson.token,
                                'X-Requested-With': 'XMLHttpRequest',
                            };
                            const getJson = async (url) => {
                                const r = await fetch(url, { headers });
                                if (!r.ok) return null;
                                return await r.json();
                            };

                            const out = {};
                            const batchSize = 5;
                            for (let i = 0; i < items.length; i += batchSize) {
                                const batch = items.slice(i, i + batchSize);
                                const resList = await Promise.all(
                                    batch.map(async (entry) => {
                                        try {
                                            const s = await getJson(
                                                `/views/search/datas.php?type=search&words=${encodeURIComponent(entry.query)}`
                                            );
                                            const first = s && Array.isArray(s.list) && s.list[0];
                                            if (!first || !first.id) return [entry.idx, null];
                                            const [game, info] = await Promise.all([
                                                getJson(`/views/game/datas.php?type=game&id=${first.id}`),
                                                getJson(`/views/game/datas.php?type=info&id=${first.id}`),
                                            ]);
                                            return [entry.idx, { id: String(first.id), title: first.title || '', game, info }];
                                        } catch {
                                            return [entry.idx, null];
                                        }
                                    })
                                );
                                for (const [idx, val] of resList) {
                                    if (val) out[idx] = val;
                                }
                            }
                            return out;
                        }""",
                        queries_payload,
                    )

                    for idx, norm, _query in missing:
                        found = results.get(str(idx)) or results.get(idx)
                        item = candidates[idx]
                        if found and isinstance(found.get("info"), dict):
                            # Vérifie que le résultat MyLudo correspond raisonnablement au titre
                            found_norm = normalize_key(found.get("title") or "")
                            q_words = [w for w in norm.split() if len(w) >= 3]
                            overlap = sum(1 for w in q_words if w in found_norm)
                            if not q_words or overlap >= max(1, len(q_words) // 2):
                                parsed = _parse_myludo_info_payload(found["info"], found.get("game"))
                                merged = merge_specs_with_defaults(item["title"], item.get("specs"), parsed)
                                # Priorise les mécaniques/auteurs/thèmes MyLudo s'ils sont renseignés
                                if parsed.get("mechanics"):
                                    merged["mechanics"] = parsed["mechanics"][:4]
                                if parsed.get("themes"):
                                    merged["themes"] = parsed["themes"][:4]
                                if parsed.get("authors"):
                                    merged["authors"] = parsed["authors"][:4]
                                if parsed.get("publishers"):
                                    merged["publishers"] = parsed["publishers"][:3]
                                if not item.get("specs", {}).get("summaryFr") and parsed.get("summaryFr"):
                                    merged["summaryFr"] = parsed["summaryFr"]
                                if not item.get("ean") and parsed.get("ean"):
                                    item["ean"] = parsed["ean"]
                                item["specs"] = merged
                                db.set_cached_specs(norm, merged, myludo_id=found.get("id", ""))
                                remote_hits += 1
                                continue

                        # Fallback local mis en cache pour éviter de re-requêter sans cesse
                        merged = merge_specs_with_defaults(item["title"], item.get("specs"), None)
                        item["specs"] = merged
                        db.set_cached_specs(norm, merged)
                finally:
                    await browser.close()
        except Exception as exc:
            logger.warning("Enrichissement MyLudo batch ignoré : %s", exc)

    # Garantir que chaque candidat possède des specs propres et complètes
    for item in candidates:
        item["specs"] = merge_specs_with_defaults(item["title"], item.get("specs"), None)

    return remote_hits


async def generate_french_ai_recommendation(
    title: str,
    specs: dict[str, Any],
    top_owned_games: list[dict[str, Any]],
    is_wishlist: bool,
    discount_percent: int | None = None,
) -> dict[str, str]:
    """Enrichissement optionnel via Gemini API (uniquement si GEMINI_API_KEY est configurée)."""
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key or api_key == "MY_GEMINI_API_KEY":
        raise RuntimeError(
            "GEMINI_API_KEY non configurée côté serveur. LudoRadar fonctionne en mode 100 % gratuit avec son moteur local."
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    model = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()

    owned_summary = "\n- ".join(
        f"{g['title']} (mécaniques: {', '.join(g.get('mechanics', [])[:3])}, auteurs: {', '.join(g.get('authors', [])[:2])})"
        for g in top_owned_games[:10]
        if g.get("mechanics") or g.get("authors")
    )

    prompt = (
        f'Jeu à analyser : "{title}"\n'
        f"Mécaniques : {', '.join(specs.get('mechanics', [])) or 'Non précisé'}\n"
        f"Thèmes : {', '.join(specs.get('themes', [])) or 'Non précisé'}\n"
        f"Auteurs : {', '.join(specs.get('authors', [])) or 'Non précisé'}\n"
        f"Éditeurs : {', '.join(specs.get('publishers', [])) or 'Non précisé'}\n"
        f"Format : {specs.get('playersLabel')}, {specs.get('durationLabel')}, {specs.get('ageLabel')}\n"
        f"Wishlist : {'Oui' if is_wishlist else 'Non'}\n"
        f"Réduction : {f'-{discount_percent}%' if discount_percent else 'Précommande / sortie à venir'}\n"
        f"Description actuelle : {specs.get('summaryFr', '')}\n\n"
        f"Extrait de la ludothèque du joueur :\n- {owned_summary}\n\n"
        'Réponds uniquement en JSON valide avec deux clés : "summaryFr" (2 phrases claires en français) '
        'et "matchReason" (1 phrase courte max 140 caractères reliant le jeu à sa ludothèque).'
    )

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction="Tu es un ludothécaire francophone expert en jeux de société modernes. Réponds en JSON strict.",
            response_mime_type="application/json",
        ),
    )

    parsed = json.loads((response.text or "{}").strip())
    return {
        "summaryFr": str(parsed.get("summaryFr") or specs.get("summaryFr") or "").strip(),
        "matchReason": str(parsed.get("matchReason") or "Correspond à votre profil ludique.").strip(),
    }
