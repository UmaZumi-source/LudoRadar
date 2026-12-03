import asyncio
import os
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import httpx
from playwright.async_api import async_playwright


BROWSER_PROFILE_DIR = Path(__file__).resolve().parent.parent / "browser_profile"


@dataclass
class FetchResult:
    ok: bool
    status_code: int
    method_used: str  # "rss_feed" | "http_standard" | "playwright_local" | "blocked"
    content: str = ""
    error: Optional[str] = None


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache",
}


def _is_challenge_page(html: str) -> bool:
    """Détecte une page d'attente anti-bot ou un CAPTCHA."""
    markers = (
        "cf-browser-verification",
        "challenge-platform",
        "Just a moment...",
        "Enable JavaScript and cookies to continue",
        "captcha",
    )
    snippet = html[:4000].lower()
    return any(m.lower() in snippet for m in markers)


async def fetch_with_fallbacks(
    url: str,
    rss_candidates: Optional[list[str]] = None,
    use_playwright_fallback: Optional[bool] = None,
    min_delay: float = 2.0,
    max_delay: float = 4.5,
) -> FetchResult:
    """
    Tente plusieurs méthodes propres et progressives pour lire une source :
    1. Flux RSS / Atom / JSON connus (si renseignés dans config.yaml)
    2. Requête HTTP standard avec en-têtes navigateur et gestion du backoff (429)
    3. Rendu navigateur réel via Playwright avec profil persistant (browser_profile/)
       et visite préalable de la racine du domaine (activé en local, désactivé sur GitHub Actions)
    """
    if use_playwright_fallback is None:
        use_playwright_fallback = os.getenv("GITHUB_ACTIONS", "").lower() != "true"

    # Pause aléatoire pour éviter le rate-limiting
    await asyncio.sleep(random.uniform(min_delay, max_delay))

    async with httpx.AsyncClient(
        headers=DEFAULT_HEADERS,
        follow_redirects=True,
        timeout=20.0,
    ) as client:
        # --- Étape 1 : Flux structurés (RSS / Sitemap / JSON) ---
        for feed_url in rss_candidates or []:
            try:
                resp = await client.get(feed_url)
                if resp.status_code == 200 and len(resp.text) > 200 and not _is_challenge_page(resp.text):
                    return FetchResult(
                        ok=True,
                        status_code=200,
                        method_used="rss_feed",
                        content=resp.text,
                    )
            except httpx.HTTPError:
                continue

        # --- Étape 2 : Requête HTTP directe avec 1 tentative de réessai ---
        last_status = 0
        for attempt in range(2):
            try:
                resp = await client.get(url)
                last_status = resp.status_code

                if resp.status_code == 200 and not _is_challenge_page(resp.text):
                    return FetchResult(
                        ok=True,
                        status_code=200,
                        method_used="http_standard",
                        content=resp.text,
                    )

                if resp.status_code == 429 and attempt == 0:
                    retry_after = int(resp.headers.get("Retry-After", "8"))
                    await asyncio.sleep(min(retry_after, 15))
                    continue

                break
            except httpx.HTTPError as exc:
                if attempt == 1:
                    return FetchResult(
                        ok=False,
                        status_code=0,
                        method_used="blocked",
                        error=f"Erreur réseau : {exc}",
                    )
                await asyncio.sleep(3.0)

    # --- Étape 3 : Repli navigateur réel (Playwright en local avec contexte persistant) ---
    if use_playwright_fallback:
        context = None
        try:
            BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            async with async_playwright() as p:
                context = await p.chromium.launch_persistent_context(
                    user_data_dir=str(BROWSER_PROFILE_DIR),
                    headless=True,
                    locale="fr-FR",
                    user_agent=DEFAULT_HEADERS["User-Agent"],
                    viewport={"width": 1280, "height": 800},
                )
                try:
                    page = context.pages[0] if context.pages else await context.new_page()

                    # Visite préalable de la racine du domaine pour obtenir des cookies de session naturels
                    parsed = urlparse(url)
                    if parsed.scheme in ("http", "https") and parsed.netloc:
                        root_url = f"{parsed.scheme}://{parsed.netloc}/"
                        if root_url.rstrip("/") != url.rstrip("/"):
                            try:
                                await page.goto(root_url, wait_until="domcontentloaded", timeout=18000)
                                await page.wait_for_timeout(1200)
                            except Exception:
                                pass

                    response = await page.goto(url, wait_until="domcontentloaded", timeout=25000)
                    await page.wait_for_timeout(1500)
                    try:
                        await page.evaluate("window.scrollBy(0, 600)")
                    except Exception:
                        pass
                    await page.wait_for_timeout(1200)

                    html = await page.content()
                    status = response.status if response else 0
                finally:
                    await context.close()

                if status == 200 and not _is_challenge_page(html):
                    return FetchResult(
                        ok=True,
                        status_code=200,
                        method_used="playwright_local",
                        content=html,
                    )
                last_status = status or last_status
        except Exception as exc:
            return FetchResult(
                ok=False,
                status_code=last_status,
                method_used="blocked",
                error=f"Échec Playwright ({last_status}) : {exc}",
            )

    return FetchResult(
        ok=False,
        status_code=last_status,
        method_used="blocked",
        error=f"Accès refusé par le site (HTTP {last_status}) — exécution locale recommandée.",
    )
