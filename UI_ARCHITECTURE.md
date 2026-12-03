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
  1. **Mode Statique (GitHub Pages — production iPhone/Web) :** l'app tente `GET /api/dashboard`, puis bascule automatiquement sur `./data.json?t=${Date.now()}` avec `{ cache: 'no-store' }` (`isStaticMode = true`, anti-cache Safari iOS). Les jaquettes protégées contre le hotlinking sont pré-téléchargées dans `./covers/*.jpg`. Les écrans d'édition serveur passent proprement en lecture seule / liens GitHub.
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
│   ├── App.tsx                          # Shell principal, header, navigation, filtres, tris, mémoire locale, routage onglets
│   ├── hooks/
│   │   └── useLocalBoardState.ts        # Mémoire locale localStorage (`ludoradar_user_state_v1`) : seenIds, pinnedIds, dismissedIds
│   ├── assets/images/                   # 6 jaquettes de secours thématiques (fallback si cover distante indisponible)
│   │   ├── cover_coop_observatory_*.jpg
│   │   ├── cover_deckbuilding_botanical_*.jpg
│   │   ├── cover_deduction_clockwork_*.jpg
│   │   ├── cover_rollwrite_architect_*.jpg
│   │   ├── cover_strategy_railways_*.jpg
│   │   └── cover_trick_taking_ocean_*.jpg
│   └── components/
│       ├── GameCard.tsx                 # Carte jeu (promo ou sortie) : mode 'visual' & 'detailed', badge Nouveau, Pin, EyeOff (desktop)
│       ├── GameDetailModal.tsx          # Fiche détaillée : Bottom Sheet swipe-down iOS, multi-boutiques, Partage natif, Pin, Masquer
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
    App --> LocalHook["hooks/useLocalBoardState.ts (localStorage)"]

    App --> Header["Header Sticky (safe-top)"]
    Header --> Brand["Logo LudoRadar + Stats MyLudo + Bouton Actualiser (anti-cache)"]
    Header --> DesktopNav["Nav Desktop (md+) : 4 onglets"]
    Header --> MobileNav["Nav Mobile (< md) : Grille 4 colonnes"]

    App --> MainArea["Zone Principale (selon onglet actif)"]

    MainArea --> PageDash["Onglet 1 : Veille (dashboard)"]
    MainArea --> PageLib["Onglet 2 : Ludothèque (LibraryView)"]
    MainArea --> PageConf["Onglet 3 : Sources (SourcesConfigView)"]
    MainArea --> PageAuto["Onglet 4 : Auto (AutomationView)"]

    PageDash --> MobileControls["Contrôles Mobile (< md)"]
    MobileControls --> Switcher["Switcher 2 onglets : Promos / Sorties"]
    MobileControls --> SearchBar["Recherche 16px + Wishlist + Épinglés + Filtres"]
    MobileControls --> TasteStrip["Ruban horizontal 1 ligne : Vos goûts"]
    MobileControls --> FilterDrawer["Tiroir Filtres & Tri repliable (Tri 16px, Boutique, Réduc, Joueurs, Compact/Fiches)"]

    PageDash --> DesktopControls["Ruban Filtres & Tri Desktop (md+)"]
    PageDash --> NewBanner["Bandeau Nouveautés + Tout marquer comme vu"]
    PageDash --> ResultsGrid["Grille Promos &/ou Futures Sorties"]
    ResultsGrid --> GameCard["GameCard (badge Nouveau, bouton Pin, EyeOff desktop)"]
    ResultsGrid --> DismissedPanel["Lien bas de grille : Afficher / Restaurer les offres masquées"]

    App --> ScrollTop["Bouton flottant Retour en haut (scrollY > 480)"]
    App --> Footer["Pied de page (safe-bottom)"]
    App --> DetailModal["GameDetailModal (ouvert au clic sur une carte)"]
    DetailModal --> ModalMobile["Mobile : Bottom Sheet swipe-down + Share2 + Barre Prix/Offre fixe"]
    DetailModal --> ModalDesktop["Desktop : Modale 2 colonnes + Autres boutiques + Partager + Masquer"]
