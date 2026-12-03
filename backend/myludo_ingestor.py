"""Ingestion réelle du profil MyLudo via Playwright + parsers officiels JSON/CSV en secours."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from backend.db import LudoDatabase
from backend.scrapers.common import clean_html_summary, normalize_key, pick_fallback_cover

logger = logging.getLogger("ludoradar.myludo")

ALLOWED_MYLUDO_HOSTS = {"www.myludo.fr", "myludo.fr"}


def _split_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [part.strip() for part in re.split(r"[,;|/]", value) if part.strip()]
    return []


def _to_float(value: Any, default: float) -> float:
    try:
        return float(str(value).replace(",", ".").strip())
    except (ValueError, TypeError):
        return default


def _to_int(value: Any, default: int) -> int:
    try:
        m = re.search(r"\d+", str(value))
        return int(m.group(0)) if m else default
    except (ValueError, TypeError):
        return default


def extract_myludo_profile_id(profile_url: str) -> tuple[str, str]:
    """Valide l'URL MyLudo (allowlist SSRF-safe) et extrait (username, numeric_id)."""
    parsed = urlparse(profile_url.strip())
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_MYLUDO_HOSTS:
        raise ValueError("Seules les URLs https://www.myludo.fr/ sont autorisées.")

    match = re.search(r"profil/([a-zA-Z0-9_-]+)-(\d+)", profile_url)
    if match:
        return f"{match.group(1)}-{match.group(2)}", match.group(2)

    match_id = re.search(r"profil/(\d+)", profile_url)
    if match_id:
        return match_id.group(1), match_id.group(1)

    raise ValueError("URL de profil MyLudo invalide (format attendu : https://www.myludo.fr/#!/profil/pseudo-15912).")


def _parse_myludo_info_payload(info: dict[str, Any], game: dict[str, Any] | None = None) -> dict[str, Any]:
    """Extrait mécaniques, thèmes, catégories, auteurs, éditeurs, EAN et specs depuis l'API MyLudo."""
    themes_obj = info.get("themes") if isinstance(info.get("themes"), dict) else {}
    mechanisms = list((themes_obj.get("mecanisme") or {}).values()) if isinstance(themes_obj.get("mecanisme"), dict) else []
    themes = list((themes_obj.get("theme") or {}).values()) if isinstance(themes_obj.get("theme"), dict) else []
    categories = list((themes_obj.get("categorie") or {}).values()) if isinstance(themes_obj.get("categorie"), dict) else []

    authors: list[str] = []
    publishers: list[str] = []
    people = info.get("people") if isinstance(info.get("people"), dict) else {}
    for person_name, pdata in people.items():
        if not isinstance(pdata, dict):
            continue
        roles = [str(r).lower() for r in (pdata.get("roles") or [])]
        title = str(pdata.get("title") or person_name).strip()
        if any("auteur" in r or "autrice" in r for r in roles) and title not in authors:
            authors.append(title)
        if any("éditeur" in r or "editeur" in r for r in roles) and title not in publishers:
            publishers.append(title)

    barcodes = info.get("barcodes") if isinstance(info.get("barcodes"), list) else []
    ean = str(barcodes[0]).strip() if barcodes else ""
    summary_fr = clean_html_summary(info.get("description") or "", max_chars=290)

    out: dict[str, Any] = {
        "ean": ean,
        "mechanics": mechanisms[:5],
        "themes": themes[:5],
        "categories": categories[:4],
        "authors": authors[:4],
        "publishers": publishers[:3],
        "summaryFr": summary_fr,
    }

    if game and isinstance(game, dict):
        p_min = _to_int(game.get("players_min"), 2)
        p_max = _to_int(game.get("players_max"), max(p_min, 4))
        t_min = _to_int(game.get("time_min"), 30)
        t_max = _to_int(game.get("time_max"), max(t_min, 45))
        age_str = str(game.get("age") or "").strip()
        if not age_str and game.get("age_min"):
            age_str = f"{game['age_min']}+"
        img_obj = game.get("image") if isinstance(game.get("image"), dict) else {}
        cover_url = str(img_obj.get("S300") or img_obj.get("S160") or "")

        out.update(
            {
                "minPlayers": p_min,
                "maxPlayers": p_max,
                "playersLabel": f"{p_min} joueur" if p_min == p_max == 1 else (f"{p_min} joueurs" if p_min == p_max else f"{p_min} – {p_max} joueurs"),
                "minDuration": t_min,
                "maxDuration": t_max,
                "durationLabel": f"{t_min} min" if t_min == t_max else f"{t_min} – {t_max} min",
                "ageLabel": age_str or "10+",
                "coverUrl": cover_url,
            }
        )

    return out


