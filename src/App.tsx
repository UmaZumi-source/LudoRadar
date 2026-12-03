import { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  ArrowUp,
  ArrowUpDown,
  CalendarClock,
  CheckCheck,
  Columns2,
  ExternalLink,
  Eye,
  LayoutGrid,
  List,
  Pin,
  RefreshCw,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Star,
  Tag,
  X,
} from 'lucide-react';
import { GameCard, type CardDensity } from './components/GameCard.tsx';
import { GameDetailModal } from './components/GameDetailModal.tsx';
import { LibraryView } from './components/LibraryView.tsx';
import { SourcesConfigView } from './components/SourcesConfigView.tsx';
import { AutomationView } from './components/AutomationView.tsx';
import { getStableGameKey, useLocalBoardState } from './hooks/useLocalBoardState.ts';
import type { DashboardPayload, DealItem, UpcomingRelease } from './types.ts';

type ActivePage = 'dashboard' | 'library' | 'config' | 'automation';
type SplitViewMode = 'split' | 'promos' | 'upcoming';
type PlayerFilter = 'all' | 'solo' | '2p' | '3plus';
type DealSort = 'affinity' | 'new' | 'discount' | 'price_asc';
type UpcomingSort = 'affinity' | 'new' | 'release_date';

function formatFrenchDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'Aujourd’hui';
  return date.toLocaleString('fr-FR', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function getInitialViewMode(): SplitViewMode {
  if (typeof window !== 'undefined' && window.innerWidth < 1280) {
    return 'promos';
  }
  return 'split';
}

function normalizeReleaseSortKey(value?: string): string {
  const trimmed = (value ?? '').trim();
  if (!trimmed || trimmed === '9999-99-99') return '9999-12-31';
  return trimmed;
}

export default function App() {
  const [page, setPage] = useState<ActivePage>('dashboard');
  const [data, setData] = useState<DashboardPayload | null>(null);
  const [isStaticMode, setIsStaticMode] = useState(false);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Filtres & tris temps réel du tableau de bord
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedShop, setSelectedShop] = useState('all');
  const [playerFilter, setPlayerFilter] = useState<PlayerFilter>('all');
  const [minDiscount, setMinDiscount] = useState<number>(0);
  const [wishlistOnly, setWishlistOnly] = useState(false);
  const [pinnedOnly, setPinnedOnly] = useState(false);
  const [dealSort, setDealSort] = useState<DealSort>('affinity');
  const [upcomingSort, setUpcomingSort] = useState<UpcomingSort>('affinity');
  const [viewMode, setViewMode] = useState<SplitViewMode>(getInitialViewMode);
  const [density, setDensity] = useState<CardDensity>('visual');
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false);
  const [showDismissedDeals, setShowDismissedDeals] = useState(false);
  const [showDismissedUpcoming, setShowDismissedUpcoming] = useState(false);
  const [showScrollTop, setShowScrollTop] = useState(false);

  // Modale fiche détaillée grand format
  const [selectedModal, setSelectedModal] = useState<{
    kind: 'deal' | 'upcoming';
    item: DealItem | UpcomingRelease;
    coverSrc: string;
  } | null>(null);

  // Clés stables (EAN prioritaire, sinon titre normalisé) pour la mémoire locale
  const allItemKeys = useMemo(() => {
    if (!data) return [];
    const keys: string[] = [];
    for (const d of data.deals) keys.push(getStableGameKey(d));
    for (const u of data.upcoming) keys.push(getStableGameKey(u));
    return keys;
  }, [data]);

  const {
    sessionNewKeys,
    isNew,
    isPinned,
    isDismissed,
    markAllSeen,
    togglePin,
    dismissItem,
    restoreItem,
    restoreAllDismissed,
  } = useLocalBoardState(allItemKeys);

  const fetchStaticJson = () => fetch(`./data.json?t=${Date.now()}`, { cache: 'no-store' });

  const fetchDashboard = async (preferStatic = false) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      let staticFallback = preferStatic;
      let res: Response;
      if (preferStatic) {
        res = await fetchStaticJson();
      } else {
        res = await fetch('/api/dashboard');
        if (!res.ok) {
          staticFallback = true;
          res = await fetchStaticJson();
        }
      }
      if (!res.ok) throw new Error('Impossible de charger les données LudoRadar.');
      const payload = (await res.json()) as DashboardPayload;
      setIsStaticMode(staticFallback);
      setData(payload);
    } catch (err) {
      try {
        const staticRes = await fetchStaticJson();
        if (staticRes.ok) {
          setIsStaticMode(true);
          setData((await staticRes.json()) as DashboardPayload);
          return;
        }
      } catch {
        // ignore secondary error
      }
      setErrorMsg(err instanceof Error ? err.message : 'Erreur de chargement');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDashboard(false);
  }, []);

  useEffect(() => {
    const onScroll = () => {
      setShowScrollTop(window.scrollY > 480);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const handleRunScan = async () => {
    if (isStaticMode) {
      setScanning(true);
      await fetchDashboard(true);
      setScanning(false);
      return;
    }
    setScanning(true);
    setErrorMsg(null);
    try {
      const res = await fetch('/api/scan', { method: 'POST' });
      const payload = await res.json();
      if (!res.ok) throw new Error(payload.error || payload.detail || 'Échec de la mise à jour');
      setData(payload as DashboardPayload);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Erreur lors du scan');
    } finally {
      setScanning(false);
    }
  };

  const handleAiExplain = async (kind: 'deal' | 'upcoming', id: string) => {
    setErrorMsg(null);
    try {
      const res = await fetch('/api/ai/explain', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind, id }),
      });
      const payload = await res.json();
      if (!res.ok) {
        throw new Error(payload.error || payload.detail || 'Enrichissement IA indisponible');
      }
      if (payload.dashboard) {
        const nextDash = payload.dashboard as DashboardPayload;
        setData(nextDash);
        if (selectedModal && selectedModal.item.id === id) {
          const updated =
            kind === 'deal'
              ? nextDash.deals.find((d) => d.id === id)
              : nextDash.upcoming.find((u) => u.id === id);
          if (updated) {
            setSelectedModal({ ...selectedModal, item: updated });
          }
        }
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Erreur Gemini API');
    }
  };

  const allShops = useMemo(() => {
    if (!data) return [];
    const set = new Set<string>();
    for (const d of data.deals) set.add(d.shop);
    for (const u of data.upcoming) set.add(u.shop);
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'fr'));
  }, [data]);

  const matchesCommonFilters = (
    stableKey: string,
    title: string,
    shop: string,
    isWishlist: boolean,
    minPlayers: number,
    maxPlayers: number,
    mechanics: string[],
    authors: string[],
    publishers: string[],
  ) => {
    if (isDismissed(stableKey)) return false;
    if (wishlistOnly && !isWishlist) return false;
    if (pinnedOnly && !isPinned(stableKey)) return false;
    if (selectedShop !== 'all' && shop !== selectedShop) return false;

    if (playerFilter === 'solo' && minPlayers > 1) return false;
    if (playerFilter === '2p' && !(minPlayers <= 2 && maxPlayers >= 2)) return false;
    if (playerFilter === '3plus' && maxPlayers < 3) return false;

    if (searchQuery.trim()) {
      const q = searchQuery.trim().toLowerCase();
      const haystack = [title, shop, ...mechanics, ...authors, ...publishers].join(' ').toLowerCase();
      if (!haystack.includes(q)) return false;
    }
    return true;
  };

  const filteredDeals = useMemo(() => {
    if (!data) return [];
    const list = data.deals.filter((d) => {
      const key = getStableGameKey(d);
      return (
        d.discountPercent >= minDiscount &&
        matchesCommonFilters(
          key,
          d.title,
          d.shop,
          d.isWishlist,
          d.specs.minPlayers,
          d.specs.maxPlayers,
          d.specs.mechanics,
          d.specs.authors,
          d.specs.publishers,
        )
      );
    });

    if (dealSort === 'affinity') return list;

    return [...list].sort((a, b) => {
      if (dealSort === 'new') {
        const diff = Number(isNew(getStableGameKey(b))) - Number(isNew(getStableGameKey(a)));
        return diff !== 0 ? diff : b.affinityScore - a.affinityScore;
      }
      if (dealSort === 'discount') {
        return b.discountPercent - a.discountPercent || b.affinityScore - a.affinityScore;
      }
      if (dealSort === 'price_asc') {
        return a.promoPrice - b.promoPrice || b.affinityScore - a.affinityScore;
      }
      return 0;
    });
  }, [data, searchQuery, selectedShop, playerFilter, minDiscount, wishlistOnly, pinnedOnly, dealSort, isDismissed, isPinned, isNew]);

  const filteredUpcoming = useMemo(() => {
    if (!data) return [];
    const list = data.upcoming.filter((u) => {
      const key = getStableGameKey(u);
      return matchesCommonFilters(
        key,
        u.title,
        u.shop,
        u.isWishlist,
        u.specs.minPlayers,
        u.specs.maxPlayers,
        u.specs.mechanics,
        u.specs.authors,
        [u.publisher, ...u.specs.publishers],
      );
    });

    if (upcomingSort === 'affinity') return list;

    return [...list].sort((a, b) => {
      if (upcomingSort === 'new') {
        const diff = Number(isNew(getStableGameKey(b))) - Number(isNew(getStableGameKey(a)));
        return diff !== 0 ? diff : b.affinityScore - a.affinityScore;
      }
      if (upcomingSort === 'release_date') {
        const dateCmp = normalizeReleaseSortKey(a.releaseDateSort).localeCompare(
          normalizeReleaseSortKey(b.releaseDateSort),
        );
        return dateCmp !== 0 ? dateCmp : b.affinityScore - a.affinityScore;
      }
      return 0;
    });
  }, [data, searchQuery, selectedShop, playerFilter, wishlistOnly, pinnedOnly, upcomingSort, isDismissed, isPinned, isNew]);

  // Compteurs épinglés, nouveautés visibles et offres masquées
  const pinnedVisibleCount = useMemo(() => {
    if (!data) return 0;
    const matched = new Set<string>();
    for (const d of data.deals) {
      const k = getStableGameKey(d);
      if (!isDismissed(k) && isPinned(k)) matched.add(k);
    }
    for (const u of data.upcoming) {
      const k = getStableGameKey(u);
      if (!isDismissed(k) && isPinned(k)) matched.add(k);
    }
    return matched.size;
  }, [data, isDismissed, isPinned]);

  const visibleNewCount = useMemo(() => {
    if (!data || sessionNewKeys.size === 0) return 0;
    const keys = new Set<string>();
    for (const d of data.deals) {
      const k = getStableGameKey(d);
      if (!isDismissed(k) && sessionNewKeys.has(k)) keys.add(k);
    }
    for (const u of data.upcoming) {
      const k = getStableGameKey(u);
      if (!isDismissed(k) && sessionNewKeys.has(k)) keys.add(k);
    }
    return keys.size;
  }, [data, sessionNewKeys, isDismissed]);

  const dismissedDeals = useMemo(() => {
    if (!data) return [];
    return data.deals.filter((d) => isDismissed(getStableGameKey(d)));
  }, [data, isDismissed]);

  const dismissedUpcoming = useMemo(() => {
    if (!data) return [];
    return data.upcoming.filter((u) => isDismissed(getStableGameKey(u)));
  }, [data, isDismissed]);

  const resetFilters = () => {
    setSearchQuery('');
    setSelectedShop('all');
    setPlayerFilter('all');
    setMinDiscount(0);
    setWishlistOnly(false);
    setPinnedOnly(false);
    setDealSort('affinity');
    setUpcomingSort('affinity');
  };

  const activeSortIsCustom =
    viewMode === 'upcoming'
      ? upcomingSort !== 'affinity'
      : viewMode === 'promos'
        ? dealSort !== 'affinity'
        : dealSort !== 'affinity' || upcomingSort !== 'affinity';

  const activeExtraFiltersCount =
    (selectedShop !== 'all' ? 1 : 0) +
    (playerFilter !== 'all' ? 1 : 0) +
    (minDiscount > 0 ? 1 : 0) +
    (activeSortIsCustom ? 1 : 0);

  const hasActiveFilters =
    searchQuery.trim() !== '' ||
    selectedShop !== 'all' ||
    playerFilter !== 'all' ||
    minDiscount > 0 ||
    wishlistOnly ||
    pinnedOnly ||
    activeSortIsCustom;

  const openDetailModal = (kind: 'deal' | 'upcoming', item: DealItem | UpcomingRelease, coverSrc: string) => {
    setSelectedModal({ kind, item, coverSrc });
  };

  // Sélecteur unifié pour le bandeau Desktop en mode 2 colonnes
  const desktopSplitSortValue =
    dealSort === 'discount' || dealSort === 'price_asc'
      ? dealSort
      : upcomingSort === 'release_date'
        ? 'release_date'
        : dealSort === 'new' || upcomingSort === 'new'
          ? 'new'
          : 'affinity';

  const handleDesktopSplitSortChange = (val: string) => {
    if (val === 'affinity') {
      setDealSort('affinity');
      setUpcomingSort('affinity');
    } else if (val === 'new') {
      setDealSort('new');
      setUpcomingSort('new');
    } else if (val === 'discount' || val === 'price_asc') {
      setDealSort(val);
    } else if (val === 'release_date') {
      setUpcomingSort('release_date');
    }
  };

  return (
    <div className="min-h-screen bg-[#090D16] text-slate-100 flex flex-col max-w-full overflow-x-clip">
      {/* Barre supérieure compacte compatible encoche iPhone */}
      <header className="sticky top-0 z-30 bg-[#090D16]/95 backdrop-blur-md border-b border-slate-800/90 safe-top">
        <div className="max-w-[1560px] mx-auto px-3 sm:px-6 h-12 sm:h-14 flex items-center justify-between gap-3 sm:gap-6">
          <div className="flex items-center gap-3 sm:gap-6 min-w-0">
            <button
              type="button"
              onClick={() => setPage('dashboard')}
              className="text-base sm:text-lg font-extrabold tracking-tight text-white whitespace-nowrap shrink-0 cursor-pointer flex items-center gap-2"
            >
              <span>LudoRadar</span>
            </button>

            <nav className="hidden md:flex items-center gap-5 text-sm font-medium">
              {(
                [
                  ['dashboard', 'Tableau de bord'],
                  ['library', 'Ludothèque'],
                  ['config', 'Sources & Config'],
                  ['automation', 'Automatisation'],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setPage(key)}
                  className={`py-1 transition-colors whitespace-nowrap shrink-0 cursor-pointer border-b-2 ${
                    page === key
                      ? 'text-white border-amber-400'
                      : 'text-slate-400 border-transparent hover:text-slate-200'
                  }`}
                >
                  {label}
                </button>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            {data ? (
              <>
                {/* Compact mobile stats pill */}
                <a
                  href={data.profile.myludoProfileUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="md:hidden inline-flex items-center gap-1.5 px-2 py-1 rounded-full bg-slate-900 border border-slate-800 text-[11px] font-mono tabular-nums"
                  title="Ouvrir votre profil MyLudo"
                >
                  <span className="text-slate-200">{data.profile.ownedCount}</span>
                  <span className="text-slate-700">·</span>
                  <span className="text-amber-400">★{data.profile.wishlistCount}</span>
                </a>

                {/* Desktop MyLudo pill */}
                <a
                  href={data.profile.myludoProfileUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hidden lg:inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 hover:border-slate-700 text-xs transition-colors"
                  title="Ouvrir votre profil MyLudo"
                >
                  {data.profile.avatarUrl ? (
                    <img
                      src={data.profile.avatarUrl}
                      alt={data.profile.username}
                      referrerPolicy="no-referrer"
                      className="w-5 h-5 rounded-full object-cover"
                    />
                  ) : null}
                  <span className="font-semibold text-slate-200">{data.profile.username}</span>
                  <span className="text-slate-500 font-mono tabular-nums">{data.profile.ownedCount}</span>
                  <span className="text-amber-400 font-mono tabular-nums">★ {data.profile.wishlistCount}</span>
                  <ExternalLink className="w-3 h-3 text-slate-500" />
                </a>
              </>
            ) : null}

            <button
              type="button"
              onClick={handleRunScan}
              disabled={scanning}
              aria-label={isStaticMode ? 'Recharger les données' : 'Mettre à jour la veille'}
              className="inline-flex items-center gap-1.5 sm:gap-2 px-2.5 sm:px-3.5 py-1.5 rounded-lg text-xs font-bold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-60"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${scanning ? 'animate-spin' : ''}`} />
              <span className="hidden sm:inline">
                {scanning ? 'Analyse…' : isStaticMode ? 'Actualiser' : 'Mettre à jour'}
              </span>
            </button>
          </div>
        </div>

        {/* Navigation mobile : 4 onglets répartis sur toute la largeur sans débordement */}
        <nav className="md:hidden grid grid-cols-4 border-t border-slate-800/80 text-xs font-semibold">
          {(
            [
              ['dashboard', 'Veille'],
              ['library', 'Ludothèque'],
              ['config', 'Sources'],
              ['automation', 'Auto'],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setPage(key)}
              className={`py-2.5 text-center transition-colors border-b-2 ${
                page === key
                  ? 'text-amber-400 border-amber-400 bg-amber-400/5'
                  : 'text-slate-400 border-transparent'
              }`}
            >
              {label}
            </button>
          ))}
        </nav>
      </header>

      <main className="flex-1 max-w-[1560px] w-full mx-auto px-3 sm:px-6 py-3 sm:py-4 space-y-3 sm:space-y-4 min-w-0">
        {errorMsg ? (
          <div className="flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-xl bg-rose-950/50 border border-rose-800/70 text-xs text-rose-200">
            <div className="flex items-center gap-2 min-w-0">
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
              <span className="break-words">{errorMsg}</span>
            </div>
            <button
              type="button"
              onClick={() => setErrorMsg(null)}
              className="text-rose-300 hover:text-white underline cursor-pointer shrink-0"
            >
              Fermer
            </button>
          </div>
        ) : null}

        {loading || !data ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3 sm:gap-4">
            {[0, 1, 2, 3, 4, 5].map((idx) => (
              <div
                key={idx}
                className="h-36 sm:h-80 rounded-2xl bg-[#111827] border border-slate-800 animate-pulse"
              />
            ))}
          </div>
        ) : page === 'dashboard' ? (
          <>
            {/* ==================== CONTRÔLES MOBILE (< md) : ULTRA-COMPACTS ==================== */}
            <section className="md:hidden space-y-2.5">
              {/* Switcher principal Promos / Sorties en 1 tap */}
              <div className="grid grid-cols-2 gap-1.5 p-1 rounded-xl bg-[#111827] border border-slate-800">
                <button
                  type="button"
                  onClick={() => setViewMode('promos')}
                  className={`flex items-center justify-center gap-1.5 py-2 rounded-lg text-sm font-bold transition-colors ${
                    viewMode !== 'upcoming'
                      ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                      : 'text-slate-400'
                  }`}
                >
                  <Tag className="w-3.5 h-3.5" />
                  <span>Promos</span>
                  <span className="font-mono text-xs opacity-80">({filteredDeals.length})</span>
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode('upcoming')}
                  className={`flex items-center justify-center gap-1.5 py-2 rounded-lg text-sm font-bold transition-colors ${
                    viewMode === 'upcoming'
                      ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                      : 'text-slate-400'
                  }`}
                >
                  <CalendarClock className="w-3.5 h-3.5" />
                  <span>Sorties</span>
                  <span className="font-mono text-xs opacity-80">({filteredUpcoming.length})</span>
                </button>
              </div>

              {/* Barre recherche (16px pour bloquer le zoom iOS) + Wishlist + Épinglés + Filtres */}
              <div className="flex items-center gap-1.5 min-w-0">
                <div className="relative flex-1 min-w-0">
                  <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Rechercher un jeu…"
                    className="w-full min-w-0 pl-9 pr-7 py-2 rounded-xl bg-[#111827] border border-slate-800 text-base text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
                  />
                  {searchQuery ? (
                    <button
                      type="button"
                      onClick={() => setSearchQuery('')}
                      aria-label="Effacer la recherche"
                      className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-slate-400"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  ) : null}
                </div>

                <button
                  type="button"
                  onClick={() => setWishlistOnly((v) => !v)}
                  aria-label="Filtrer la wishlist uniquement"
                  className={`inline-flex items-center justify-center w-10 h-10 rounded-xl border shrink-0 transition-colors ${
                    wishlistOnly
                      ? 'bg-amber-400/20 border-amber-400/70 text-amber-300'
                      : 'bg-[#111827] border-slate-800 text-slate-400'
                  }`}
                >
                  <Star className={`w-4 h-4 ${wishlistOnly ? 'fill-amber-400 text-amber-400' : ''}`} />
                </button>

                <button
                  type="button"
                  onClick={() => setPinnedOnly((v) => !v)}
                  aria-label={`Filtrer les jeux épinglés (${pinnedVisibleCount})`}
                  className={`relative inline-flex items-center justify-center gap-1 px-2.5 h-10 rounded-xl border shrink-0 transition-colors ${
                    pinnedOnly
                      ? 'bg-amber-400/20 border-amber-400/70 text-amber-300'
                      : 'bg-[#111827] border-slate-800 text-slate-300'
                  }`}
                >
                  <Pin className={`w-4 h-4 ${pinnedOnly ? 'fill-amber-400 text-amber-400' : ''}`} />
                  {pinnedVisibleCount > 0 ? (
                    <span className="font-mono text-xs font-bold tabular-nums">{pinnedVisibleCount}</span>
                  ) : null}
                </button>

                <button
                  type="button"
                  onClick={() => setMobileFiltersOpen((v) => !v)}
                  aria-expanded={mobileFiltersOpen}
                  className={`relative inline-flex items-center gap-1 px-2.5 h-10 rounded-xl border text-xs font-semibold shrink-0 transition-colors ${
                    mobileFiltersOpen || activeExtraFiltersCount > 0
                      ? 'bg-amber-400/15 border-amber-400/60 text-amber-300'
                      : 'bg-[#111827] border-slate-800 text-slate-200'
                  }`}
                >
                  <SlidersHorizontal className="w-4 h-4" />
                  <span>Filtres</span>
                  {activeExtraFiltersCount > 0 ? (
                    <span className="px-1.5 py-0.5 rounded-full bg-amber-400 text-slate-950 font-mono text-[10px] font-bold leading-none">
                      {activeExtraFiltersCount}
                    </span>
                  ) : null}
                </button>
              </div>

              {/* Ruban horizontal 1 ligne des mécaniques favorites */}
              <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar pb-0.5">
                {data.profile.topMechanics.map((m) => (
                  <button
                    key={m.name}
                    type="button"
                    onClick={() => setSearchQuery((prev) => (prev === m.name ? '' : m.name))}
                    className={`px-2.5 py-1 rounded-full border text-xs font-medium whitespace-nowrap shrink-0 transition-colors ${
                      searchQuery.toLowerCase() === m.name.toLowerCase()
                        ? 'bg-amber-400/20 border-amber-400/70 text-amber-200'
                        : 'bg-[#111827] border-slate-800 text-slate-300'
                    }`}
                  >
                    {m.name}
                  </button>
                ))}
              </div>

              {/* Tiroir de filtres & tri avancés (ouvert à la demande sur iPhone) */}
              {mobileFiltersOpen ? (
                <div className="rounded-2xl bg-[#111827] border border-slate-800 p-3.5 space-y-3">
                  <div className="grid grid-cols-1 gap-2.5">
                    {/* Sélecteur de tri rapide (16px pour éviter le zoom iOS) */}
                    <div className="space-y-1">
                      <label htmlFor="m-sort" className="text-xs font-medium text-slate-400 flex items-center gap-1.5">
                        <ArrowUpDown className="w-3.5 h-3.5 text-slate-500" />
                        <span>Trier par</span>
                      </label>
                      {viewMode === 'upcoming' ? (
                        <select
                          id="m-sort"
                          value={upcomingSort}
                          onChange={(e) => setUpcomingSort(e.target.value as UpcomingSort)}
                          className="w-full min-w-0 px-3 py-2 rounded-xl bg-[#090D16] border border-slate-800 text-base text-slate-100 focus:outline-none focus:border-amber-400/70"
                        >
                          <option value="affinity">Affinité %</option>
                          <option value="new">Nouveautés d’abord</option>
                          <option value="release_date">Date de sortie (proche → lointaine)</option>
                        </select>
                      ) : (
                        <select
                          id="m-sort"
                          value={dealSort}
                          onChange={(e) => setDealSort(e.target.value as DealSort)}
                          className="w-full min-w-0 px-3 py-2 rounded-xl bg-[#090D16] border border-slate-800 text-base text-slate-100 focus:outline-none focus:border-amber-400/70"
                        >
                          <option value="affinity">Affinité %</option>
                          <option value="new">Nouveautés d’abord</option>
                          <option value="discount">Réduction %</option>
                          <option value="price_asc">Prix croissant</option>
                        </select>
                      )}
                    </div>

                    <div className="space-y-1">
                      <label htmlFor="m-shop" className="text-xs font-medium text-slate-400">
                        Boutique
                      </label>
                      <select
                        id="m-shop"
                        value={selectedShop}
                        onChange={(e) => setSelectedShop(e.target.value)}
                        className="w-full min-w-0 px-3 py-2 rounded-xl bg-[#090D16] border border-slate-800 text-base text-slate-100 focus:outline-none focus:border-amber-400/70"
                      >
                        <option value="all">Toutes les boutiques</option>
                        {allShops.map((shop) => (
                          <option key={shop} value={shop}>
                            {shop}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="grid grid-cols-2 gap-2.5">
                      <div className="space-y-1">
                        <label htmlFor="m-disc" className="text-xs font-medium text-slate-400">
                          Réduction min.
                        </label>
                        <select
                          id="m-disc"
                          value={minDiscount}
                          onChange={(e) => setMinDiscount(Number(e.target.value))}
                          className="w-full min-w-0 px-3 py-2 rounded-xl bg-[#090D16] border border-slate-800 text-base text-slate-100 focus:outline-none focus:border-amber-400/70"
                        >
                          <option value={0}>Toutes</option>
                          <option value={20}>≥ 20 %</option>
                          <option value={30}>≥ 30 %</option>
                          <option value={40}>≥ 40 %</option>
                          <option value={50}>≥ 50 %</option>
                        </select>
                      </div>

                      <div className="space-y-1">
                        <span className="block text-xs font-medium text-slate-400">Affichage</span>
                        <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-[#090D16] border border-slate-800 h-[42px]">
                          <button
                            type="button"
                            onClick={() => setDensity('visual')}
                            className={`rounded-lg text-xs font-semibold ${
                              density === 'visual' ? 'bg-amber-400/20 text-amber-300' : 'text-slate-400'
                            }`}
                          >
                            Compact
                          </button>
                          <button
                            type="button"
                            onClick={() => setDensity('detailed')}
                            className={`rounded-lg text-xs font-semibold ${
                              density === 'detailed' ? 'bg-slate-800 text-white' : 'text-slate-400'
                            }`}
                          >
                            Fiches
                          </button>
                        </div>
                      </div>
                    </div>

                    <div className="space-y-1">
                      <span className="block text-xs font-medium text-slate-400">Nombre de joueurs</span>
                      <div className="grid grid-cols-4 gap-1 p-1 rounded-xl bg-[#090D16] border border-slate-800">
                        {(
                          [
                            ['all', 'Tous'],
                            ['solo', 'Solo'],
                            ['2p', '2 j'],
                            ['3plus', '3+ j'],
                          ] as const
                        ).map(([val, label]) => (
                          <button
                            key={val}
                            type="button"
                            onClick={() => setPlayerFilter(val)}
                            className={`py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                              playerFilter === val ? 'bg-slate-800 text-white' : 'text-slate-400'
                            }`}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center justify-between pt-2 border-t border-slate-800 text-xs text-slate-400">
                    <span className="font-mono">Maj : {formatFrenchDate(data.profile.lastScanAt)}</span>
                    {hasActiveFilters ? (
                      <button
                        type="button"
                        onClick={resetFilters}
                        className="text-amber-300 font-semibold"
                      >
                        Réinitialiser
                      </button>
                    ) : null}
                  </div>
                </div>
              ) : null}
            </section>

            {/* ==================== CONTRÔLES TABLETTE / DESKTOP (md+) ==================== */}
            <section className="hidden md:block rounded-xl bg-[#111827]/95 border border-slate-800/90 px-4 py-3 space-y-2.5">
              {/* Ligne 1 : Rappel profil ludique + Top mécaniques cliquables */}
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-xs">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-slate-400 font-medium mr-1">Vos goûts :</span>
                  {data.profile.topMechanics.map((m) => (
                    <button
                      key={m.name}
                      type="button"
                      onClick={() => setSearchQuery((prev) => (prev === m.name ? '' : m.name))}
                      className={`px-2 py-0.5 rounded-md border text-[11px] font-medium transition-colors cursor-pointer ${
                        searchQuery.toLowerCase() === m.name.toLowerCase()
                          ? 'bg-amber-400/20 border-amber-400/70 text-amber-200'
                          : 'bg-[#090D16] border-slate-800 text-slate-300 hover:border-slate-600 hover:text-white'
                      }`}
                    >
                      {m.name}
                    </button>
                  ))}
                </div>

                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-400 font-mono tabular-nums">
                  <span>
                    <strong className="text-slate-100">{data.profile.ownedCount}</strong> possédés
                  </span>
                  <span className="text-slate-700">·</span>
                  <span>
                    <strong className="text-amber-400">{data.profile.wishlistCount}</strong> wishlist
                  </span>
                  {data.excludedOwnedCount > 0 ? (
                    <>
                      <span className="text-slate-700">·</span>
                      <span className="text-emerald-400/90">{data.excludedOwnedCount} exclus</span>
                    </>
                  ) : null}
                  <span className="text-slate-700">·</span>
                  <span>Scan : {formatFrenchDate(data.profile.lastScanAt)}</span>
                </div>
              </div>

              {/* Ligne 2 : Filtres temps réel + Tri + Sélecteurs de vue & Galerie/Détaillé */}
              <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-800/80">
                <div className="relative flex-1 min-w-[180px]">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Rechercher jeu, mécanique, auteur, boutique…"
                    className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-[#090D16] border border-slate-800 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
                  />
                </div>

                {/* Sélecteur de tri rapide Desktop */}
                <div className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#090D16] border border-slate-800 text-xs">
                  <ArrowUpDown className="w-3 h-3 text-slate-500 shrink-0" />
                  {viewMode === 'promos' ? (
                    <select
                      aria-label="Trier les promotions"
                      value={dealSort}
                      onChange={(e) => setDealSort(e.target.value as DealSort)}
                      className="bg-transparent text-slate-200 focus:outline-none cursor-pointer"
                    >
                      <option value="affinity" className="bg-[#090D16]">Tri : Affinité %</option>
                      <option value="new" className="bg-[#090D16]">Nouveautés d’abord</option>
                      <option value="discount" className="bg-[#090D16]">Réduction %</option>
                      <option value="price_asc" className="bg-[#090D16]">Prix croissant</option>
                    </select>
                  ) : viewMode === 'upcoming' ? (
                    <select
                      aria-label="Trier les futures sorties"
                      value={upcomingSort}
                      onChange={(e) => setUpcomingSort(e.target.value as UpcomingSort)}
                      className="bg-transparent text-slate-200 focus:outline-none cursor-pointer"
                    >
                      <option value="affinity" className="bg-[#090D16]">Tri : Affinité %</option>
                      <option value="new" className="bg-[#090D16]">Nouveautés d’abord</option>
                      <option value="release_date" className="bg-[#090D16]">Date de sortie (proche → lointaine)</option>
                    </select>
                  ) : (
                    <select
                      aria-label="Trier les résultats"
                      value={desktopSplitSortValue}
                      onChange={(e) => handleDesktopSplitSortChange(e.target.value)}
                      className="bg-transparent text-slate-200 focus:outline-none cursor-pointer"
                    >
                      <optgroup label="Commun" className="bg-[#090D16]">
                        <option value="affinity" className="bg-[#090D16]">Tri : Affinité %</option>
                        <option value="new" className="bg-[#090D16]">Nouveautés d’abord</option>
                      </optgroup>
                      <optgroup label="Promos" className="bg-[#090D16]">
                        <option value="discount" className="bg-[#090D16]">Promos : Réduction %</option>
                        <option value="price_asc" className="bg-[#090D16]">Promos : Prix croissant</option>
                      </optgroup>
                      <optgroup label="Futures sorties" className="bg-[#090D16]">
                        <option value="release_date" className="bg-[#090D16]">Sorties : Date (proche → lointaine)</option>
                      </optgroup>
                    </select>
                  )}
                </div>

                <select
                  aria-label="Filtrer par boutique"
                  value={selectedShop}
                  onChange={(e) => setSelectedShop(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-[#090D16] border border-slate-800 text-xs text-slate-200 focus:outline-none focus:border-amber-400/70 cursor-pointer max-w-[180px]"
                >
                  <option value="all">Toutes boutiques</option>
                  {allShops.map((shop) => (
                    <option key={shop} value={shop}>
                      {shop}
                    </option>
                  ))}
                </select>

                <div className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#090D16] border border-slate-800 text-xs">
                  <SlidersHorizontal className="w-3 h-3 text-slate-500" />
                  <select
                    aria-label="Pourcentage de réduction minimum"
                    value={minDiscount}
                    onChange={(e) => setMinDiscount(Number(e.target.value))}
                    className="bg-transparent text-slate-200 focus:outline-none font-mono tabular-nums cursor-pointer"
                  >
                    <option value={0} className="bg-[#090D16]">Réduc : Toutes</option>
                    <option value={20} className="bg-[#090D16]">≥ 20 %</option>
                    <option value={30} className="bg-[#090D16]">≥ 30 %</option>
                    <option value={40} className="bg-[#090D16]">≥ 40 %</option>
                    <option value={50} className="bg-[#090D16]">≥ 50 %</option>
                  </select>
                </div>

                {/* Format joueurs */}
                <div className="flex items-center gap-0.5 p-0.5 rounded-lg bg-[#090D16] border border-slate-800">
                  {(
                    [
                      ['all', 'Tous'],
                      ['solo', 'Solo'],
                      ['2p', '2 j'],
                      ['3plus', '3+ j'],
                    ] as const
                  ).map(([val, label]) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => setPlayerFilter(val)}
                      className={`px-2 py-1 rounded-md text-[11px] font-medium transition-colors whitespace-nowrap cursor-pointer ${
                        playerFilter === val
                          ? 'bg-slate-800 text-white'
                          : 'text-slate-400 hover:text-slate-200'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                {/* Wishlist uniquement */}
                <button
                  type="button"
                  onClick={() => setWishlistOnly((v) => !v)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors whitespace-nowrap cursor-pointer ${
                    wishlistOnly
                      ? 'bg-amber-400/15 border-amber-400/70 text-amber-300'
                      : 'bg-[#090D16] border-slate-800 text-slate-300 hover:border-slate-700'
                  }`}
                >
                  <Star className={`w-3.5 h-3.5 ${wishlistOnly ? 'fill-amber-400 text-amber-400' : 'text-slate-400'}`} />
                  <span>Wishlist</span>
                </button>

                {/* Épinglés uniquement */}
                <button
                  type="button"
                  onClick={() => setPinnedOnly((v) => !v)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors whitespace-nowrap cursor-pointer ${
                    pinnedOnly
                      ? 'bg-amber-400/15 border-amber-400/70 text-amber-300'
                      : 'bg-[#090D16] border-slate-800 text-slate-300 hover:border-slate-700'
                  }`}
                >
                  <Pin className={`w-3.5 h-3.5 ${pinnedOnly ? 'fill-amber-400 text-amber-400' : 'text-slate-400'}`} />
                  <span>Épinglés ({pinnedVisibleCount})</span>
                </button>

                {hasActiveFilters ? (
                  <button
                    type="button"
                    onClick={resetFilters}
                    className="text-xs text-slate-400 hover:text-amber-300 px-1.5 cursor-pointer"
                  >
                    Réinitialiser
                  </button>
                ) : null}

                {/* Sélecteur Colonnes */}
                <div className="flex items-center gap-0.5 p-0.5 rounded-lg bg-[#090D16] border border-slate-800 ml-auto">
                  <button
                    type="button"
                    onClick={() => setViewMode('split')}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors whitespace-nowrap cursor-pointer ${
                      viewMode === 'split' ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <Columns2 className="w-3 h-3" />
                    <span>2 col.</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode('promos')}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors whitespace-nowrap cursor-pointer ${
                      viewMode === 'promos' ? 'bg-slate-800 text-emerald-300' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    Promos ({filteredDeals.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode('upcoming')}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors whitespace-nowrap cursor-pointer ${
                      viewMode === 'upcoming' ? 'bg-slate-800 text-sky-300' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    Sorties ({filteredUpcoming.length})
                  </button>
                </div>

                {/* Toggle Galerie Visuelle / Liste Détaillée */}
                <div className="flex items-center gap-0.5 p-0.5 rounded-lg bg-[#090D16] border border-slate-800">
                  <button
                    type="button"
                    onClick={() => setDensity('visual')}
                    title="Vue Galerie Visuelle (jaquettes en vedette)"
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors cursor-pointer ${
                      density === 'visual' ? 'bg-amber-400/20 text-amber-300' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <LayoutGrid className="w-3 h-3" />
                    <span>Galerie</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setDensity('detailed')}
                    title="Vue Liste Détaillée (résumés complets)"
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors cursor-pointer ${
                      density === 'detailed' ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <List className="w-3 h-3" />
                    <span>Fiches</span>
                  </button>
                </div>
              </div>
            </section>

            {/* Bandeau discret des nouveautés depuis la dernière visite */}
            {visibleNewCount > 0 ? (
              <div className="flex items-center justify-between gap-3 px-3.5 py-2 rounded-xl bg-cyan-950/35 border border-cyan-500/30 text-xs">
                <div className="flex items-center gap-2 text-cyan-200 min-w-0">
                  <Sparkles className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                  <span className="truncate">
                    <strong className="font-mono tabular-nums">{visibleNewCount}</strong> nouveauté{visibleNewCount > 1 ? 's' : ''} depuis votre dernière visite
                  </span>
                </div>
                <button
                  type="button"
                  onClick={markAllSeen}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-400/35 text-cyan-200 font-semibold whitespace-nowrap shrink-0 transition-colors cursor-pointer"
                >
                  <CheckCheck className="w-3.5 h-3.5" />
                  <span>Tout marquer comme vu</span>
                </button>
              </div>
            ) : null}

            {/* Division visuelle : 1 onglet actif sur mobile, 2 grandes colonnes côte à côte sur desktop */}
            <div
              className={`grid gap-5 sm:gap-6 items-start min-w-0 ${
                viewMode === 'split' ? 'grid-cols-1 xl:grid-cols-2' : 'grid-cols-1'
              }`}
            >
              {/* Colonne gauche : Promos & Bons Plans */}
              {viewMode !== 'upcoming' ? (
                <section className="space-y-3 min-w-0">
                  <div className="hidden md:flex items-center justify-between gap-3 pb-2 border-b border-slate-800/90">
                    <div className="flex items-center gap-2">
                      <Tag className="w-4 h-4 text-emerald-400" />
                      <h1 className="text-base font-bold text-white tracking-tight">
                        Veille des Promos & Bons Plans
                      </h1>
                    </div>
                    <span className="font-mono text-xs text-emerald-400/90 tabular-nums">
                      {filteredDeals.length} offre{filteredDeals.length > 1 ? 's' : ''}
                    </span>
                  </div>

                  {filteredDeals.length === 0 ? (
                    <div className="p-6 sm:p-8 rounded-2xl bg-[#111827] border border-slate-800 text-center space-y-2">
                      <p className="text-sm font-medium text-slate-200">
                        Aucune promotion ne correspond à vos filtres actuels.
                      </p>
                      {hasActiveFilters ? (
                        <button
                          type="button"
                          onClick={resetFilters}
                          className="mt-2 px-4 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-100 cursor-pointer"
                        >
                          Afficher toutes les offres
                        </button>
                      ) : null}
                    </div>
                  ) : (
                    <div
                      className={
                        density === 'visual'
                          ? viewMode === 'split'
                            ? 'grid grid-cols-1 sm:grid-cols-2 gap-2.5 sm:gap-3.5'
                            : 'grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2.5 sm:gap-4'
                          : 'space-y-3'
                      }
                    >
                      {filteredDeals.map((deal) => {
                        const key = getStableGameKey(deal);
                        return (
                          <GameCard
                            key={deal.id}
                            kind="deal"
                            item={deal}
                            density={density}
                            aiAvailable={data.profile.aiAvailable}
                            isNew={isNew(key)}
                            isPinned={isPinned(key)}
                            onTogglePin={() => togglePin(key)}
                            onDismiss={() => dismissItem(key)}
                            onRequestAiExplain={handleAiExplain}
                            onOpenDetail={openDetailModal}
                          />
                        );
                      })}
                    </div>
                  )}

                  {/* Offres masquées (Promos) */}
                  {dismissedDeals.length > 0 ? (
                    <div className="pt-2 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => setShowDismissedDeals((v) => !v)}
                          className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200 transition-colors cursor-pointer"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          <span>
                            {showDismissedDeals
                              ? 'Replier les offres masquées'
                              : `Afficher les ${dismissedDeals.length} offre${dismissedDeals.length > 1 ? 's' : ''} masquée${dismissedDeals.length > 1 ? 's' : ''}`}
                          </span>
                        </button>

                        {showDismissedDeals ? (
                          <button
                            type="button"
                            onClick={() => {
                              restoreAllDismissed();
                              setShowDismissedDeals(false);
                              setShowDismissedUpcoming(false);
                            }}
                            className="inline-flex items-center gap-1 text-xs text-amber-300 hover:text-amber-200 font-medium cursor-pointer"
                          >
                            <RotateCcw className="w-3 h-3" />
                            <span>Tout restaurer</span>
                          </button>
                        ) : null}
                      </div>

                      {showDismissedDeals ? (
                        <div className="rounded-xl bg-[#111827]/70 border border-slate-800 divide-y divide-slate-800/80">
                          {dismissedDeals.map((deal) => {
                            const key = getStableGameKey(deal);
                            return (
                              <div key={deal.id} className="flex items-center justify-between gap-3 px-3.5 py-2.5">
                                <div className="min-w-0">
                                  <div className="text-xs font-medium text-slate-300 truncate">{deal.title}</div>
                                  <div className="text-[11px] text-slate-500 font-mono">
                                    {deal.promoPrice.toFixed(2).replace('.', ',')} € · {deal.shop}
                                  </div>
                                </div>
                                <button
                                  type="button"
                                  onClick={() => restoreItem(key)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 font-medium shrink-0 cursor-pointer"
                                >
                                  <RotateCcw className="w-3 h-3" />
                                  <span>Restaurer</span>
                                </button>
                              </div>
                            );
                          })}
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </section>
              ) : null}

              {/* Colonne droite : Futures Sorties */}
              {viewMode !== 'promos' ? (
                <section className="space-y-3 min-w-0">
                  <div className="hidden md:flex items-center justify-between gap-3 pb-2 border-b border-slate-800/90">
                    <div className="flex items-center gap-2">
                      <CalendarClock className="w-4 h-4 text-sky-400" />
                      <h2 className="text-base font-bold text-white tracking-tight">
                        Veille des Futures Sorties
                      </h2>
                    </div>
                    <span className="font-mono text-xs text-sky-400/90 tabular-nums">
                      {filteredUpcoming.length} titre{filteredUpcoming.length > 1 ? 's' : ''}
                    </span>
                  </div>

                  {filteredUpcoming.length === 0 ? (
                    <div className="p-6 sm:p-8 rounded-2xl bg-[#111827] border border-slate-800 text-center space-y-2">
                      <p className="text-sm font-medium text-slate-200">
                        Aucune sortie à venir ne correspond à vos critères.
                      </p>
                      {hasActiveFilters ? (
                        <button
                          type="button"
                          onClick={resetFilters}
                          className="mt-2 px-4 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-100 cursor-pointer"
                        >
                          Réinitialiser les filtres
                        </button>
                      ) : null}
                    </div>
                  ) : (
                    <div
                      className={
                        density === 'visual'
                          ? viewMode === 'split'
                            ? 'grid grid-cols-1 sm:grid-cols-2 gap-2.5 sm:gap-3.5'
                            : 'grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2.5 sm:gap-4'
                          : 'space-y-3'
                      }
                    >
                      {filteredUpcoming.map((release) => {
                        const key = getStableGameKey(release);
                        return (
                          <GameCard
                            key={release.id}
                            kind="upcoming"
                            item={release}
                            density={density}
                            aiAvailable={data.profile.aiAvailable}
                            isNew={isNew(key)}
                            isPinned={isPinned(key)}
                            onTogglePin={() => togglePin(key)}
                            onDismiss={() => dismissItem(key)}
                            onRequestAiExplain={handleAiExplain}
                            onOpenDetail={openDetailModal}
                          />
                        );
                      })}
                    </div>
                  )}

                  {/* Sorties masquées */}
                  {dismissedUpcoming.length > 0 ? (
                    <div className="pt-2 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => setShowDismissedUpcoming((v) => !v)}
                          className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200 transition-colors cursor-pointer"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          <span>
                            {showDismissedUpcoming
                              ? 'Replier les offres masquées'
                              : `Afficher les ${dismissedUpcoming.length} offre${dismissedUpcoming.length > 1 ? 's' : ''} masquée${dismissedUpcoming.length > 1 ? 's' : ''}`}
                          </span>
                        </button>

                        {showDismissedUpcoming ? (
                          <button
                            type="button"
                            onClick={() => {
                              restoreAllDismissed();
                              setShowDismissedDeals(false);
                              setShowDismissedUpcoming(false);
                            }}
                            className="inline-flex items-center gap-1 text-xs text-amber-300 hover:text-amber-200 font-medium cursor-pointer"
                          >
                            <RotateCcw className="w-3 h-3" />
                            <span>Tout restaurer</span>
                          </button>
                        ) : null}
                      </div>

                      {showDismissedUpcoming ? (
                        <div className="rounded-xl bg-[#111827]/70 border border-slate-800 divide-y divide-slate-800/80">
                          {dismissedUpcoming.map((rel) => {
                            const key = getStableGameKey(rel);
                            return (
                              <div key={rel.id} className="flex items-center justify-between gap-3 px-3.5 py-2.5">
                                <div className="min-w-0">
                                  <div className="text-xs font-medium text-slate-300 truncate">{rel.title}</div>
                                  <div className="text-[11px] text-slate-500 font-mono">
                                    {rel.releaseDate} · {rel.shop}
                                  </div>
                                </div>
                                <button
                                  type="button"
                                  onClick={() => restoreItem(key)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 font-medium shrink-0 cursor-pointer"
                                >
                                  <RotateCcw className="w-3 h-3" />
                                  <span>Restaurer</span>
                                </button>
                              </div>
                            );
                          })}
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </section>
              ) : null}
            </div>
          </>
        ) : page === 'library' ? (
          <LibraryView
            profileUrl={data.profile.myludoProfileUrl}
            ownedCount={data.profile.ownedCount}
            wishlistCount={data.profile.wishlistCount}
            isStaticMode={isStaticMode}
            onDataUpdated={(updated) => setData(updated)}
          />
        ) : page === 'config' ? (
          <SourcesConfigView
            config={data.config}
            logs={data.lastScanLogs}
            isStaticMode={isStaticMode}
            onConfigSaved={(updated) => setData(updated)}
          />
        ) : (
          <AutomationView isStaticMode={isStaticMode} />
        )}
      </main>

      <footer className="border-t border-slate-800/80 mt-8 safe-bottom">
        <div className="max-w-[1560px] mx-auto px-3 sm:px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 text-xs text-slate-500">
          <span>LudoRadar · Veille ludique France</span>
          <span>Touchez un jeu pour voir sa fiche complète</span>
        </div>
      </footer>

      {/* Bouton flottant retour en haut sur mobile */}
      {showScrollTop ? (
        <button
          type="button"
          onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
          aria-label="Remonter en haut"
          className="fixed bottom-5 right-4 z-40 p-3 rounded-full bg-amber-400 text-slate-950 shadow-xl shadow-black/50 border border-amber-300/60 active:scale-95 transition-transform cursor-pointer"
        >
          <ArrowUp className="w-4 h-4" />
        </button>
      ) : null}

      {selectedModal ? (() => {
        const modalKey = getStableGameKey(selectedModal.item);
        return (
          <GameDetailModal
            kind={selectedModal.kind}
            item={selectedModal.item}
            coverSrc={selectedModal.coverSrc}
            aiAvailable={data?.profile.aiAvailable ?? false}
            isNew={isNew(modalKey)}
            isPinned={isPinned(modalKey)}
            onTogglePin={() => togglePin(modalKey)}
            onDismiss={() => dismissItem(modalKey)}
            onRequestAiExplain={handleAiExplain}
            onClose={() => setSelectedModal(null)}
          />
        );
      })() : null}
    </div>
  );
}
