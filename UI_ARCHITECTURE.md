# Arborescence & Spécification Complète de l'Interface — LudoRadar

> **Usage avec Google Gemini :** ce document décrit l'intégralité de l'interface web **LudoRadar** (dépôt `UmaZumi-source/LudoRadar`, publiée sur `https://umazumi-source.github.io/LudoRadar/`). Tu peux le fournir tel quel à Google Gemini comme contexte avant de lui demander des améliorations visuelles, de nouvelles fonctionnalités UI ou des modifications de composants.

---

## 1. Vue d'ensemble & Stack Technique

- **Application :** tableau de bord personnel de veille ludique (jeux de société VF en France) : promotions multi-boutiques, futures sorties / précommandes, calcul d'affinité personnalisé à partir du profil MyLudo (`umamira-15912`), exclusion automatique des jeux déjà possédés.
- **Stack Frontend :**
  - **React 19** + **TypeScript**
  - **Vite 8** (`base: './'` pour compatibilité GitHub Pages en sous-chemin `/LudoRadar/`)
  - **Tailwind CSS v4** (`@import "tailwindcss";` + thème sombre forcé `<html lang="fr" class="dark">`)
  - **Icônes :** `lucide-react`
  - **Polices :** `Plus Jakarta Sans` (titres), `DM Sans` (corps), `JetBrains Mono` (prix, notes, dates, compteurs en `tabular-nums`)