async def scrape_myludo_profile_playwright(
    profile_url: str,
    db: LudoDatabase,
    enrich_owned_limit: int = 55,
) -> dict[str, Any]:
    """
    Scrape intégralement un profil public MyLudo via Playwright :
    - Tous les jeux possédés (pagination complète par lots de 100)
    - Toute la wishlist avec le score réel 'Envie'
    - Enrichissement des métadonnées (mécaniques, thèmes, auteurs, éditeurs, EAN) via l'API interne
      MyLudo avec mise en cache SQLite.
    """
    username, profile_id = extract_myludo_profile_id(profile_url)

    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright n'est pas installé dans l'environnement Python.") from exc

    existing_owned_enriched = {
        g["id"]: g for g in db.get_owned_games() if g.get("enriched")
    }
    existing_wish_enriched = {
        g["id"]: g for g in db.get_wishlist_games() if g.get("enriched")
    }

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(locale="fr-FR")
        page = await context.new_page()

        try:
            await page.goto(profile_url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(3500)

            payload = await page.evaluate(
                """async ({ profileId, alreadyEnrichedIds, maxOwnedToEnrich }) => {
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

                    const profile = await getJson(`/views/profil/datas.php?type=profil&id=${profileId}`);
                    if (!profile || !profile.id) {
                        throw new Error('Profil MyLudo introuvable ou privé.');
                    }

                    // 1. Paginer TOUTE la collection MyLudo :
                    // MyLudo calcule OFFSET = (page - 1) * 18 même lorsque limit=100.
                    // En avançant par pas de 5 pages (offset +90, chevauchement de sécurité de 10 titres)
                    // avec tri déterministe order=bytitle, on récupère 100% des jeux en ~13 requêtes.
                    const owned = [];
                    const seenOwnedIds = new Set();
                    let pageNum = 1;
                    let totalOwned = 0;
                    const maxPagesGuard = 400;
                    while (pageNum <= maxPagesGuard) {
                        const data = await getJson(
                            `/views/profil/datas.php?type=collection&id=${profileId}&page=${pageNum}&limit=100&order=bytitle`
                        );
                        if (!data || !Array.isArray(data.list) || data.list.length === 0) break;
                        totalOwned = Number(data.count || totalOwned || data.list.length);
                        for (const item of data.list) {
                            const key = String(item.id || item.title || '');
                            if (key && !seenOwnedIds.has(key)) {
                                seenOwnedIds.add(key);
                                owned.push(item);
                            }
                        }
                        if (owned.length >= totalOwned || data.list.length < 100) break;
                        pageNum += 5;
                    }

                    // 2. Paginer toute la wishlist (même pas de 5 pages / offset 90)
                    const wishlist = [];
                    const seenWishIds = new Set();
                    let wPage = 1;
                    let totalWish = 0;
                    while (wPage <= 100) {
                        const data = await getJson(
                            `/views/profil/datas.php?type=wishlist&id=${profileId}&page=${wPage}&limit=100`
                        );
                        if (!data || !Array.isArray(data.list) || data.list.length === 0) break;
                        totalWish = Number(data.count || totalWish || data.list.length);
                        for (const item of data.list) {
                            const key = String(item.id || item.title || '');
                            if (key && !seenWishIds.has(key)) {
                                seenWishIds.add(key);
                                wishlist.push(item);
                            }
                        }
                        if (wishlist.length >= totalWish || data.list.length < 100) break;
                        wPage += 5;
                    }

                    // 3. Enrichir tous les jeux de la wishlist + un échantillon représentatif des jeux de base possédés
                    const enrichedSet = new Set(alreadyEnrichedIds);
                    const toEnrichIds = [];

                    for (const w of wishlist) {
                        if (w.id && !enrichedSet.has(String(w.id))) {
                            toEnrichIds.push(String(w.id));
                            enrichedSet.add(String(w.id));
                        }
                    }

                    // Échantillon stratifié sur toute la ludothèque (récents + répartis sur l'ensemble des 1145 jeux)
                    const baseOwned = owned.filter((g) => g.type === 'basegame' && g.id && !enrichedSet.has(String(g.id)));
                    const step = Math.max(1, Math.floor(baseOwned.length / Math.max(1, maxOwnedToEnrich)));
                    let addedOwned = 0;
                    for (let i = 0; i < baseOwned.length && addedOwned < maxOwnedToEnrich; i += step) {
                        const gid = String(baseOwned[i].id);
                        if (!enrichedSet.has(gid)) {
                            toEnrichIds.push(gid);
                            enrichedSet.add(gid);
                            addedOwned += 1;
                        }
                    }

                    // Appels par petits lots polis de 5 en parallèle
                    const details = {};
                    const batchSize = 5;
                    for (let i = 0; i < toEnrichIds.length; i += batchSize) {
                        const batch = toEnrichIds.slice(i, i + batchSize);
                        const results = await Promise.all(
                            batch.map(async (gid) => {
                                try {
                                    const [gameData, infoData] = await Promise.all([
                                        getJson(`/views/game/datas.php?type=game&id=${gid}`),
                                        getJson(`/views/game/datas.php?type=info&id=${gid}`),
                                    ]);
                                    return [gid, { game: gameData, info: infoData }];
                                } catch {
                                    return [gid, null];
                                }
                            })
                        );
                        for (const [gid, val] of results) {
                            if (val) details[gid] = val;
                        }
                    }

                    // 2b. Paginer toutes les listes personnalisées publiques (ex. "Vus sur les retours du FIJ 2026")
                    const customLists = [];
                    const listsObj = profile.lists && typeof profile.lists === 'object' ? profile.lists : {};
                    for (const [listKey, listMeta] of Object.entries(listsObj)) {
                        const listTitle = String(listMeta?.title || listKey).trim();
                        const seenListIds = new Set();
                        let lPage = 1;
                        let totalList = Number(listMeta?.count || 0);
                        while (lPage <= 40) {
                            const data = await getJson(
                                `/views/profil/datas.php?type=${encodeURIComponent(listKey)}&id=${profileId}&page=${lPage}&limit=100`
                            );
                            if (!data || !Array.isArray(data.list) || data.list.length === 0) break;
                            totalList = Number(data.count || totalList || data.list.length);
                            let added = 0;
                            for (const item of data.list) {
                                const key = String(item.id || item.title || '');
                                if (key && !seenListIds.has(key)) {
                                    seenListIds.add(key);
                                    customLists.push({
                                        listKey,
                                        listTitle,
                                        gameId: key,
                                        title: String(item.title || '').trim(),
                                        subtitle: String(item.subtitle || '').trim(),
                                    });
                                    added += 1;
                                }
                            }
                            if (added === 0 || seenListIds.size >= totalList || data.list.length < 100) break;
                            lPage += 5;
                        }
                    }

                    return { profile, owned, wishlist, customLists, details };
                }""",
                {
                    "profileId": profile_id,
                    "alreadyEnrichedIds": list(set(existing_owned_enriched.keys()) | set(existing_wish_enriched.keys())),
                    "maxOwnedToEnrich": enrich_owned_limit,
                },
            )
        finally:
            await browser.close()

    profile_info = payload["profile"]
    details_map: dict[str, Any] = payload.get("details") or {}

    def map_myludo_item(raw: dict[str, Any], is_wishlist: bool = False) -> dict[str, Any]:
        gid = str(raw.get("id") or "")
        title = str(raw.get("title") or "").strip()
        subtitle = str(raw.get("subtitle") or "").strip()
        full_title = f"{title} - {subtitle}" if subtitle and subtitle.lower() not in title.lower() else title
        img = raw.get("image") if isinstance(raw.get("image"), dict) else {}
        cover_url = str(img.get("S300") or img.get("S160") or "")

        rating_obj = raw.get("rating") if isinstance(raw.get("rating"), dict) else {}
        desire_score = _to_float(rating_obj.get("desire"), 7.5)
        user_note = _to_float(rating_obj.get("note") or raw.get("note"), 8.0 if is_wishlist else 7.8)

        entry: dict[str, Any] = {
            "id": gid or normalize_key(full_title),
            "title": full_title,
            "subtitle": subtitle,
            "ean": "",
            "gameType": str(raw.get("type") or "basegame"),
            "categories": [],
            "themes": [],
            "mechanics": [],
            "publishers": [],
            "authors": [],
            "adjustedRating": user_note,
            "minPlayers": _to_int(raw.get("players_min"), 2),
            "maxPlayers": _to_int(raw.get("players_max"), 4),
            "playtimeMin": _to_int(raw.get("time_min"), 30),
            "playtimeMax": _to_int(raw.get("time_max"), 60),
            "coverUrl": cover_url,
            "myludoCode": str(raw.get("code") or ""),
            "enriched": False,
        }
        if is_wishlist:
            entry["desireScore"] = max(0.0, min(10.0, desire_score))

        # Appliquer les détails récupérés dans cette passe
        det = details_map.get(gid)
        if det and isinstance(det.get("info"), dict):
            parsed = _parse_myludo_info_payload(det["info"], det.get("game"))
            entry["ean"] = parsed["ean"]
            entry["mechanics"] = parsed["mechanics"]
            entry["themes"] = parsed["themes"]
            entry["categories"] = parsed["categories"]
            entry["authors"] = parsed["authors"]
            entry["publishers"] = parsed["publishers"]
            entry["minPlayers"] = parsed.get("minPlayers", entry["minPlayers"])
            entry["maxPlayers"] = parsed.get("maxPlayers", entry["maxPlayers"])
            entry["playtimeMin"] = parsed.get("minDuration", entry["playtimeMin"])
            entry["playtimeMax"] = parsed.get("maxDuration", entry["playtimeMax"])
            entry["enriched"] = True

            # Mettre aussi en cache dans game_enrichment_cache
            db.set_cached_specs(
                normalize_key(full_title),
                {
                    "playersLabel": parsed.get("playersLabel", f"{entry['minPlayers']} – {entry['maxPlayers']} joueurs"),
                    "minPlayers": entry["minPlayers"],
                    "maxPlayers": entry["maxPlayers"],
                    "durationLabel": parsed.get("durationLabel", f"{entry['playtimeMin']} – {entry['playtimeMax']} min"),
                    "minDuration": entry["playtimeMin"],
                    "maxDuration": entry["playtimeMax"],
                    "ageLabel": parsed.get("ageLabel", "10+"),
                    "mechanics": entry["mechanics"] or ["Stratégie"],
                    "themes": entry["themes"] or ["Jeu de société moderne"],
                    "authors": entry["authors"],
                    "publishers": entry["publishers"],
                    "summaryFr": parsed.get("summaryFr") or "",
                    "coverUrl": parsed.get("coverUrl") or cover_url,
                    "fallbackCoverUrl": pick_fallback_cover(entry["mechanics"], full_title),
                    "ean": entry["ean"],
                    "myludoId": gid,
                },
                myludo_id=gid,
            )
        return entry

    owned_mapped = [map_myludo_item(x, is_wishlist=False) for x in payload.get("owned", []) if x.get("title")]
    wishlist_mapped = [map_myludo_item(x, is_wishlist=True) for x in payload.get("wishlist", []) if x.get("title")]

    if not owned_mapped:
        raise RuntimeError("MyLudo a renvoyé 0 jeu possédé (session temporaire ou profil indisponible) — base locale conservée.")

    db.replace_owned_games(owned_mapped, preserve_enrichment=True)
    if wishlist_mapped:
        db.replace_wishlist_games(wishlist_mapped, preserve_enrichment=True)

    raw_custom = payload.get("customLists") or []
    custom_entries = []
    for cl in raw_custom:
        t = str(cl.get("title") or "").strip()
        sub = str(cl.get("subtitle") or "").strip()
        full_t = f"{t} - {sub}" if sub and sub.lower() not in t.lower() else t
        if full_t:
            custom_entries.append(
                {
                    "listKey": str(cl.get("listKey") or ""),
                    "listTitle": str(cl.get("listTitle") or ""),
                    "gameId": str(cl.get("gameId") or full_t),
                    "title": full_t,
                    "ean": "",
                }
            )
    if custom_entries:
        db.replace_custom_list_games(custom_entries)

    display_name = str(profile_info.get("name") or username)
    avatar = str(profile_info.get("avatar") or "")
    db.set_meta("myludo_display_name", display_name)
    db.set_meta("myludo_avatar", avatar)

    return {
        "reachable": True,
        "username": username,
        "displayName": display_name,
        "avatar": avatar,
        "ownedCount": len(owned_mapped),
        "wishlistCount": len(wishlist_mapped),
        "newlyEnrichedCount": len(details_map),
        "note": (
            f"Synchronisation Playwright réussie pour {display_name} : "
            f"{len(owned_mapped)} jeux possédés et {len(wishlist_mapped)} jeux en wishlist importés "
            f"({len(details_map)} fiches enrichies et mises en cache SQLite)."
        ),
    }


def parse_myludo_owned_json(raw_payload: Any) -> list[dict[str, Any]]:
    """Parse l'export JSON officiel MyLudo de la ludothèque possédée."""
    rows = raw_payload if isinstance(raw_payload, list) else (raw_payload.get("games", []) if isinstance(raw_payload, dict) else [])
    if not rows:
        raise ValueError("Le fichier JSON MyLudo ne contient aucun jeu reconnu (tableau attendu).")

    games: list[dict[str, Any]] = []
    for idx, r in enumerate(rows):
        if not isinstance(r, dict):
            continue
        title = str(r.get("Titre") or r.get("title") or r.get("Nom") or r.get("name") or "").strip()
        if not title:
            continue
        mechanics = _split_list(r.get("Mécanisme(s)") or r.get("mechanics") or r.get("Mecanismes"))
        games.append(
            {
                "id": str(r.get("ID") or r.get("id") or f"ml-json-{idx + 1}"),
                "title": title,
                "ean": str(r.get("EAN") or r.get("ean") or "").strip(),
                "categories": _split_list(r.get("Catégorie(s)") or r.get("categories") or r.get("Categorie")),
                "themes": _split_list(r.get("Thème(s)") or r.get("themes") or r.get("Theme")),
                "mechanics": mechanics,
                "publishers": _split_list(r.get("Éditeur(s)") or r.get("publishers") or r.get("Editeurs")),
                "authors": _split_list(r.get("Auteur(s)") or r.get("authors") or r.get("Auteurs")),
                "adjustedRating": _to_float(r.get("Note ajustée") or r.get("adjustedRating") or r.get("Note"), 7.8),
                "minPlayers": _to_int(r.get("minPlayers") or r.get("Joueurs min"), 2),
                "maxPlayers": _to_int(r.get("maxPlayers") or r.get("Joueurs max"), 4),
                "playtimeMin": _to_int(r.get("playtimeMin") or r.get("Durée min"), 30),
                "playtimeMax": _to_int(r.get("playtimeMax") or r.get("Durée max"), 60),
                "enriched": bool(mechanics),
            }
        )
    if not games:
        raise ValueError("Aucun jeu valide extrait du JSON MyLudo.")
    return games


def _parse_players_field(raw: str) -> tuple[int, int]:
    s = (raw or "").strip().lower()
    if not s:
        return 2, 4
    if "solo" in s and not re.search(r"\d", s):
        return 1, 1
    nums = [int(n) for n in re.findall(r"\d+", s)]
    if not nums:
        return 2, 4
    if "+" in s and len(nums) == 1:
        return nums[0], max(nums[0] + 3, 6)
    if len(nums) == 1:
        return nums[0], nums[0]
    return min(nums[0], nums[1]), max(nums[0], nums[1])


def _parse_duration_field(raw: str) -> tuple[int, int]:
    nums = [int(n) for n in re.findall(r"\d+", raw or "")]
    if not nums:
        return 30, 45
    if len(nums) == 1:
        return nums[0], nums[0]
    return min(nums[0], nums[1]), max(nums[0], nums[1])


def _pick_csv_col(row_map: dict[str, str], exact: tuple[str, ...], contains: tuple[str, ...] = ()) -> str:
    for name in exact:
        if name in row_map and row_map[name]:
            return row_map[name]
    for sub in contains:
        for k, v in row_map.items():
            if sub in k and v:
                return v
    return ""


def parse_myludo_owned_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parse l'export CSV officiel MyLudo de la ludothèque possédée ('ID;Titre;Sous-titre;...;EAN;...;Mécanisme(s);...)."""
    cleaned = csv_text.lstrip("\ufeff").strip()
    lines = [l for l in cleaned.splitlines() if l.strip()]
    if len(lines) < 2:
        raise ValueError("Le fichier CSV Ludothèque doit contenir un en-tête et au moins une ligne.")

    delimiter = ";" if ";" in lines[0] else ","
    reader = csv.DictReader(io.StringIO(cleaned), delimiter=delimiter)
    games: list[dict[str, Any]] = []

    for idx, row in enumerate(reader):
        row_map = {str(k).lstrip("'").lower().strip(): (v or "").strip() for k, v in row.items() if k}
        title = _pick_csv_col(row_map, ("titre", "title", "nom"))
        if not title:
            continue
        subtitle = _pick_csv_col(row_map, ("sous-titre", "subtitle"))
        full_title = f"{title} - {subtitle}" if subtitle and subtitle.lower() not in title.lower() else title

        gid = _pick_csv_col(row_map, ("id",)) or f"ml-csv-{idx + 1}"
        game_type = _pick_csv_col(row_map, ("type",)) or "basegame"
        ean = _pick_csv_col(row_map, ("ean",))
        categories = _split_list(_pick_csv_col(row_map, ("catégorie(s)", "categorie(s)", "categories"), ("catégorie", "categorie")))
        themes = _split_list(_pick_csv_col(row_map, ("thème(s)", "theme(s)", "themes"), ("thème", "theme")))
        mechanics = _split_list(_pick_csv_col(row_map, ("mécanisme(s)", "mecanisme(s)", "mechanics"), ("mécanisme", "mecanisme")))
        publishers = _split_list(_pick_csv_col(row_map, ("éditeur(s)", "editeur(s)", "publishers"), ("éditeur", "editeur")))
        authors = _split_list(_pick_csv_col(row_map, ("auteur(s)", "authors"), ("auteur",)))

        personal = _to_float(_pick_csv_col(row_map, ("note personnelle",)), 0.0)
        adjusted = _to_float(_pick_csv_col(row_map, ("note ajustée", "note ajustee", "note")), 0.0)
        avg = _to_float(_pick_csv_col(row_map, ("note moyenne",)), 0.0)
        rating = personal if personal > 0 else (adjusted if adjusted > 0 else (avg if avg > 0 else 7.5))

        p_min, p_max = _parse_players_field(_pick_csv_col(row_map, ("joueur(s)", "joueurs")))
        d_min, d_max = _parse_duration_field(_pick_csv_col(row_map, ("durée", "duree")))

        games.append(
            {
                "id": gid,
                "title": full_title,
                "subtitle": subtitle,
                "ean": ean,
                "gameType": game_type,
                "categories": categories,
                "themes": themes,
                "mechanics": mechanics,
                "publishers": publishers,
                "authors": authors,
                "adjustedRating": rating,
                "minPlayers": p_min,
                "maxPlayers": p_max,
                "playtimeMin": d_min,
                "playtimeMax": d_max,
                "enriched": bool(mechanics or themes or authors or ean),
            }
        )

    if not games:
        raise ValueError('Aucune ligne valide trouvée dans le CSV Ludothèque (colonne "Titre" attendue).')
    return games


def parse_myludo_wishlist_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parse l'export CSV officiel MyLudo de la wishlist avec score Envie (0-10)."""
    cleaned = csv_text.lstrip("\ufeff").strip()
    lines = [l for l in cleaned.splitlines() if l.strip()]
    if len(lines) < 2:
        raise ValueError("Le fichier CSV Wishlist doit contenir un en-tête et au moins une ligne.")

    delimiter = ";" if ";" in lines[0] else ","
    reader = csv.DictReader(io.StringIO(cleaned), delimiter=delimiter)
    wishlist: list[dict[str, Any]] = []

    for idx, row in enumerate(reader):
        row_map = {str(k).lstrip("'").lower().strip(): (v or "").strip() for k, v in row.items() if k}
        title = _pick_csv_col(row_map, ("titre", "title", "nom"))
        if not title:
            continue
        subtitle = _pick_csv_col(row_map, ("sous-titre", "subtitle"))
        full_title = f"{title} - {subtitle}" if subtitle and subtitle.lower() not in title.lower() else title
        mechanics = _split_list(_pick_csv_col(row_map, ("mécanisme(s)", "mecanisme(s)", "mechanics"), ("mécanisme", "mecanisme")))
        p_min, p_max = _parse_players_field(_pick_csv_col(row_map, ("joueur(s)", "joueurs")))
        d_min, d_max = _parse_duration_field(_pick_csv_col(row_map, ("durée", "duree")))

        wishlist.append(
            {
                "id": _pick_csv_col(row_map, ("id",)) or f"wl-csv-{idx + 1}",
                "title": full_title,
                "subtitle": subtitle,
                "ean": _pick_csv_col(row_map, ("ean",)),
                "gameType": _pick_csv_col(row_map, ("type",)) or "basegame",
                "categories": _split_list(_pick_csv_col(row_map, ("catégorie(s)", "categorie(s)"), ("catégorie", "categorie"))),
                "themes": _split_list(_pick_csv_col(row_map, ("thème(s)", "theme(s)"), ("thème", "theme"))),
                "mechanics": mechanics,
                "publishers": _split_list(_pick_csv_col(row_map, ("éditeur(s)", "editeur(s)"), ("éditeur", "editeur"))),
                "authors": _split_list(_pick_csv_col(row_map, ("auteur(s)",), ("auteur",))),
                "adjustedRating": _to_float(_pick_csv_col(row_map, ("note ajustée", "note moyenne", "note")), 8.0),
                "desireScore": max(0.0, min(10.0, _to_float(_pick_csv_col(row_map, ("envie", "desire", "priorité"), ("envie",)), 8.0))),
                "minPlayers": p_min,
                "maxPlayers": p_max,
                "playtimeMin": d_min,
                "playtimeMax": d_max,
                "enriched": bool(mechanics),
            }
        )

    if not wishlist:
        raise ValueError('Aucune ligne valide trouvée dans le CSV Wishlist (colonne "Titre" attendue).')
    return wishlist


