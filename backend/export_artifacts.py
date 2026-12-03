"""Génère les artefacts HTML autonomes (LudoRadar.html & LudoRadar_Inline.html) avec jaquettes WebP embarquées."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image

from backend.db import PROJECT_ROOT, LudoDatabase, read_config
from backend.recommender import build_profile_summary, evaluate_deals, evaluate_upcoming

COVER_CACHE = PROJECT_ROOT / "data" / "cover_cache"


def _img_bytes_to_webp_uri(raw_bytes: bytes, max_dim: int = 250, quality: int = 74) -> str:
    im = Image.open(io.BytesIO(raw_bytes))
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGB")
    im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="WEBP", quality=quality, method=4)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/webp;base64,{b64}"


def export_html_artifacts(artifact_dir: Path, limit_real_covers: int = 24) -> dict[str, int]:
    db = LudoDatabase()
    cfg = read_config()
    owned = db.get_owned_games()
    wishlist = db.get_wishlist_games()
    custom_lists = db.get_custom_list_games()
    lowest_prices = db.get_lowest_prices()
    deals, ex_d = evaluate_deals(
        db.get_stored_deals(), owned, wishlist, cfg, custom_lists=custom_lists, lowest_prices=lowest_prices
    )
    upcoming, ex_u = evaluate_upcoming(
        db.get_stored_upcoming(), owned, wishlist, cfg, custom_lists=custom_lists
    )
    profile = build_profile_summary(owned, wishlist, cfg, db, False)

    client = httpx.Client(
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
        },
        timeout=10.0,
        follow_redirects=True,
    )

    uri_cache: dict[str, str] = {}

    def resolve_uri(url: str, max_dim: int = 250) -> str | None:
        if not url:
            return None
        if url in uri_cache:
            return uri_cache[url]
        if url.startswith("/src/assets/"):
            p = PROJECT_ROOT / url.lstrip("/")
            if p.exists():
                uri = _img_bytes_to_webp_uri(p.read_bytes(), max_dim=max_dim, quality=72)
                uri_cache[url] = uri
                return uri
            return None
        h = hashlib.sha1(url.encode("utf-8")).hexdigest()
        cached_bin = COVER_CACHE / f"{h}.bin"
        if cached_bin.exists():
            try:
                uri = _img_bytes_to_webp_uri(cached_bin.read_bytes(), max_dim=max_dim, quality=74)
                uri_cache[url] = uri
                return uri
            except Exception:
                pass
        try:
            host = urlparse(url).hostname or ""
            r = client.get(url, headers={"Referer": f"https://{host}/"})
            if r.status_code == 200 and (r.headers.get("content-type") or "").startswith("image/"):
                COVER_CACHE.mkdir(parents=True, exist_ok=True)
                cached_bin.write_bytes(r.content)
                (COVER_CACHE / f"{h}.ctype").write_text(
                    (r.headers.get("content-type") or "image/jpeg").split(";")[0].strip(), encoding="utf-8"
                )
                uri = _img_bytes_to_webp_uri(r.content, max_dim=max_dim, quality=74)
                uri_cache[url] = uri
                return uri
        except Exception:
            pass
        return None

    fallback_map: dict[str, str] = {}
    for p in (PROJECT_ROOT / "src" / "assets" / "images").glob("*.jpg"):
        key = f"/src/assets/images/{p.name}"
        uri = resolve_uri(key, max_dim=250)
        if uri:
            fallback_map[key] = uri

    profile["avatarDataUri"] = resolve_uri(profile.get("avatarUrl") or "", max_dim=72) or ""

    uri_to_id: dict[str, str] = {}
    images: dict[str, str] = {}
    counter = 0

    def intern(uri: str) -> str:
        nonlocal counter
        if not uri:
            return ""
        if uri not in uri_to_id:
            counter += 1
            k = f"img_{counter}"
            uri_to_id[uri] = k
            images[k] = uri
        return uri_to_id[uri]

    def pack(items: list[dict]) -> list[dict]:
        out = []
        default_fb = next(iter(fallback_map.values()), "")
        for idx, it in enumerate(items):
            cp = json.loads(json.dumps(it))
            fb_key = cp["specs"].get("fallbackCoverUrl", "")
            real_uri = resolve_uri(cp["specs"].get("coverUrl", ""), max_dim=250) if idx < limit_real_covers else None
            cp["specs"]["imgRef"] = intern(real_uri or fallback_map.get(fb_key, default_fb))
            cp["specs"].pop("coverUrl", None)
            cp["specs"].pop("fallbackCoverUrl", None)
            out.append(cp)
        return out

    packed_deals = pack(deals)
    packed_upcoming = pack(upcoming)

    full_payload = {
        "profile": profile,
        "deals": packed_deals,
        "upcoming": packed_upcoming,
        "excludedOwnedCount": ex_d + ex_u,
        "lastScanLogs": db.get_scan_logs(),
        "ownedSample": [
            {
                "id": g["id"],
                "title": g["title"],
                "ean": g["ean"],
                "mechanics": g["mechanics"][:4],
                "authors": g["authors"][:2],
                "publishers": g["publishers"][:2],
                "adjustedRating": g["adjustedRating"],
            }
            for g in owned[:200]
        ],
        "wishlist": [
            {
                "id": w["id"],
                "title": w["title"],
                "ean": w["ean"],
                "mechanics": w["mechanics"][:4],
                "authors": w["authors"][:2],
                "publishers": w["publishers"][:2],
                "desireScore": w["desireScore"],
            }
            for w in wishlist
        ],
        "config": cfg,
        "images": images,
    }

    inline_payload = {
        "images": images,
        "deals": [
            {
                "title": d["title"],
                "shop": d["shop"],
                "promoPrice": d["promoPrice"],
                "discountPercent": d["discountPercent"],
                "affinityScore": d["affinityScore"],
                "isWishlist": d["isWishlist"],
                "customListName": d.get("customListName"),
                "isLowestPrice": d.get("isLowestPrice", False),
                "matchReason": d["matchReason"],
                "url": d["url"],
                "imgRef": d["specs"]["imgRef"],
            }
            for d in packed_deals
        ],
        "upcoming": [
            {
                "title": u["title"],
                "shop": u["shop"].replace(" (Précommande)", ""),
                "releaseDate": u["releaseDate"],
                "preorderPrice": u["preorderPrice"],
                "affinityScore": u["affinityScore"],
                "isWishlist": u["isWishlist"],
                "customListName": u.get("customListName"),
                "matchReason": u["matchReason"],
                "url": u["url"],
                "imgRef": u["specs"]["imgRef"],
            }
            for u in packed_upcoming
        ],
    }

    client.close()

    def splice_script(html_file: Path, script_id: str, payload_obj: dict) -> None:
        html = html_file.read_text(encoding="utf-8")
        safe_json = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        pattern = rf'(<script id="{re.escape(script_id)}" type="application/json">).*?(</script>)'
        updated, count = re.subn(pattern, lambda m: f"{m.group(1)}{safe_json}{m.group(2)}", html, count=1, flags=re.DOTALL)
        if count != 1:
            raise RuntimeError(f"Script tag {script_id} introuvable dans {html_file}")
        html_file.write_text(updated, encoding="utf-8")

    splice_script(artifact_dir / "LudoRadar.html", "ludoradar-data", full_payload)
    splice_script(artifact_dir / "LudoRadar_Inline.html", "inline-data", inline_payload)

    custom_hits_deals = [d["title"] for d in packed_deals if d.get("customListName")]
    custom_hits_up = [u["title"] for u in packed_upcoming if u.get("customListName")]

    return {
        "owned": len(owned),
        "wishlist": len(wishlist),
        "custom_list_games": len(custom_lists),
        "deals": len(packed_deals),
        "upcoming": len(packed_upcoming),
        "excluded": ex_d + ex_u,
        "images": len(images),
        "custom_hits_deals": custom_hits_deals,
        "custom_hits_upcoming": custom_hits_up,
        "multi_shop_deals": sum(1 for d in packed_deals if d.get("otherOffers")),
        "top_deals": [
            {
                "title": d["title"],
                "shop": d["shop"],
                "promoPrice": d["promoPrice"],
                "discountPercent": d["discountPercent"],
                "affinityScore": d["affinityScore"],
                "isWishlist": d["isWishlist"],
                "customListName": d.get("customListName"),
                "otherOffersCount": len(d.get("otherOffers") or []),
            }
            for d in packed_deals[:5]
        ],
        "top_upcoming": [
            {
                "title": u["title"],
                "shop": u["shop"],
                "releaseDate": u["releaseDate"],
                "affinityScore": u["affinityScore"],
                "isWishlist": u["isWishlist"],
                "customListName": u.get("customListName"),
            }
            for u in packed_upcoming[:5]
        ],
    }


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1])
    stats = export_html_artifacts(target)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
