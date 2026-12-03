# LudoRadar — Veille Personnelle de Jeux de Société (France)

**LudoRadar** est une application web full-stack **Python 3.12+ (FastAPI + Playwright + SQLite)** + **React / Vite / Tailwind CSS** qui :

1. **Synchronise réellement votre profil MyLudo** (`https://www.myludo.fr/#!/profil/umamira-15912`) via **Playwright** (ludothèque complète + wishlist avec score `Envie`), avec import officiel **JSON/CSV** en secours.
2. **Surveille en direct les promotions & bons plans en France** : **Meeple Malin** (baisses de prix + notes BGG + résumés VF), **Knapix** (agrégateur multi-boutiques : Philibert, Ludum, AgoraJeux, Esprit Jeu, Play In, Parkage, BCD Jeux…), **Ludum**, **Okkazéo** (occasion wishlist), **Le Passe Temps**, **Ludocortex**, etc.
3. **Surveille les futures sorties & précommandes** : **Philibert Précommandes**, **Ludum Prochaines Sorties**, **MyLudo Sorties VF** et **LudoVox RSS**.
4. **Exclut strictement** tout jeu déjà possédé (EAN en priorité puis titre normalisé), **détecte automatiquement les extensions** de vos jeux possédés/wishlist, enrichit les fiches dans **SQLite**, et calcule un **score d'affinité personnalisé (0 à 100 %)** en mode **100 % gratuit** (avec enrichissement IA Gemini optionnel via `.env`).

---

## Architecture du projet

```text
.
├── config.yaml                          # Seuils, boutiques activées, pondérations & alertes
├── .env.example                         # Clés optionnelles (GEMINI_API_KEY, Telegram, Discord)
├── .github/workflows/daily_watch.yml    # Automatisation quotidienne gratuite GitHub Actions + Pages
├── data/
│   └── ludoradar.db                     # Base SQLite locale (ludothèque, wishlist, cache fiches, alertes)
├── backend/
│   ├── requirements.txt                 # Dépendances Python (FastAPI, Playwright, httpx, BS4, feedparser)
│   ├── main.py                          # Serveur FastAPI + SPA + CLI (--sync-myludo, --run-once, --export-static)
│   ├── db.py                            # Persistance SQLite WAL & lecture/écriture config.yaml
│   ├── myludo_ingestor.py               # Scraping Playwright MyLudo + parsers JSON/CSV officiels
│   ├── recommender.py                   # Exclusion EAN/titre, détection extensions, scoring 0-100 %
│   ├── enrichment.py                    # Cache SQLite + enrichissement MyLudo API + Gemini optionnel
│   ├── notifier.py                      # Alertes Telegram Bot & Webhook Discord (dédupliquées)
│   └── scrapers/
│       ├── __init__.py                  # Orchestrateur asynchrone isolé par source
│       ├── common.py                    # Normalisation, prix, EAN, détection anti-bot polie
│       ├── deals.py                     # Meeple Malin, Knapix, Ludum, Okkazéo, boutiques PrestaShop
│       └── upcoming.py                  # Philibert, Ludum, MyLudo Sorties, LudoVox RSS
└── src/                                 # Interface React 19 + Vite + Tailwind CSS (thème sombre, 2 colonnes)
```

---

## 1. Installation et lancement en local

```bash
# 1. Dépendances Python + navigateur Playwright
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
playwright install chromium

# 2. Compilation de l'interface React
npm install
npm run build

# 3. Synchronisation initiale MyLudo + premier scan de veille
python3 -m backend.main --sync-myludo --run-once

# 4. Lancement du serveur web FastAPI (port 3000)
python3 -m backend.main
```

### Commandes CLI utiles

```bash
# Exécuter une passe de veille complète et générer un site statique autonome (GitHub Pages)
python3 -m backend.main --run-once --export-static docs/

# Re-synchroniser la ludothèque MyLudo via Playwright
python3 -m backend.main --sync-myludo
```

---

## 2. Automatisation quotidienne gratuite (GitHub Actions + GitHub Pages)

1. Poussez ce dépôt sur GitHub et activez **GitHub Pages** (Source : *GitHub Actions*).
2. Ajoutez optionnellement vos secrets dans **Settings → Secrets and variables → Actions** :
   - `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID` (alertes Telegram)
   - `DISCORD_WEBHOOK_URL` (alertes Discord)
   - `GEMINI_API_KEY` (optionnel — résumés & justifications enrichis par IA)
3. Le workflow `.github/workflows/daily_watch.yml` s'exécute automatiquement chaque matin à **07h30 (heure de Paris)** ou à la demande via **Run workflow**, met à jour le cache SQLite, publie le tableau de bord statique dans `docs/` et envoie vos alertes Wishlist / Affinité ≥ 85 %.