async def ingest_myludo_with_fallback(config: dict[str, Any], db: LudoDatabase, force_playwright: bool = False) -> dict[str, Any]:
    """Synchronise MyLudo via Playwright, ou bascule sur les fichiers JSON/CSV de secours."""
    profile_cfg = config.get("profile", {})
    profile_url = str(profile_cfg.get("myludo_url") or "").strip()

    if profile_url and (force_playwright or not db.get_owned_games()):
        try:
            return await scrape_myludo_profile_playwright(profile_url, db)
        except Exception as exc:
            logger.warning("Playwright MyLudo échoué (%s) — tentative secours JSON/CSV.", exc)

    owned_csv_path = Path(profile_cfg.get("fallback_owned_csv", "data/myludo_owned.csv"))
    owned_json_path = Path(profile_cfg.get("fallback_owned_json", "data/myludo_owned.json"))
    wish_path = Path(profile_cfg.get("fallback_wishlist_csv", "data/myludo_wishlist.csv"))

    if not db.get_owned_games():
        if owned_csv_path.exists():
            games = parse_myludo_owned_csv(owned_csv_path.read_text(encoding="utf-8-sig"))
            db.replace_owned_games(games)
        elif owned_json_path.exists():
            games = parse_myludo_owned_json(json.loads(owned_json_path.read_text(encoding="utf-8")))
            db.replace_owned_games(games)
    if wish_path.exists() and not db.get_wishlist_games():
        wishes = parse_myludo_wishlist_csv(wish_path.read_text(encoding="utf-8-sig"))
        db.replace_wishlist_games(wishes)

    return {
        "reachable": bool(db.get_owned_games()),
        "username": profile_cfg.get("username", "umamira-15912"),
        "ownedCount": len(db.get_owned_games()),
        "wishlistCount": len(db.get_wishlist_games()),
        "note": "Données MyLudo chargées depuis la base SQLite locale / fichiers de secours.",
    }
