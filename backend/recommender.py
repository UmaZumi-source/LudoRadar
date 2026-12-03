"""Moteur de profilage, d'exclusion stricte (EAN/titre), de détection d'extensions et de scoring 0-100%."""
from __future__ import annotations

import json
import re
from typing import Any

from backend.db import LudoDatabase
from backend.scrapers.common import (
    get_free_shipping_eur,
    is_accessory_title,
    is_english_vo_title,
    normalize_key,
    normalize_title_strict,
)


def build_library_index(
    owned: list[dict[str, Any]],
    wishlist: list[dict[str, Any]],
    custom_lists: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Pré-indexe la ludothèque, la wishlist et les listes personnalisées MyLudo en O(N)."""
    owned_eans: set[str] = set()
    owned_norms: set[str] = set()
    owned_bases: list[tuple[str, str, str]] = []

    for g in owned:
        clean_ean = re.sub(r"\D", "", g.get("ean") or "")
        if len(clean_ean) >= 8:
            owned_eans.add(clean_ean)
        norm = normalize_title_strict(g["title"])
        if norm:
            owned_norms.add(norm)
            if g.get("gameType", "basegame") == "basegame":
                owned_bases.append((g["title"], norm, g["title"].lower().strip()))

    owned_bases.sort(key=lambda x: len(x[1]), reverse=True)

    wish_by_ean: dict[str, dict[str, Any]] = {}
    wish_by_norm: dict[str, dict[str, Any]] = {}
    wish_bases: list[tuple[str, str, str]] = []

    for w in wishlist:
        clean_ean = re.sub(r"\D", "", w.get("ean") or "")
        if len(clean_ean) >= 8:
            wish_by_ean[clean_ean] = w
        norm = normalize_title_strict(w["title"])
        if norm:
            wish_by_norm[norm] = w
            wish_bases.append((w["title"], norm, w["title"].lower().strip()))

    wish_bases.sort(key=lambda x: len(x[1]), reverse=True)

    custom_by_norm: dict[str, str] = {}
    for cl in custom_lists or []:
        norm = normalize_title_strict(cl.get("title") or "")
        if norm and norm not in custom_by_norm:
            custom_by_norm[norm] = str(cl.get("listTitle") or "Liste MyLudo")

    return {
        "owned_eans": owned_eans,
        "owned_norms": owned_norms,
        "owned_bases": owned_bases,
        "wish_by_ean": wish_by_ean,
        "wish_by_norm": wish_by_norm,
        "wish_bases": wish_bases,
        "custom_by_norm": custom_by_norm,
    }


def is_already_owned(
    title: str,
    ean: str | None,
    owned: list[dict[str, Any]],
    index: dict[str, Any] | None = None,
) -> bool:
    """Exclusion stricte : correspondance EAN en priorité, puis titre normalisé."""
    idx = index or build_library_index(owned, [])
    clean_ean = re.sub(r"\D", "", ean or "")
    if len(clean_ean) >= 8 and clean_ean in idx["owned_eans"]:
        return True
    norm = normalize_title_strict(title)
    return bool(norm and norm in idx["owned_norms"])


def find_wishlist_match(
    title: str,
    ean: str | None,
    wishlist: list[dict[str, Any]],
    index: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    idx = index or build_library_index([], wishlist)
    clean_ean = re.sub(r"\D", "", ean or "")
    if len(clean_ean) >= 8 and clean_ean in idx["wish_by_ean"]:
        return idx["wish_by_ean"][clean_ean]
    norm = normalize_title_strict(title)
    if norm and norm in idx["wish_by_norm"]:
        return idx["wish_by_norm"][norm]
    return None


def detect_expansion(
    title: str,
    owned: list[dict[str, Any]],
    wishlist: list[dict[str, Any]],
    index: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Détecte si un titre est une extension et vérifie si le jeu de base est possédé ou en wishlist."""
    idx = index or build_library_index(owned, wishlist)
    lower = title.lower()
    explicit_ext = bool(
        re.search(
            r"\b(extension|expansion|ext\.|promo|pack scénario|pack héros|pack heros|scénarios|boîte d'extension|boite d'extension|add-on)\b",
            lower,
        )
    )
    title_norm = normalize_title_strict(title)
    standalone_guard = bool(re.search(r"\b(duel|insurrection|catacombes|legacy|kids|junior|express)\b", lower)) and not explicit_ext
    ascii_title = re.sub(r"\s+", " ", lower).strip()

    def _matches_base(base_norm: str, base_lower: str) -> bool:
        if title_norm == base_norm:
            return False
        if explicit_ext:
            return len(base_norm) >= 5 and (title_norm.startswith(base_norm + " ") or base_norm in title_norm)
        if len(base_norm) < 8:
            return False
        if not ascii_title.startswith(base_lower):
            return False
        rest = ascii_title[len(base_lower):].lstrip()
        return bool(rest) and rest[0] in (":", "-", "–")

    if not standalone_guard:
        for raw_base, base_norm, base_lower in idx["owned_bases"]:
            if _matches_base(base_norm, base_lower):
                return {
                    "isExpansion": True,
                    "baseGameTitle": raw_base,
                    "baseGameStatus": "owned",
                }

        for raw_base, base_norm, base_lower in idx["wish_bases"]:
            if _matches_base(base_norm, base_lower):
                return {
                    "isExpansion": True,
                    "baseGameTitle": raw_base,
                    "baseGameStatus": "wishlist",
                }

    if explicit_ext:
        base_guess = re.split(r"[:–-]", title)[0].strip()
        return {
            "isExpansion": True,
            "baseGameTitle": base_guess if len(base_guess) >= 3 else None,
            "baseGameStatus": "unknown",
        }

    return {"isExpansion": False, "baseGameStatus": "unknown"}


def build_taste_vector(owned: list[dict[str, Any]], wishlist: list[dict[str, Any]]) -> dict[str, Any]:
    """Construit le vecteur de préférences pondéré (mécaniques, thèmes, auteurs, éditeurs, joueurs, durée)."""
    mechanics: dict[str, dict[str, Any]] = {}
    themes: dict[str, dict[str, Any]] = {}
    authors: dict[str, dict[str, Any]] = {}
    publishers: dict[str, dict[str, Any]] = {}

    def add_facets(bucket: dict[str, dict[str, Any]], values: list[str], weight: float, game_title: str) -> None:
        for raw in values or []:
            label = str(raw).strip()
            if not label or label.lower() in ("jeu de société moderne", "non précisé"):
                continue
            if label in bucket:
                bucket[label]["weight"] += weight
                bucket[label]["count"] += 1
            else:
                bucket[label] = {"weight": weight, "count": 1, "topGame": game_title}

    solo_count = 0
    two_player_count = 0
    total_max = 0
    total_dur = 0
    dur_samples = 0

    for g in owned:
        w = max(0.45, float(g.get("adjustedRating", 7.8)) / 10.0)
        add_facets(mechanics, g.get("mechanics", []), w, g["title"])
        add_facets(themes, g.get("themes", []), w, g["title"])
        add_facets(authors, g.get("authors", []), w, g["title"])
        add_facets(publishers, g.get("publishers", []), w, g["title"])
        if int(g.get("minPlayers", 2)) <= 1:
            solo_count += 1
        if int(g.get("minPlayers", 2)) <= 2 <= int(g.get("maxPlayers", 4)):
            two_player_count += 1
        total_max += min(int(g.get("maxPlayers", 4)), 6)
        tmax = int(g.get("playtimeMax", 0))
        if 5 <= tmax <= 300:
            total_dur += tmax
            dur_samples += 1

    # La wishlist exprime des goûts recherchés (poids 0.7x pondéré par Envie)
    for w_item in wishlist:
        w = max(0.35, (float(w_item.get("desireScore", 7.5)) / 10.0) * 0.7)
        add_facets(mechanics, w_item.get("mechanics", []), w, w_item["title"])
        add_facets(themes, w_item.get("themes", []), w, w_item["title"])
        add_facets(authors, w_item.get("authors", []), w, w_item["title"])
        add_facets(publishers, w_item.get("publishers", []), w, w_item["title"])

    denom = max(1, len(owned))
    return {
        "mechanics": mechanics,
        "themes": themes,
        "authors": authors,
        "publishers": publishers,
        "soloRatio": solo_count / denom,
        "twoPlayerRatio": two_player_count / denom,
        "avgMaxPlayers": total_max / denom,
        "avgDuration": (total_dur / dur_samples) if dur_samples else 45.0,
    }


def _top_facets(bucket: dict[str, dict[str, Any]], limit: int = 6) -> list[dict[str, Any]]:
    ranked = sorted(bucket.items(), key=lambda kv: kv[1]["weight"], reverse=True)[:limit]
    return [
        {"name": name, "weight": round(data["weight"], 1), "count": data["count"]}
        for name, data in ranked
    ]


def _lookup_facet(bucket: dict[str, dict[str, Any]], candidate: str) -> dict[str, Any] | None:
    norm_c = normalize_key(candidate)
    if not norm_c or len(norm_c) < 3:
        return None
    for k, v in bucket.items():
        norm_k = normalize_key(k)
        if norm_k == norm_c or (len(norm_c) >= 5 and (norm_k in norm_c or norm_c in norm_k)):
            return {"key": k, "weight": v["weight"], "topGame": v["topGame"]}
    return None


def score_candidate(
    title: str,
    ean: str | None,
    specs: dict[str, Any],
    vector: dict[str, Any],
    owned: list[dict[str, Any]],
    wishlist: list[dict[str, Any]],
    config: dict[str, Any],
    ai_explanation: str | None = None,
    index: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Calcule le score d'affinité (0-100 %), le statut wishlist, l'alerte extension et la justification VF."""
    scoring_cfg = config.get("scoring", {})
    weights = scoring_cfg.get("weights", {})
    w_mech = float(weights.get("mechanics", 0.42))
    w_theme = float(weights.get("themes", 0.18))
    w_author = float(weights.get("authors", 0.20))
    w_pub = float(weights.get("publishers", 0.12))
    w_players = float(weights.get("player_count", 0.08))

    wish_match = find_wishlist_match(title, ean, wishlist, index=index)
    expansion = detect_expansion(title, owned, wishlist, index=index)

    reasons: list[str] = []

    # 1. Mécaniques
    mech_hits: list[dict[str, Any]] = []
    for m in specs.get("mechanics", []):
        hit = _lookup_facet(vector["mechanics"], m)
        if hit and hit["key"] not in [h["key"] for h in mech_hits]:
            mech_hits.append(hit)
    mech_score = min(1.0, sum(min(1.0, h["weight"] / 2.5) for h in mech_hits) / 1.5) if mech_hits else 0.18

    # 2. Thèmes
    theme_hits: list[dict[str, Any]] = []
    for t in specs.get("themes", []):
        hit = _lookup_facet(vector["themes"], t)
        if hit and hit["key"] not in [h["key"] for h in theme_hits]:
            theme_hits.append(hit)
    theme_score = min(1.0, sum(min(1.0, h["weight"] / 2.0) for h in theme_hits) / 1.3) if theme_hits else 0.15

    # 3. Auteurs
    author_hit = None
    for a in specs.get("authors", []):
        hit = _lookup_facet(vector["authors"], a)
        if hit:
            author_hit = hit
            break
    author_score = 1.0 if author_hit else 0.12

    # 4. Éditeurs
    pub_hit = None
    for p in specs.get("publishers", []):
        hit = _lookup_facet(vector["publishers"], p)
        if hit:
            pub_hit = hit
            break
    pub_score = 0.9 if pub_hit else 0.15

    # 5. Format joueurs & durée
    min_p = int(specs.get("minPlayers", 2))
    max_p = int(specs.get("maxPlayers", 4))
    player_score = 0.50
    if min_p <= 1 and vector["soloRatio"] >= 0.25:
        player_score += 0.22
    if min_p <= 2 <= max_p and vector["twoPlayerRatio"] >= 0.55:
        player_score += 0.18
    # Affinité durée de partie par rapport à la moyenne de la ludothèque
    game_dur = (int(specs.get("minDuration", 30)) + int(specs.get("maxDuration", 45))) / 2.0
    if abs(game_dur - float(vector.get("avgDuration", 45.0))) <= 25:
        player_score += 0.12
    player_score = min(1.0, player_score)

    raw_ratio = (
        mech_score * w_mech
        + theme_score * w_theme
        + author_score * w_author
        + pub_score * w_pub
        + player_score * w_players
    )

    # Bonus qualité BGG (si disponible sur Meeple Malin / BGG)
    bgg_rating = specs.get("bggRating")
    bgg_bonus = 0
    if isinstance(bgg_rating, (int, float)) and bgg_rating >= 7.0:
        bgg_bonus = min(10, int(round((bgg_rating - 6.8) * 5)))

    # Bonus extension pour jeu de base possédé !
    ext_bonus = 18 if (expansion["isExpansion"] and expansion["baseGameStatus"] == "owned") else 0

    # Match sur une liste personnalisée MyLudo (ex. "Vus sur les retours du FIJ 2026")
    custom_list_name = None
    if index and index.get("custom_by_norm"):
        norm_t = normalize_title_strict(title)
        custom_list_name = index["custom_by_norm"].get(norm_t)
    custom_bonus = 14 if custom_list_name else 0

    if wish_match:
        desire = float(wish_match.get("desireScore", 8.0))
        base_wish = float(scoring_cfg.get("wishlist_base_score", 88))
        mult = float(scoring_cfg.get("wishlist_desire_multiplier", 1.2))
        affinity = int(min(100, max(88, round(base_wish + desire * mult))))
        reasons.append(f"Dans votre Wishlist MyLudo (Envie {desire:g}/10)")
    else:
        affinity = int(min(97, max(44, round(38 + raw_ratio * 58 + bgg_bonus + ext_bonus + custom_bonus))))

    if custom_list_name:
        reasons.insert(0, f"Repéré dans votre liste « {custom_list_name} »")

    if expansion["isExpansion"] and expansion["baseGameStatus"] == "owned":
        reasons.append(f"Extension directe de votre jeu {expansion['baseGameTitle']}")
    elif expansion["isExpansion"] and expansion["baseGameStatus"] == "wishlist":
        reasons.append(f"Extension pour {expansion['baseGameTitle']} (dans votre wishlist)")

    if author_hit:
        reasons.append(f"Par {author_hit['key']} ({author_hit['topGame']})")

    if mech_hits:
        top_m = mech_hits[0]
        if len(mech_hits) >= 2:
            reasons.append(f"Mécaniques {top_m['key']} & {mech_hits[1]['key']} proches de {top_m['topGame']}")
        else:
            reasons.append(f"Mécanique {top_m['key']} proche de {top_m['topGame']}")

    if pub_hit and len(reasons) < 2:
        reasons.append(f"Édité par {pub_hit['key']} ({pub_hit['topGame']})")

    if theme_hits and len(reasons) < 2:
        reasons.append(f"Thème {theme_hits[0]['key']} apprécié dans votre ludothèque")

    if not reasons:
        if isinstance(bgg_rating, (int, float)) and bgg_rating >= 7.3:
            reasons.append(f"Très bien noté sur BGG ({bgg_rating:.1f}/10) au format {specs.get('playersLabel', '2 – 4 joueurs')}")
        else:
            reasons.append(f"Format {specs.get('playersLabel', '2 – 4 joueurs')} compatible avec vos habitudes de jeu")

    match_reason = ai_explanation or " · ".join(reasons[:2])

    return {
        "isWishlist": bool(wish_match),
        "wishlistDesire": float(wish_match["desireScore"]) if wish_match else None,
        "customListName": custom_list_name,
        "affinityScore": affinity,
        "matchReason": match_reason,
        "aiEnhanced": bool(ai_explanation),
        "expansion": expansion,
    }


def build_profile_summary(
    owned: list[dict[str, Any]],
    wishlist: list[dict[str, Any]],
    config: dict[str, Any],
    db: LudoDatabase,
    ai_available: bool,
) -> dict[str, Any]:
    vector = build_taste_vector(owned, wishlist)
    preferred_parts: list[str] = []
    if vector["soloRatio"] >= 0.25:
        preferred_parts.append("Solo")
    if vector["twoPlayerRatio"] >= 0.55:
        preferred_parts.append("2 joueurs")
    preferred_parts.append(f"jusqu'à {max(4, round(vector['avgMaxPlayers']))} joueurs")

    custom_games = db.get_custom_list_games()
    custom_lists_summary: dict[str, int] = {}
    for cg in custom_games:
        t = cg["listTitle"]
        custom_lists_summary[t] = custom_lists_summary.get(t, 0) + 1

    return {
        "myludoProfileUrl": config.get("profile", {}).get("myludo_url", ""),
        "username": db.get_meta("myludo_display_name") or config.get("profile", {}).get("username", "umamira-15912"),
        "avatarUrl": db.get_meta("myludo_avatar") or "",
        "ownedCount": len(owned),
        "wishlistCount": len(wishlist),
        "customLists": [{"title": k, "count": v} for k, v in custom_lists_summary.items()],
        "topMechanics": _top_facets(vector["mechanics"], 6),
        "topThemes": _top_facets(vector["themes"], 5),
        "topAuthors": _top_facets(vector["authors"], 4),
        "topPublishers": _top_facets(vector["publishers"], 4),
        "preferredPlayers": " · ".join(preferred_parts),
        "lastScanAt": db.get_meta("last_scan_at") or "",
        "aiAvailable": ai_available,
        "cacheEntriesCount": db.get_cache_count(),
    }


def evaluate_deals(
    raw_rows: list[dict[str, Any]],
    owned: list[dict[str, Any]],
    wishlist: list[dict[str, Any]],
    config: dict[str, Any],
    custom_lists: list[dict[str, Any]] | None = None,
    lowest_prices: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    vector = build_taste_vector(owned, wishlist)
    lib_index = build_library_index(owned, wishlist, custom_lists)
    filters = config.get("filters", {})
    shops_cfg = config.get("shops", {})
    min_disc = int(filters.get("min_discount_percent", 15))
    max_price = float(filters.get("max_price_eur", 95))
    exclude_oos = bool(filters.get("exclude_out_of_stock", True))
    include_used = bool(filters.get("include_okkazeo_used", True))
    french_only = bool(filters.get("french_only", True))
    exclude_acc = bool(filters.get("exclude_accessories", True))

    excluded_owned = 0
    grouped_by_title: dict[str, dict[str, Any]] = {}
    price_map = lowest_prices or {}

    for row in raw_rows:
        source = row["source"]
        if source in shops_cfg and not shops_cfg[source].get("enabled", True):
            continue
        if row["condition"] == "occasion" and not include_used:
            continue
        if exclude_oos and not row["in_stock"]:
            continue

        specs = json.loads(row["specs_json"])
        if row.get("ai_summary"):
            specs["summaryFr"] = row["ai_summary"]

        if french_only and is_english_vo_title(row["title"], str(specs.get("language") or "")):
            continue
        if exclude_acc and is_accessory_title(row["title"]):
            continue

        if is_already_owned(row["title"], row.get("ean"), owned, index=lib_index):
            excluded_owned += 1
            continue

        scored = score_candidate(
            row["title"],
            row.get("ean"),
            specs,
            vector,
            owned,
            wishlist,
            config,
            ai_explanation=row.get("ai_explanation"),
            index=lib_index,
        )

        # Les jeux Wishlist / listes personnalisées passent même sous les seuils
        if not scored["isWishlist"] and not scored.get("customListName"):
            if int(row["discount_percent"]) < min_disc or float(row["promo_price"]) > max_price:
                continue

        norm_title = normalize_title_strict(row["title"])
        promo_price = float(row["promo_price"])
        hist = price_map.get(norm_title)
        lowest_seen = float(hist["minPrice"]) if hist else promo_price
        is_lowest = bool(hist and hist["count"] >= 2 and promo_price <= lowest_seen + 0.01)

        candidate = {
            "id": row["id"],
            "title": row["title"],
            "ean": row.get("ean") or "",
            "shop": row["shop"],
            "promoPrice": promo_price,
            "originalPrice": float(row["original_price"]),
            "discountPercent": int(row["discount_percent"]),
            "condition": row["condition"],
            "inStock": bool(row["in_stock"]),
            "url": row["url"],
            "source": source,
            "scrapedAt": row["scraped_at"],
            "freeShippingEur": get_free_shipping_eur(row["shop"]),
            "lowestSeenPrice": lowest_seen,
            "isLowestPrice": is_lowest,
            "otherOffers": list(specs.get("otherOffers") or []),
            "specs": specs,
            **scored,
        }

        # Regrouper les offres multi-boutiques pour un même jeu en gardant le meilleur prix
        existing = grouped_by_title.get(norm_title)
        if not existing:
            grouped_by_title[norm_title] = candidate
        else:
            if candidate["promoPrice"] < existing["promoPrice"]:
                alt_offer = {"shop": existing["shop"], "price": existing["promoPrice"], "url": existing["url"]}
                merged_others = candidate["otherOffers"] + existing["otherOffers"] + [alt_offer]
                dedup_others = []
                seen_s = {candidate["shop"].lower()}
                for o in merged_others:
                    sk = str(o.get("shop") or "").lower()
                    if sk and sk not in seen_s:
                        seen_s.add(sk)
                        dedup_others.append(o)
                candidate["otherOffers"] = dedup_others[:4]
                grouped_by_title[norm_title] = candidate
            elif candidate["shop"].lower() != existing["shop"].lower():
                seen_s = {existing["shop"].lower()} | {str(o.get("shop") or "").lower() for o in existing["otherOffers"]}
                if candidate["shop"].lower() not in seen_s:
                    existing["otherOffers"].append(
                        {"shop": candidate["shop"], "price": candidate["promoPrice"], "url": candidate["url"]}
                    )

    evaluated = list(grouped_by_title.values())
    evaluated.sort(
        key=lambda d: (
            not d["isWishlist"],
            not bool(d.get("customListName")),
            -(d["wishlistDesire"] or 0),
            -d["affinityScore"],
            -d["discountPercent"],
        )
    )
    return evaluated, excluded_owned


def evaluate_upcoming(
    raw_rows: list[dict[str, Any]],
    owned: list[dict[str, Any]],
    wishlist: list[dict[str, Any]],
    config: dict[str, Any],
    custom_lists: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    vector = build_taste_vector(owned, wishlist)
    lib_index = build_library_index(owned, wishlist, custom_lists)
    filters = config.get("filters", {})
    shops_cfg = config.get("shops", {})
    french_only = bool(filters.get("french_only", True))
    exclude_acc = bool(filters.get("exclude_accessories", True))

    excluded_owned = 0
    seen_titles: set[str] = set()
    evaluated: list[dict[str, Any]] = []

    for row in raw_rows:
        source = row["source"]
        if source in shops_cfg and not shops_cfg[source].get("enabled", True):
            continue

        specs = json.loads(row["specs_json"])
        if row.get("ai_summary"):
            specs["summaryFr"] = row["ai_summary"]

        if french_only and is_english_vo_title(row["title"], str(specs.get("language") or "")):
            continue
        if exclude_acc and is_accessory_title(row["title"]):
            continue

        if is_already_owned(row["title"], row.get("ean"), owned, index=lib_index):
            excluded_owned += 1
            continue

        dedup_key = normalize_title_strict(row["title"])
        if dedup_key in seen_titles:
            continue
        seen_titles.add(dedup_key)

        scored = score_candidate(
            row["title"],
            row.get("ean"),
            specs,
            vector,
            owned,
            wishlist,
            config,
            ai_explanation=row.get("ai_explanation"),
            index=lib_index,
        )

        evaluated.append(
            {
                "id": row["id"],
                "title": row["title"],
                "ean": row.get("ean") or "",
                "releaseDate": row["release_date"],
                "releaseDateSort": row["release_date_sort"],
                "publisher": row["publisher"],
                "preorderPrice": float(row["preorder_price"]) if row.get("preorder_price") is not None else None,
                "shop": row["shop"],
                "freeShippingEur": get_free_shipping_eur(row["shop"]),
                "url": row["url"],
                "source": source,
                "scrapedAt": row["scraped_at"],
                "specs": specs,
                **scored,
            }
        )

    evaluated.sort(
        key=lambda u: (
            not u["isWishlist"],
            not bool(u.get("customListName")),
            -(u["wishlistDesire"] or 0),
            -u["affinityScore"],
            u["releaseDateSort"],
        )
    )
    return evaluated, excluded_owned