- **Deux modes d'exécution :**
  1. **Mode Statique (GitHub Pages — production iPhone/Web) :** l'app tente `GET /api/dashboard`, puis bascule automatiquement sur `./data.json` (`isStaticMode = true`). Les jaquettes protégées contre le hotlinking sont pré-téléchargées dans `./covers/*.jpg`. Les écrans d'édition serveur passent proprement en lecture seule / liens GitHub.
  2. **Mode Serveur Local (FastAPI + SQLite) :** toutes les routes `/api/*` sont actives (lancement d'un scan, import CSV/JSON, édition `config.yaml`, résumé IA Gemini).
- **Support PWA iPhone :** `manifest.json`, `apple-touch-icon.png` (180×180), `icon-512.png`, `viewport-fit=cover`, `apple-mobile-web-app-capable="yes"`, gestion `env(safe-area-inset-top / bottom)`.

---

## 2. Arborescence des Fichiers de l'Interface

```text
LudoRadar/
├── index.html                           # Point d'entrée HTML, meta PWA iOS, Google Fonts
├── vite.config.ts                       # Config Vite (base './', React, Tailwind v4, copie src/assets -> dist/)
├── package.json                         # Dépendances & scripts (dev:ui, build, lint)
├── tsconfig.json                        # Configuration TypeScript
├── public/
│   ├── manifest.json                    # Manifeste PWA (nom, icônes, display: standalone, couleurs)
│   ├── apple-touch-icon.png             # Icône écran d'accueil iOS (180×180)
│   └── icon-512.png                     # Icône PWA haute résolution (512×512)
├── src/
│   ├── main.tsx                         # Montage React (createRoot -> <App />)
│   ├── index.css                        # Tokens polices, fond #090D16, overflow-x: clip, safe-top/bottom, .no-scrollbar
│   ├── types.ts                         # Interfaces TypeScript complètes (DashboardPayload, DealItem, UpcomingRelease…)
│   ├── App.tsx                          # Shell principal, header, navigation, état des filtres, routage par onglet
│   ├── assets/images/                   # 6 jaquettes de secours thématiques (fallback si cover distante indisponible)
│   │   ├── cover_coop_observatory_*.jpg
│   │   ├── cover_deckbuilding_botanical_*.jpg
│   │   ├── cover_deduction_clockwork_*.jpg
│   │   ├── cover_rollwrite_architect_*.jpg
│   │   ├── cover_strategy_railways_*.jpg
│   │   └── cover_trick_taking_ocean_*.jpg
│   └── components/
│       ├── GameCard.tsx                 # Carte jeu (promo ou sortie) : mode 'visual' (horizontal mobile / vertical desktop) & 'detailed'
│       ├── GameDetailModal.tsx          # Fiche détaillée : tiroir bas iOS mobile (CTA épinglé) / modale 2 colonnes desktop
│       ├── LibraryView.tsx              # Onglet Ludothèque (carte synthèse en statique, import/sync/table en local)
│       ├── SourcesConfigView.tsx        # Onglet Sources & Config (seuils config.yaml, boutiques, journal du dernier scan)
│       └── AutomationView.tsx           # Onglet Automatisation (infos cron GitHub Actions + explorateur fichiers en local)
└── docs/                                # Build statique déployé sur GitHub Pages
    ├── index.html
    ├── manifest.json / apple-touch-icon.png / icon-512.png
    ├── assets/                          # Bundles JS/CSS compilés par Vite
    ├── covers/                          # Jaquettes locales pré-téléchargées par le pipeline Python
    ├── src/assets/images/               # Jaquettes fallback copiées au build
    └── data.json                        # Instantané JSON complet (profil, deals, upcoming, config, logs)
```

---

## 3. Schéma de l'Arborescence des Composants

```mermaid
flowchart TD
    Main["main.tsx"] --> App["App.tsx (Shell & État Global)"]

    App --> Header["Header Sticky (safe-top)"]
    Header --> Brand["Logo LudoRadar + Stats MyLudo + Bouton Actualiser"]
    Header --> DesktopNav["Nav Desktop (md+) : 4 onglets"]
    Header --> MobileNav["Nav Mobile (< md) : Grille 4 colonnes"]

    App --> MainArea["Zone Principale (selon onglet actif)"]

    MainArea --> PageDash["Onglet 1 : Veille (dashboard)"]
    MainArea --> PageLib["Onglet 2 : Ludothèque (LibraryView)"]
    MainArea --> PageConf["Onglet 3 : Sources (SourcesConfigView)"]
    MainArea --> PageAuto["Onglet 4 : Auto (AutomationView)"]

    PageDash --> MobileControls["Contrôles Mobile (< md)"]
    MobileControls --> Switcher["Switcher 2 onglets : Promos / Sorties"]
    MobileControls --> SearchBar["Recherche 16px + Bouton Wishlist + Bouton Filtres"]
    MobileControls --> TasteStrip["Ruban horizontal 1 ligne : Vos goûts"]
    MobileControls --> FilterDrawer["Tiroir Filtres repliable (Boutique, Réduc, Joueurs, Compact/Fiches)"]

    PageDash --> DesktopControls["Ruban Filtres Desktop (md+)"]
    PageDash --> ResultsGrid["Grille Promos &/ou Futures Sorties"]
    ResultsGrid --> GameCard["GameCard (kind: deal | upcoming)"]
    GameCard --> VisualMode["Mode visual : Horizontal compact mobile / Vitrine verticale desktop"]
    GameCard --> DetailedMode["Mode detailed : Fiche étendue avec résumé VF"]

    App --> ScrollTop["Bouton flottant Retour en haut (scrollY > 480)"]
    App --> Footer["Pied de page (safe-bottom)"]
    App --> DetailModal["GameDetailModal (ouvert au clic sur une carte)"]
    DetailModal --> ModalMobile["Mobile : Bottom Sheet + Barre Prix/Offre fixe en bas"]
    DetailModal --> ModalDesktop["Desktop : Modale 2 colonnes (Jaquette HD + Détails)"]
```

---

## 4. Arborescence Fonctionnelle Détaillée par Écran

### A. Structure Globale (`src/App.tsx`)

- **États globaux principaux :**
  - `page`: `'dashboard' | 'library' | 'config' | 'automation'`
  - `data`: `DashboardPayload | null` (chargé depuis `/api/dashboard` ou fallback `./data.json`)
  - `isStaticMode`: `boolean` (détecté automatiquement sur GitHub Pages)
  - `loading` / `scanning` / `errorMsg`
  - **Filtres temps réel :** `searchQuery`, `selectedShop`, `playerFilter` (`'all' | 'solo' | '2p' | '3plus'`), `minDiscount` (`0 | 20 | 30 | 40 | 50`), `wishlistOnly` (`boolean`)
  - **Affichage :**
    - `viewMode`: `'split' | 'promos' | 'upcoming'` (initialisé à `'promos'` si largeur `< 1280px`, sinon `'split'`)
    - `density`: `'visual' | 'detailed'`
    - `mobileFiltersOpen`: `boolean` (tiroir de filtres mobile fermé par défaut)
    - `showScrollTop`: `boolean` (bouton flottant `↑` si `window.scrollY > 480`)
  - **Modale active :** `selectedModal`: `{ kind: 'deal' | 'upcoming'; item: DealItem | UpcomingRelease; coverSrc: string } | null`

- **Header Sticky (`<header>`) :**
  - **Ligne 1 (`h-12 sm:h-14`, `safe-top`) :**
    - Gauche : Bouton titre `LudoRadar` (retour à `dashboard`) + Navigation desktop (`hidden md:flex` : *Tableau de bord*, *Ludothèque*, *Sources & Config*, *Automatisation*).
    - Droite :
      - Mobile (`md:hidden`) : pilule compacte lien MyLudo (`1145 · ★28`).
      - Desktop (`hidden lg:inline-flex`) : pilule complète (avatar + pseudo + possédés + `★ wishlist` + icône lien externe).
      - Bouton action ambre : icône `RefreshCw` (+ libellé `Actualiser` en statique ou `Mettre à jour` en local sur `sm+`).
  - **Ligne 2 mobile (`md:hidden`) :** grille 4 colonnes égales sans scroll horizontal : `Veille` | `Ludothèque` | `Sources` | `Auto`.

---

### B. Onglet 1 : Tableau de bord / Veille (`page === 'dashboard'`)

#### 1. Zone de contrôles Mobile (`md:hidden`)
1. **Sélecteur principal 2 colonnes :**
   - `Promos (N)` (accent émeraude)
   - `Sorties (N)` (accent bleu ciel)
2. **Barre d'action rapide (1 ligne) :**
   - Champ recherche (`text-base` = 16 px pour éviter le zoom automatique Safari iOS) avec bouton croix d'effacement
   - Bouton icône `★` (filtre Wishlist uniquement)
   - Bouton `Filtres` avec badge numérique du nombre de filtres actifs
3. **Ruban horizontal 1 ligne (`overflow-x-auto no-scrollbar`) :**
   - Puces cliquables des mécaniques préférées issues de MyLudo (`Coopération`, `Déduction`, `Énigme`, `Observation`, `Logique`, `Gestion de main`…) — un tap filtre instantanément.
4. **Tiroir de filtres avancés (conditionnel : `mobileFiltersOpen`) :**
   - Sélecteur `Boutique` (`text-base`, pleine largeur)
   - Grille 2 colonnes : `Réduction min.` (`Toutes`, `≥ 20 %`…`≥ 50 %`) + `Affichage` (`Compact` / `Fiches`)
   - Sélecteur `Nombre de joueurs` (4 boutons : `Tous` | `Solo` | `2 j` | `3+ j`)
   - Pied du tiroir : date du dernier scan + bouton `Réinitialiser` (si filtres actifs)

#### 2. Zone de contrôles Tablette / Desktop (`hidden md:block`)
- **Ligne 1 :** `Vos goûts` (puces cliquables) à gauche + compteurs (`possédés · wishlist · exclus · Scan : date`) à droite.
- **Ligne 2 :** Recherche + Select Boutique + Select Réduction + Boutons Joueurs + Bouton Wishlist + Réinitialiser + Switcher `2 col. / Promos / Sorties` + Switcher `Galerie / Fiches`.

#### 3. Liste / Grille des résultats
- **Section Promos & Bons Plans (`viewMode !== 'upcoming'`) :**
  - En-tête de section (affiché sur `md+`, masqué sur mobile car déjà porté par le switcher)
  - État vide avec bouton `Afficher toutes les offres`
  - Grille responsive :
    - `visual` + `split` : `grid-cols-1 sm:grid-cols-2`
    - `visual` + vue unique : `grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4`
    - `detailed` : liste verticale (`space-y-3`)
- **Section Futures Sorties (`viewMode !== 'promos'`) :** même logique de grille.

---

### C. Composant Carte Jeu (`src/components/GameCard.tsx`)

Reçoit `kind` (`'deal' | 'upcoming'`), `item`, `density` (`'visual' | 'detailed'`), `aiAvailable`, `onRequestAiExplain`, `onOpenDetail`.

1. **Mode `visual` (par défaut) :**
   - **Mobile (`< sm`) — Carte horizontale compacte (`flex-row`) :**
     - **Colonne gauche (`104px` de large) :** jaquette entière (`object-contain`) sur halo flouté ambiant, badge `-XX%` en haut à gauche (pour les promos), pilule d'affinité `XX%` (+ étoile si wishlist) en bas à droite.
     - **Colonne droite (`flex-1 min-w-0`) :**
       - Date de sortie complète en bleu ciel avec icône calendrier (uniquement pour `upcoming`)
       - Titre du jeu (`15px`, gras, 2 lignes max, `break-words`) — cliquable pour ouvrir la fiche
       - Métadonnées compactes (`1–4 j · 90 min` + `BGG X.X` si dispo)
       - Badges inline `Wishlist` / `Extension` si applicable
       - Encadré `matchReason` (2 lignes max, cliquable pour ouvrir la fiche)
       - Pied de carte : Prix promo (vert) + prix barré + boutique à gauche, bouton ambre `Offre ↗` ou `Voir ↗` à droite.
   - **Tablette / Desktop (`sm+`) — Carte vitrine verticale (`flex-col`) :**
     - Grande scène jaquette (`h-56`) avec badge promo/date, badge Wishlist, jauge circulaire SVG `AffinityRing`, badge Extension et note BGG.
     - Corps : titre, specs (`joueurs · durée · âge`), jusqu'à 3 pastilles mécaniques, encadré `matchReason`, pied prix + boutique + CTA.

2. **Mode `detailed` (`Fiches`) :**
   - Mobile : colonne verticale (`h-40` jaquette + bloc texte complet).
   - Desktop : 2 colonnes (`w-44/48` jaquette + bloc texte complet).
   - Affiche en plus : toutes les mécaniques, l'éditeur, le résumé VF (`summaryFr`, 3 lignes), le bloc complet *« Pourquoi ce jeu vous correspond »*, et le bouton optionnel `IA` (Gemini) si `aiAvailable`.

---

### D. Modale Fiche Détaillée (`src/components/GameDetailModal.tsx`)

Ouverte en cliquant sur la jaquette, le titre ou la raison du match d'une carte. Fermeture par clic sur le fond, bouton `×` ou touche `Échap`.

- **Sur Mobile (`< md`) :**
  - Présentation en **tiroir bas (Bottom Sheet)** (`rounded-t-3xl`, `max-h-[92dvh]`).
  - Défilement unifié : la jaquette (`h-52`) défile avec le contenu pour libérer tout l'écran de lecture.
  - **Barre d'action fixe en bas** (`safe-bottom`) : Prix promo + prix barré + boutique à gauche, bouton `Voir l'offre ↗` / `Précommande ↗` (+ bouton `IA` si actif) à droite.
- **Sur Desktop (`md+`) :**
  - Modale centrée 2 colonnes (`max-w-3xl`) : colonne gauche jaquette HD (`320px`), colonne droite scrollable avec pied d'action intégré.
- **Informations affichées :** badges Wishlist / Affinité / Extension, titre complet, joueurs / durée / âge, toutes les mécaniques + 2 thèmes, auteur(s), éditeur(s), résumé VF complet (`summaryFr`), encadré justification (`matchReason`).

---

### E. Onglet 2 : Ludothèque (`src/components/LibraryView.tsx`)

- **En mode Statique (GitHub Pages) :**
  - Carte récapitulative propre : explication de la sync quotidienne MyLudo, 2 cartes KPI (`Jeux possédés` et `Wishlist MyLudo`), bouton CTA `Ouvrir mon profil MyLudo ↗`.
- **En mode Local (FastAPI) :**
  - Grille 3 cartes : formulaire sync Playwright MyLudo, import CSV/JSON ludothèque (+ export modèle), import CSV Wishlist (+ export modèle).
  - Liste consultable et filtrable (`Possédés` / `Wishlist` + recherche 16px) :
    - **Mobile (`md:hidden`) :** liste verticale compacte (miniature, titre, mécaniques, note/envie) sans scroll horizontal.
    - **Desktop (`hidden md:block`) :** tableau 6 colonnes (Titre, EAN, Mécaniques, Auteur(s), Éditeur(s), Note/Envie) + pagination par lots de 100.

---

### F. Onglet 3 : Sources & Config (`src/components/SourcesConfigView.tsx`)

- **Bloc gauche (`Seuils & filtres`) :**
  - 3 curseurs (`min_discount_percent`, `max_price_eur`, `min_affinity_alert_percent`)
  - 6 cases à cocher (ruptures de stock, VF uniquement, exclure accessoires, Okkazéo occasion, Telegram, Discord)
  - Bouton `Enregistrer la configuration` (masqué et champs désactivés en mode statique GitHub Pages).
- **Bloc droit (`Sources de veille activées`) :**
  - Grille des boutiques/sources (`config.shops`) avec nom, type (`Promos`, `Futures sorties`, `Promos & Précommandes`) et case activé/désactivé.
- **Bloc bas (`Rapport du dernier scan par source`) :**
  - **Mobile (`md:hidden`) :** cartes empilées par source (nom, nombre d'entrées, message, catégorie, durée en ms).
  - **Desktop (`hidden md:block`) :** tableau 5 colonnes.

---

### G. Onglet 4 : Automatisation (`src/components/AutomationView.tsx`)

- Carte explicative du planning quotidien GitHub Actions (`06h30 UTC` / `07h30` hiver / `08h30` été heure de Paris).
- **En mode Statique :** 2 boutons directs vers GitHub Actions (`Lancer une mise à jour sur GitHub`) et le dépôt GitHub.
- **En mode Local :** explorateur de fichiers du projet (`/api/deliverables`) avec sélection dans la colonne de gauche, visionneuse de code et bouton `Copier`.

---

## 5. Modèle de Données Frontend (`src/types.ts`)

Le tableau de bord consomme un objet unique `DashboardPayload` :

```ts
interface DashboardPayload {
  profile: {
    myludoProfileUrl: string;
    username: string;
    avatarUrl?: string;
    ownedCount: number;
    wishlistCount: number;
    topMechanics: { name: string; weight: number; count: number }[];
    topThemes: { name: string; weight: number; count: number }[];
    topAuthors: { name: string; weight: number; count: number }[];
    topPublishers: { name: string; weight: number; count: number }[];
    preferredPlayers: string;
    lastScanAt: string;
    aiAvailable: boolean;
    cacheEntriesCount: number;
  };
  deals: DealItem[];            // Promos avec promoPrice, originalPrice, discountPercent, shop, url, specs, affinityScore, matchReason, isWishlist, expansion, otherOffers…
  upcoming: UpcomingRelease[];  // Sorties avec releaseDate, releaseDateSort, publisher, preorderPrice, shop, url, specs, affinityScore, matchReason, isWishlist, expansion…
  config: LudoRadarConfig;      // Reflet de config.yaml
  lastScanLogs: ScanSourceLog[];
  excludedOwnedCount: number;
}
```

### Résolution des jaquettes (`resolveCoverUrl` dans `GameCard.tsx`)
- Chemin commençant par `./` → utilisé tel quel (cas des jaquettes locales `./covers/<hash>.jpg` et fallbacks `./src/assets/images/*.jpg` sur GitHub Pages).
- Chemin commençant par `/` → préfixé d'un `.` pour fonctionner sous `/LudoRadar/`.
- Domaines protégés (`philibertnet.com`, `www.agorajeux.com`, `www.ludum.fr`) en mode serveur local → proxifiés via `/api/cover?url=...`.
- En cas d'erreur de chargement (`onError`), bascule automatique sur `specs.fallbackCoverUrl`, puis sur un bloc icône + titre si tout échoue.

---

## 6. Design System & Règles Responsive

- **Palette sombre :**
  - Fond page : `#090D16`
  - Surface carte / panneau : `#111827`
  - Surface encart interne : `#0B1120`
  - Bordures : `slate-800` / `slate-700`
  - Accent principal / CTA / Wishlist : `amber-400` (`#FBBF24`)
  - Accent Promos / Affinité ≥ 85 % : `emerald-400` / `emerald-600`
  - Accent Futures sorties / Affinité ≥ 70 % : `sky-300` / `sky-600`
  - Textes : `slate-50` / `slate-100` (titres), `slate-300` (corps), `slate-400` / `slate-500` (métadonnées)
- **Breakpoints Tailwind utilisés :**
  - `< 640px` (Mobile / iPhone) : cartes horizontales compactes, Bottom Sheet modal, switcher Promos/Sorties, filtres repliables, listes en cartes.
  - `sm` (`≥ 640px`) : cartes vitrines verticales en grille 2 colonnes.
  - `md` (`≥ 768px`) : navigation dans le header, bandeau filtres inline complet, modale 2 colonnes, tableaux desktop.
  - `lg` (`≥ 1024px`) : grille 3 colonnes (vue unique), pilule profil complète dans le header.
  - `xl` (`≥ 1280px`) : mode `split` 2 grandes colonnes côte à côte (Promos à gauche, Futures Sorties à droite) ou grille 4 colonnes en vue unique.
- **Contraintes iPhone / Safari iOS à toujours préserver :**
  1. Tous les `<input>` et `<select>` mobiles doivent rester à `16px` (`text-base`) pour bloquer le zoom automatique iOS.
  2. Ne jamais retirer `overflow-x: clip`, `min-w-0` sur les enfants flex/grid, ni `safe-top` / `safe-bottom` (encoche & barre d'accueil iOS).
  3. Toujours prévoir le fonctionnement en mode statique (`isStaticMode === true`, sans backend `/api/*`) pour GitHub Pages.
  4. Toujours utiliser des chemins relatifs (`./...`) pour les assets afin de rester compatible avec le sous-chemin `/LudoRadar/`.

---

## 7. Exemple de Prompt à Copier-Coller dans Google Gemini

> « Voici la documentation complète de l'arborescence et de l'interface de mon application **LudoRadar** (React 19 + TypeScript + Tailwind CSS v4, hébergée en mode statique sur GitHub Pages et consultée principalement sur iPhone en PWA). En respectant strictement sa structure de composants, ses types TypeScript, le mode statique `./data.json` et les règles responsive iOS décrites ci-dessus, aide-moi à [décrire ta demande : ex. ajouter un tri par prix / affinité / réduction, ajouter des favoris locaux via localStorage, retravailler le design de GameCard, etc.]. »