```

---

## 4. Arborescence Fonctionnelle Détaillée par Écran

### A. Structure Globale (`src/App.tsx` & `src/hooks/useLocalBoardState.ts`)

- **Chargement anti-cache (`isStaticMode`) :**
  - Chargement initial et clic sur `Actualiser` : `fetch('./data.json?t=' + Date.now(), { cache: 'no-store' })`.
- **Mémoire locale persistante (`useLocalBoardState.ts`, clé `ludoradar_user_state_v1`) :**
  - Identifiant stable par jeu (`getStableGameKey`) : `ean:<chiffres>` si EAN valide (≥ 8 chiffres), sinon `title:<titre normalisé sans accents/ponctuation>`.
  - `seenIds` : détecte les nouveautés depuis la session précédente (`sessionNewKeys`), les affiche avec un badge cyan `Nouveau` + bandeau *« X nouveautés · Tout marquer comme vu »*, et enregistre automatiquement les clés affichées après 5 s pour la prochaine visite.
  - `pinnedIds` : jeux épinglés localement sans toucher à MyLudo, accessibles via le filtre rapide `Épinglés (N)`.
  - `dismissedIds` : offres masquées des listes principales, restaurables individuellement ou globalement via le panneau repliable en bas de grille.
- **États globaux principaux :**
  - `page`: `'dashboard' | 'library' | 'config' | 'automation'`
  - `data`: `DashboardPayload | null`
  - **Filtres & tris temps réel :** `searchQuery`, `selectedShop`, `playerFilter` (`'all' | 'solo' | '2p' | '3plus'`), `minDiscount` (`0 | 20 | 30 | 40 | 50`), `wishlistOnly`, `pinnedOnly`, `dealSort` (`'affinity' | 'new' | 'discount' | 'price_asc'`), `upcomingSort` (`'affinity' | 'new' | 'release_date'`).
  - **Affichage :** `viewMode` (`'split' | 'promos' | 'upcoming'`, défaut `'promos'` si `< 1280px`), `density` (`'visual' | 'detailed'`), `mobileFiltersOpen`, `showDismissedDeals`, `showDismissedUpcoming`, `showScrollTop`.

- **Header Sticky (`<header>`) :**
  - **Ligne 1 (`h-12 sm:h-14`, `safe-top`) :** logo `LudoRadar`, nav desktop (`md+`), pilule MyLudo (`md:hidden` compacte / `lg+` complète), bouton `Actualiser` / `Mettre à jour`.
  - **Ligne 2 mobile (`md:hidden`) :** grille 4 colonnes égales sans scroll horizontal : `Veille` | `Ludothèque` | `Sources` | `Auto`.

---

### B. Onglet 1 : Tableau de bord / Veille (`page === 'dashboard'`)

#### 1. Zone de contrôles Mobile (`md:hidden`)
1. **Sélecteur principal 2 colonnes :** `Promos (N)` / `Sorties (N)`.
2. **Barre d'action rapide (1 ligne) :**
   - Champ recherche (`text-base` = 16 px anti-zoom iOS) avec croix d'effacement
   - Bouton icône `★` (Wishlist)
   - Bouton icône `Pin` avec compteur d'épinglés
   - Bouton `Filtres` avec badge du nombre de filtres/tris actifs
3. **Ruban horizontal 1 ligne (`overflow-x-auto no-scrollbar`) :** puces cliquables des mécaniques favorites.
4. **Tiroir de filtres & tri avancés (`mobileFiltersOpen`) :**
   - Sélecteur `Trier par` (`text-base` 16 px) adapté à l'onglet actif (Promos : Affinité, Nouveautés, Réduction %, Prix croissant / Sorties : Affinité, Nouveautés, Date de sortie)
   - Sélecteur `Boutique` (`text-base`)
   - Grille 2 colonnes : `Réduction min.` (`text-base`) + `Affichage` (`Compact` / `Fiches`)
   - Sélecteur `Nombre de joueurs` (`Tous` | `Solo` | `2 j` | `3+ j`)
   - Pied du tiroir : date du dernier scan + `Réinitialiser`

#### 2. Zone de contrôles Tablette / Desktop (`hidden md:block`)
- **Ligne 1 :** `Vos goûts` + compteurs (`possédés · wishlist · exclus · Scan`).
- **Ligne 2 :** Recherche + Select Tri rapide (`ArrowUpDown`) + Select Boutique + Select Réduction + Joueurs + `Wishlist` + `Épinglés (N)` + `Réinitialiser` + Switcher `2 col. / Promos / Sorties` + Switcher `Galerie / Fiches`.

#### 3. Bandeau Nouveautés & Grilles de résultats
- Bandeau discret cyan si `visibleNewCount > 0` avec bouton `Tout marquer comme vu`.
- Grilles responsive Promos & Futures Sorties (`GameCard`).
- En bas de chaque grille, si des offres sont masquées : lien `Afficher les X offres masquées` dépliant la liste avec boutons `Restaurer` et `Tout restaurer`.

---

### C. Composant Carte Jeu (`src/components/GameCard.tsx`)

Reçoit `kind`, `item`, `density`, `aiAvailable`, `isNew`, `isPinned`, `onTogglePin`, `onDismiss`, `onRequestAiExplain`, `onOpenDetail`.

- **Geste tactile mobile (`SwipeableCardWrapper`, `< sm`) :**
  - Glissement vers la gauche (`touch-action: pan-y`, verrouillage horizontal uniquement si `|deltaX| > 12` et `|deltaX| > |deltaY| * 1.5`) révélant derrière la carte un fond rouge (`bg-rose-600`) avec icône `Trash2` + libellé `Masquer`.
  - **Glissement court (~84 px) :** la carte reste ouverte sur le bouton rouge (tap poubelle → `onDismiss()`, tap ailleurs ou glissement droite → referme la carte).
  - **Glissement long (> 45 % de la largeur) :** déclenche directement `onDismiss()` après une courte animation de sortie vers la gauche.
  - Supprime les clics parasites post-swipe pour éviter l'ouverture involontaire de `GameDetailModal`. L'offre masquée reste restaurable en bas de grille (`dismissedIds`).
- **Mode `visual` (par défaut) :**
  - **Mobile (`< sm`) — Carte horizontale compacte (`flex-row`) :** vignette gauche (`104px`, `-XX%` + pilule affinité), colonne droite avec date de sortie (si `upcoming`), badge cyan `Nouveau` (si nouveau), titre + bouton `Pin`, specs, badges Wishlist/Extension, encadré `matchReason`, prix + boutique (+ indicateur `+N` si multi-boutiques) + CTA `Offre ↗` / `Voir ↗`.
  - **Tablette / Desktop (`sm+`) — Carte vitrine verticale (`flex-col`) :** grande jaquette (`h-56`) avec badges promo/date/`Nouveau`/Wishlist + `AffinityRing` + Extension/BGG, bouton `Pin` à côté du titre, et action secondaire `EyeOff` (masquer) au survol dans le pied de carte.
- **Mode `detailed` (`Fiches`) :** fiche complète avec badge `Nouveau`, bouton `Pin`, bouton `Masquer` (`EyeOff`), résumé VF et bouton optionnel `IA` (également compatible swipe-left-to-dismiss sur mobile).

---

### D. Modale Fiche Détaillée (`src/components/GameDetailModal.tsx`)

Ouverte au clic sur une carte. Fermeture par clic fond, bouton `×`, touche `Échap` ou **glissement vers le bas (`swipe down`)** sur mobile (poignée supérieure + défilement en haut).

- **Actions haut droite :** bouton `Pin` (épingler) + bouton `×` (fermer).
- **Contenu complet :** badges `Nouveau` / Wishlist / Affinité / Extension, titre, specs, mécaniques & thèmes, auteurs/éditeurs, résumé VF, encadré affinité, bloc **« Autres boutiques »** (`otherOffers` avec prix et lien `↗`), et bouton discret **« Masquer cette offre »** (`EyeOff`).
- **Barre d'action fixe en bas sur mobile (`safe-bottom`) & pied desktop :** Prix + boutique à gauche, bouton partage natif **`Share2`** (`navigator.share` sur iOS avec repli copie presse-papier + feedback `Check`) + bouton `IA` (si actif) + CTA `Voir l'offre ↗` / `Précommande ↗`.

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
  - Grille des boutiques/sources (`config.shops`) avec nom, type (`Promos`, `Futures sorties`, `Promos & Précommandes`), case activé/désactivé et champs optionnels dans `config.yaml` :
    - `rss_feeds: []` (utilisé en priorité par `backend/smart_fetcher.py`),
    - `aggregator_fallback_url` (page magasin publique `https://promojds.fr/magasin/<slug>` utilisée automatiquement en repli si l'accès direct à la boutique échoue ou est bloqué).
- **Bloc bas (`Rapport du dernier scan par source`) :**
  - Chaque entrée de `lastScanLogs` indique la méthode de récupération utilisée en préfixe du message : `[rss_feed]`, `[http_standard]`, `[playwright_local]` (contexte persistant `browser_profile/` en local avec visite préalable de la racine du domaine et léger scroll), `[aggregator_fallback (promojds)]` ou `[blocked]`.
  - **Mobile (`md:hidden`) :** cartes empilées par source (nom, nombre d'entrées, message avec méthode, catégorie, durée en ms).
  - **Desktop (`hidden md:block`) :** tableau 5 colonnes.

---

### G. Onglet 4 : Automatisation (`src/components/AutomationView.tsx`)

- Carte explicative du planning quotidien GitHub Actions (`06h30 UTC` / `07h30` hiver / `08h30` été heure de Paris), séparé en 2 jobs (`daily-watch` puis `deploy`) pour garantir le déploiement GitHub Pages.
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
  config: LudoRadarConfig;      // Reflet de config.yaml (dont shops.<key>.rss_feeds et aggregator_fallback_url)
  lastScanLogs: ScanSourceLog[];
  excludedOwnedCount: number;
}
```

### Résolution des jaquettes (`resolveCoverUrl` dans `GameCard.tsx`)
- Chemin commençant par `./` → utilisé tel quel (cas des jaquettes locales `./covers/<hash>.jpg` et fallbacks `./src/assets/images/*.jpg` sur GitHub Pages).
- Chemin commençant par `/` → préfixé d'un `.` pour fonctionner sous `/LudoRadar/`.
- Domaines protégés (`philibertnet.com`, `www.agorajeux.com`, `www.ludum.fr`, `www.le-passe-temps.com`, `www.bcd-jeux.fr`, `files.promojds.fr`) : pré-téléchargés localement dans `docs/covers/` à l'export statique (et proxifiés via `/api/cover?url=...` en mode serveur local).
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
