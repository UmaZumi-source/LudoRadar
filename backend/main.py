"""Point d'entrée LudoRadar (FastAPI + Playwright + SQLite + CLI GitHub Actions & export statique)."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.db import PROJECT_ROOT, LudoDatabase, read_config, write_config
from backend.enrichment import generate_french_ai_recommendation, is_gemini_configured
from backend.myludo_ingestor import (
    ingest_myludo_with_fallback,
    parse_myludo_owned_csv,
    parse_myludo_owned_json,
    parse_myludo_wishlist_csv,
    scrape_myludo_profile_playwright,
)
from backend.notifier import send_alerts
from backend.recommender import build_profile_summary, evaluate_deals, evaluate_upcoming
from backend.scrapers import run_full_live_scan

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("ludoradar")

db = LudoDatabase()

app = FastAPI(
    title="LudoRadar API",
    description="Veille personnelle de jeux de société (MyLudo + Promos France + Futures Sorties)",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def build_dashboard_payload() -> dict[str, Any]:
    config = read_config()
    owned = db.get_owned_games()
    wishlist = db.get_wishlist_games()
    custom_lists = db.get_custom_list_games()
    lowest_prices = db.get_lowest_prices()
    deals, excluded_deals = evaluate_deals(
        db.get_stored_deals(), owned, wishlist, config, custom_lists=custom_lists, lowest_prices=lowest_prices
    )
    upcoming, excluded_upcoming = evaluate_upcoming(
        db.get_stored_upcoming(), owned, wishlist, config, custom_lists=custom_lists
    )
    profile = build_profile_summary(owned, wishlist, config, db, is_gemini_configured())

    return {
        "profile": profile,
        "deals": deals,
        "upcoming": upcoming,
        "config": config,
        "lastScanLogs": db.get_scan_logs(),
        "excludedOwnedCount": excluded_deals + excluded_upcoming,
        "userActions": db.get_user_actions(),
    }


# ---------------- API Routes ----------------


@app.get("/api/dashboard")
async def api_dashboard() -> dict[str, Any]:
    return build_dashboard_payload()


@app.get("/api/library")
async def api_library() -> dict[str, Any]:
    return {
        "owned": db.get_owned_games(),
        "wishlist": db.get_wishlist_games(),
    }


@app.post("/api/scan")
async def api_scan() -> dict[str, Any]:
    config = read_config()
    logs = await run_full_live_scan(config, db)
    payload = build_dashboard_payload()
    payload["lastScanLogs"] = logs
    return payload


@app.get("/api/watch")
async def api_watch() -> dict[str, Any]:
    return await run_watch_pipeline()


@app.post("/api/myludo/sync")
async def api_myludo_sync(request: Request) -> dict[str, Any]:
    body = await request.json()
    profile_url = str(body.get("profileUrl") or "").strip()
    if not profile_url:
        raise HTTPException(status_code=400, detail="URL MyLudo manquante.")
    try:
        result = await scrape_myludo_profile_playwright(profile_url, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur Playwright MyLudo : {exc}") from exc

    config = read_config()
    config["profile"]["myludo_url"] = profile_url
    config["profile"]["username"] = result["username"]
    write_config(config)

    return {**result, "dashboard": build_dashboard_payload()}


@app.post("/api/import/owned")
async def api_import_owned(request: Request) -> dict[str, Any]:
    body = await request.json()
    try:
        if isinstance(body, dict) and isinstance(body.get("csv"), str) and body["csv"].strip():
            games = parse_myludo_owned_csv(body["csv"])
        else:
            raw = body.get("data") if isinstance(body, dict) and "data" in body else body
            games = parse_myludo_owned_json(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.replace_owned_games(games, preserve_enrichment=False)
    return {
        "importedCount": len(games),
        "dashboard": build_dashboard_payload(),
    }


@app.post("/api/import/wishlist")
async def api_import_wishlist(request: Request) -> dict[str, Any]:
    body = await request.json()
    csv_text = str(body.get("csv") or "") if isinstance(body, dict) else ""
    if not csv_text.strip():
        raise HTTPException(status_code=400, detail="Contenu CSV manquant.")
    try:
        wishlist = parse_myludo_wishlist_csv(csv_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.replace_wishlist_games(wishlist, preserve_enrichment=False)
    return {
        "importedCount": len(wishlist),
        "dashboard": build_dashboard_payload(),
    }


@app.put("/api/config")
async def api_update_config(request: Request) -> dict[str, Any]:
    incoming = await request.json()
    current = read_config()

    if isinstance(incoming.get("filters"), dict):
        f_in = incoming["filters"]
        if "min_discount_percent" in f_in:
            current["filters"]["min_discount_percent"] = max(0, min(90, int(f_in["min_discount_percent"])))
        if "max_price_eur" in f_in:
            current["filters"]["max_price_eur"] = max(5, min(500, int(f_in["max_price_eur"])))
        if "min_affinity_alert_percent" in f_in:
            current["filters"]["min_affinity_alert_percent"] = max(50, min(100, int(f_in["min_affinity_alert_percent"])))
        if isinstance(f_in.get("exclude_out_of_stock"), bool):
            current["filters"]["exclude_out_of_stock"] = f_in["exclude_out_of_stock"]
        if isinstance(f_in.get("include_okkazeo_used"), bool):
            current["filters"]["include_okkazeo_used"] = f_in["include_okkazeo_used"]
        if isinstance(f_in.get("french_only"), bool):
            current["filters"]["french_only"] = f_in["french_only"]
        if isinstance(f_in.get("exclude_accessories"), bool):
            current["filters"]["exclude_accessories"] = f_in["exclude_accessories"]

    if isinstance(incoming.get("shops"), dict):
        for key, entry in incoming["shops"].items():
            if key in current["shops"] and isinstance(entry, dict) and isinstance(entry.get("enabled"), bool):
                current["shops"][key]["enabled"] = entry["enabled"]

    if isinstance(incoming.get("notifications"), dict):
        n_in = incoming["notifications"]
        for field in ("notify_on_wishlist", "notify_on_high_affinity", "telegram_enabled", "discord_enabled"):
            if isinstance(n_in.get(field), bool):
                current["notifications"][field] = n_in[field]

    write_config(current)
    return build_dashboard_payload()


@app.post("/api/actions")
async def api_user_action(request: Request) -> dict[str, Any]:
    body = await request.json()
    item_key = str(body.get("itemKey") or "").strip()
    title = str(body.get("title") or "").strip()
    action = str(body.get("action") or "clear").strip().lower()
    if not item_key or action not in ("favorite", "ignored", "clear"):
        raise HTTPException(status_code=400, detail="Action utilisateur invalide.")
    db.set_user_action(item_key, title, action)
    return {"userActions": db.get_user_actions()}


@app.post("/api/ai/explain")
async def api_ai_explain(request: Request) -> dict[str, Any]:
    body = await request.json()
    kind = "upcoming" if body.get("kind") == "upcoming" else "deal"
    item_id = str(body.get("id") or "").strip()
    if not item_id:
        raise HTTPException(status_code=400, detail="Identifiant du jeu manquant.")

    payload = build_dashboard_payload()
    pool = payload["deals"] if kind == "deal" else payload["upcoming"]
    target = next((x for x in pool if x["id"] == item_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Jeu introuvable dans la veille.")

    try:
        enriched = await generate_french_ai_recommendation(
            target["title"],
            target["specs"],
            db.get_owned_games(),
            target["isWishlist"],
            target.get("discountPercent"),
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur IA : {exc}") from exc

    db.save_ai_enrichment(kind, item_id, enriched["matchReason"], enriched["summaryFr"])
    return {**enriched, "dashboard": build_dashboard_payload()}


ALLOWLISTED_DELIVERABLES: list[str] = [
    "config.yaml",
    ".github/workflows/daily_watch.yml",
    "README.md",
    "backend/main.py",
    "backend/myludo_ingestor.py",
    "backend/recommender.py",
    "backend/enrichment.py",
    "backend/scrapers/deals.py",
    "backend/scrapers/upcoming.py",
    "backend/notifier.py",
    "backend/requirements.txt",
]


@app.get("/api/deliverables")
async def api_deliverables() -> dict[str, Any]:
    files: dict[str, str] = {}
    for rel in ALLOWLISTED_DELIVERABLES:
        full = PROJECT_ROOT / rel
        if full.exists():
            files[rel] = full.read_text(encoding="utf-8")
    return {"files": files}


ALLOWED_COVER_HOSTS = {
    "cdn1.philibertnet.com",
    "cdn2.philibertnet.com",
    "cdn3.philibertnet.com",
    "www.philibertnet.com",
    "www.ludum.fr",
    "www.myludo.fr",
    "meeplemalin.fr",
    "www.agorajeux.com",
    "www.knapix.com",
    "ludovox.fr",
}
COVER_CACHE_DIR = PROJECT_ROOT / "data" / "cover_cache"
COVER_CACHE_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/api/cover")
async def api_cover_proxy(url: str) -> Any:
    """Proxy d'images de jaquettes avec allowlist stricte et cache disque local."""
    import hashlib
    from urllib.parse import urlparse
    import httpx
    from fastapi.responses import Response

    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in ALLOWED_COVER_HOSTS:
        raise HTTPException(status_code=400, detail="Domaine d'image non autorisé.")

    cache_key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    meta_file = COVER_CACHE_DIR / f"{cache_key}.ctype"
    data_file = COVER_CACHE_DIR / f"{cache_key}.bin"

    if data_file.exists() and meta_file.exists():
        ctype = meta_file.read_text(encoding="utf-8").strip() or "image/jpeg"
        return Response(
            content=data_file.read_bytes(),
            media_type=ctype,
            headers={"Cache-Control": "public, max-age=86400"},
        )

    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Referer": f"https://{host}/",
    }
    try:
        async with httpx.AsyncClient(headers=headers, timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(url)
            ctype = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            if resp.status_code != 200 or not ctype.startswith("image/"):
                raise HTTPException(status_code=404, detail="Jaquette indisponible.")
            data_file.write_bytes(resp.content)
            meta_file.write_text(ctype, encoding="utf-8")
            return Response(
                content=resp.content,
                media_type=ctype,
                headers={"Cache-Control": "public, max-age=86400"},
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erreur chargement jaquette : {exc}") from exc


# ---------------- Static Frontend Serving ----------------

DIST_DIR = PROJECT_ROOT / "dist"
SRC_ASSETS_DIR = PROJECT_ROOT / "src" / "assets"

if (DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")
if SRC_ASSETS_DIR.exists():
    app.mount("/src/assets", StaticFiles(directory=SRC_ASSETS_DIR), name="src-assets")


@app.get("/{full_path:path}")
async def serve_spa(full_path: str) -> Any:
    if full_path.startswith("api/"):
        return JSONResponse(status_code=404, content={"error": "Endpoint inconnu"})
    candidate = DIST_DIR / full_path
    if full_path and candidate.exists() and candidate.is_file():
        return FileResponse(candidate)
    index_file = DIST_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return JSONResponse(
        status_code=503,
        content={"error": "Frontend non compilé. Lancez `npm run build` puis redémarrez le serveur."},
    )


# ---------------- Pipeline CLI & Export GitHub Pages ----------------


async def export_static_site(payload: dict[str, Any], export_static_dir: Path) -> None:
    import hashlib
    from urllib.parse import urlparse
    import httpx

    export_static_dir.mkdir(parents=True, exist_ok=True)
    if DIST_DIR.exists():
        shutil.copytree(DIST_DIR, export_static_dir, dirs_exist_ok=True)

    covers_out = export_static_dir / "covers"
    covers_out.mkdir(parents=True, exist_ok=True)

    static_payload = json.loads(json.dumps(payload))
    hotlink_hosts = {
        "cdn1.philibertnet.com",
        "cdn2.philibertnet.com",
        "cdn3.philibertnet.com",
        "www.philibertnet.com",
        "www.agorajeux.com",
        "www.ludum.fr",
        "www.le-passe-temps.com",
        "le-passe-temps.com",
        "www.bcd-jeux.fr",
        "files.promojds.fr",
        "promojds.fr",
    }

    async with httpx.AsyncClient(
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
        },
        timeout=10.0,
        follow_redirects=True,
    ) as client:
        for group in ("deals", "upcoming"):
            for item in static_payload.get(group, []):
                specs = item.get("specs") or {}
                fb = str(specs.get("fallbackCoverUrl") or "")
                if fb.startswith("/"):
                    specs["fallbackCoverUrl"] = "." + fb
                c_url = str(specs.get("coverUrl") or "")
                if c_url.startswith("/"):
                    specs["coverUrl"] = "." + c_url
                    continue
                host = (urlparse(c_url).hostname or "").lower()
                if host in hotlink_hosts:
                    h = hashlib.sha1(c_url.encode("utf-8")).hexdigest()
                    cached_bin = COVER_CACHE_DIR / f"{h}.bin"
                    dest = covers_out / f"{h}.jpg"
                    if cached_bin.exists():
                        shutil.copy2(cached_bin, dest)
                        specs["coverUrl"] = f"./covers/{h}.jpg"
                    else:
                        try:
                            r = await client.get(c_url, headers={"Referer": f"https://{host}/"})
                            if r.status_code == 200 and (r.headers.get("content-type") or "").startswith("image/"):
                                dest.write_bytes(r.content)
                                specs["coverUrl"] = f"./covers/{h}.jpg"
                        except Exception:
                            pass

    (export_static_dir / "data.json").write_text(
        json.dumps(static_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("Export statique GitHub Pages généré dans %s/ (avec jaquettes locales)", export_static_dir)


async def run_watch_pipeline(
    sync_myludo: bool = False,
    export_static_dir: Path | None = None,
) -> dict[str, Any]:
    config = read_config()
    if sync_myludo or not db.get_owned_games():
        logger.info("Synchronisation MyLudo en cours (%s)…", config["profile"]["myludo_url"])
        await ingest_myludo_with_fallback(config, db, force_playwright=sync_myludo)

    logger.info("Lancement de la veille modulaire (Promos + Futures Sorties + Cache SQLite)…")
    await run_full_live_scan(config, db)

    payload = build_dashboard_payload()
    alerts_sent = await send_alerts(payload["deals"], payload["upcoming"], config, db)
    payload["alertsSent"] = alerts_sent

    if export_static_dir:
        await export_static_site(payload, export_static_dir)

    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="LudoRadar — Veille personnelle de jeux de société (France)")
    parser.add_argument("--run-once", action="store_true", help="Exécute une passe complète de veille et quitte")
    parser.add_argument("--sync-myludo", action="store_true", help="Force la synchronisation Playwright du profil MyLudo")
    parser.add_argument("--export-static", type=Path, default=None, help="Répertoire d'export statique GitHub Pages (ex: docs/)")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "3000")), help="Port du serveur FastAPI")
    args = parser.parse_args()

    if args.run_once or args.sync_myludo:
        result = asyncio.run(
            run_watch_pipeline(
                sync_myludo=args.sync_myludo or not db.get_owned_games(),
                export_static_dir=args.export_static,
            )
        )
        logger.info(
            "Veille terminée : %d jeux possédés, %d wishlist, %d promos, %d futures sorties, %d doublons exclus, %d alertes envoyées.",
            result["profile"]["ownedCount"],
            result["profile"]["wishlistCount"],
            len(result["deals"]),
            len(result["upcoming"]),
            result["excludedOwnedCount"],
            result.get("alertsSent", 0),
        )
    elif args.export_static:
        payload = build_dashboard_payload()
        asyncio.run(export_static_site(payload, args.export_static))
    else:
        import uvicorn

        uvicorn.run("backend.main:app", host="0.0.0.0", port=args.port, reload=False)


if __name__ == "__main__":
    main()
