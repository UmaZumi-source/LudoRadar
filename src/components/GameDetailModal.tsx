import { useEffect, useState } from 'react';
import {
  ArrowUpRight,
  Calendar,
  Clock,
  Layers,
  Loader2,
  Sparkles,
  Star,
  Tag,
  Users,
  X,
} from 'lucide-react';
import type { DealItem, UpcomingRelease } from '../types.ts';

interface GameDetailModalProps {
  kind: 'deal' | 'upcoming';
  item: DealItem | UpcomingRelease;
  coverSrc: string;
  aiAvailable: boolean;
  onRequestAiExplain: (kind: 'deal' | 'upcoming', id: string) => Promise<void>;
  onClose: () => void;
}

function formatEur(price: number): string {
  return price.toFixed(2).replace('.', ',') + ' €';
}

function getSafeExternalUrl(url: string): string {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
      return parsed.toString();
    }
  } catch {
    // ignore
  }
  return '#';
}

export function GameDetailModal({
  kind,
  item,
  coverSrc,
  aiAvailable,
  onRequestAiExplain,
  onClose,
}: GameDetailModalProps) {
  const safeFallback = item.specs.fallbackCoverUrl?.startsWith('/')
    ? `.${item.specs.fallbackCoverUrl}`
    : item.specs.fallbackCoverUrl;
  const [imgSrc, setImgSrc] = useState(coverSrc || safeFallback);
  const [imgFailed, setImgFailed] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const isDeal = kind === 'deal';
  const deal = isDeal ? (item as DealItem) : null;
  const upcoming = !isDeal ? (item as UpcomingRelease) : null;

  const handleImageError = () => {
    if (imgSrc !== safeFallback && safeFallback) {
      setImgSrc(safeFallback);
    } else {
      setImgFailed(true);
    }
  };

  const handleAiClick = async () => {
    setAiLoading(true);
    try {
      await onRequestAiExplain(kind, item.id);
    } finally {
      setAiLoading(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-6 bg-black/80 backdrop-blur-sm"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={item.title}
    >
      <div
        className="relative w-full max-w-3xl rounded-t-3xl sm:rounded-2xl bg-[#111827] border-t sm:border border-slate-700/80 shadow-2xl overflow-hidden max-h-[92dvh] flex flex-col md:flex-row"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          onClick={onClose}
          aria-label="Fermer la fiche"
          className="absolute top-3 right-3 sm:top-3.5 sm:right-3.5 z-30 p-2.5 sm:p-2 rounded-full bg-slate-950/85 hover:bg-slate-800 text-slate-200 hover:text-white border border-slate-700/80 transition-colors cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>

        {/* Conteneur défilant sur mobile (jaquette + détails ensemble), séparé en 2 colonnes sur desktop */}
        <div className="flex-1 min-h-0 overflow-y-auto md:overflow-visible flex flex-col md:flex-row">
          {/* Grande jaquette HD avec halo ambiant */}
          <div className="relative md:w-[320px] shrink-0 h-52 sm:h-64 md:h-auto md:min-h-[420px] bg-slate-950 flex items-center justify-center overflow-hidden p-4 sm:p-5">
            {!imgFailed ? (
              <>
                <img
                  src={imgSrc}
                  alt=""
                  aria-hidden="true"
                  referrerPolicy="no-referrer"
                  className="absolute inset-0 w-full h-full object-cover scale-125 blur-2xl opacity-35 saturate-150 pointer-events-none"
                />
                <div className="absolute inset-0 bg-gradient-to-t from-slate-950/75 via-transparent to-slate-950/40 pointer-events-none" />
                <img
                  src={imgSrc}
                  alt={`Boîte du jeu ${item.title}`}
                  referrerPolicy="no-referrer"
                  onError={handleImageError}
                  className="relative z-10 max-h-full md:max-h-[340px] max-w-full object-contain rounded-lg drop-shadow-[0_18px_28px_rgba(0,0,0,0.75)]"
                />
              </>
            ) : (
              <div className="flex flex-col items-center text-slate-500">
                <Layers className="w-10 h-10 mb-2" />
                <span className="text-xs text-center px-4">{item.title}</span>
              </div>
            )}

            {/* Ruban prix / date */}
            {isDeal && deal ? (
              <div className="absolute top-3 left-3 sm:top-3.5 sm:left-3.5 z-20 px-2.5 py-1 rounded-md bg-emerald-600 text-white font-mono text-xs font-bold tabular-nums shadow-md">
                -{deal.discountPercent} %
              </div>
            ) : upcoming ? (
              <div className="absolute top-3 left-3 sm:top-3.5 sm:left-3.5 z-20 max-w-[calc(100%-64px)] truncate px-2.5 py-1 rounded-md bg-sky-600 text-white font-mono text-xs font-semibold shadow-md inline-flex items-center gap-1.5">
                <Calendar className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate">{upcoming.releaseDate}</span>
              </div>
            ) : null}

            {item.specs.bggRating ? (
              <div className="absolute bottom-3 right-3 sm:bottom-3.5 sm:right-3.5 z-20 px-2 py-0.5 rounded bg-slate-950/90 text-slate-100 font-mono text-xs font-semibold border border-slate-700/80">
                BGG {item.specs.bggRating.toFixed(1)}
              </div>
            ) : null}
          </div>

          {/* Détails complets */}
          <div className="flex-1 min-w-0 md:overflow-y-auto flex flex-col justify-between">
            <div className="p-4 sm:p-6 space-y-3.5">
              <div className="flex flex-wrap items-center gap-2 md:pr-8 text-xs font-semibold">
                {item.isWishlist ? (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-amber-400/15 text-amber-300 border border-amber-400/30">
                    <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />
                    Wishlist {item.wishlistDesire ? `(${item.wishlistDesire}/10)` : ''}
                  </span>
                ) : null}

                <span
                  className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full font-mono tabular-nums ${
                    item.affinityScore >= 85
                      ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                      : 'bg-sky-500/15 text-sky-300 border border-sky-500/30'
                  }`}
                >
                  Affinité {item.affinityScore} %
                </span>

                {item.expansion.isExpansion ? (
                  <span className="px-2.5 py-0.5 rounded-full bg-slate-800 text-emerald-300 border border-slate-700 break-words">
                    {item.expansion.baseGameStatus === 'owned'
                      ? `Extension · Base possédée (${item.expansion.baseGameTitle})`
                      : item.expansion.baseGameStatus === 'wishlist'
                        ? `Extension · Base en wishlist (${item.expansion.baseGameTitle})`
                        : 'Extension'}
                  </span>
                ) : null}
              </div>

              <h2 className="text-lg sm:text-xl font-bold text-white leading-snug tracking-tight break-words">
                {item.title}
              </h2>

              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-300 font-mono tabular-nums">
                <span className="inline-flex items-center gap-1.5">
                  <Users className="w-3.5 h-3.5 text-slate-400" />
                  {item.specs.playersLabel}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 text-slate-400" />
                  {item.specs.durationLabel}
                </span>
                <span>{item.specs.ageLabel}</span>
              </div>

              {/* Badges mécaniques */}
              <div className="flex flex-wrap gap-1.5">
                {item.specs.mechanics.map((mech) => (
                  <span
                    key={mech}
                    className="px-2.5 py-0.5 rounded-md bg-slate-800/90 border border-slate-700/80 text-xs sm:text-[11px] font-medium text-slate-200"
                  >
                    {mech}
                  </span>
                ))}
                {item.specs.themes.slice(0, 2).map((th) => (
                  <span
                    key={th}
                    className="px-2.5 py-0.5 rounded-md bg-[#0B1120] border border-slate-800 text-xs sm:text-[11px] text-slate-400"
                  >
                    {th}
                  </span>
                ))}
              </div>

              {/* Auteurs / Éditeurs */}
              {(item.specs.authors.length > 0 || item.specs.publishers.length > 0) ? (
                <div className="text-xs text-slate-400 space-y-0.5 break-words">
                  {item.specs.authors.length > 0 ? (
                    <div>
                      <span className="text-slate-500">Auteur(s) : </span>
                      <span className="text-slate-200">{item.specs.authors.join(', ')}</span>
                    </div>
                  ) : null}
                  {item.specs.publishers.length > 0 ? (
                    <div>
                      <span className="text-slate-500">Éditeur(s) : </span>
                      <span className="text-slate-200">{item.specs.publishers.join(', ')}</span>
                    </div>
                  ) : null}
                </div>
              ) : null}

              {/* Résumé VF */}
              <p className="text-sm leading-relaxed text-slate-200 break-words">{item.specs.summaryFr}</p>

              {/* Bloc Pourquoi il vous correspond */}
              <div className="p-3.5 rounded-xl bg-[#0B1120] border border-amber-400/20 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs sm:text-[11px] font-semibold text-amber-400">
                    Pourquoi ce jeu vous correspond
                  </span>
                  {item.aiEnhanced ? (
                    <span className="text-[11px] text-slate-500">Enrichi par Gemini</span>
                  ) : null}
                </div>
                <p className="text-sm sm:text-xs leading-relaxed text-slate-200 break-words">{item.matchReason}</p>
              </div>
            </div>

            {/* Pied modal Desktop */}
            <div className="hidden md:flex flex-wrap items-center justify-between gap-3 px-6 py-4 border-t border-slate-800">
              {isDeal && deal ? (
                <div className="flex items-baseline gap-2.5">
                  <span className="font-mono text-2xl font-bold text-emerald-400 tabular-nums">
                    {formatEur(deal.promoPrice)}
                  </span>
                  <span className="font-mono text-sm text-slate-500 line-through tabular-nums">
                    {formatEur(deal.originalPrice)}
                  </span>
                  <span className="text-xs text-slate-400 inline-flex items-center gap-1">
                    <Tag className="w-3 h-3" />
                    {deal.shop}
                  </span>
                </div>
              ) : upcoming ? (
                <div className="flex items-baseline gap-2.5">
                  {upcoming.preorderPrice ? (
                    <span className="font-mono text-xl font-bold text-sky-300 tabular-nums">
                      {formatEur(upcoming.preorderPrice)}
                    </span>
                  ) : (
                    <span className="text-xs text-slate-400">Prix à confirmer</span>
                  )}
                  <span className="text-xs text-slate-400">{upcoming.shop}</span>
                </div>
              ) : null}

              <div className="flex items-center gap-2">
                {aiAvailable ? (
                  <button
                    type="button"
                    onClick={handleAiClick}
                    disabled={aiLoading}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    {aiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5 text-amber-400" />}
                    <span>Résumé IA</span>
                  </button>
                ) : null}

                <a
                  href={getSafeExternalUrl(item.url)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-bold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors"
                >
                  <span>{isDeal ? 'Voir l’offre' : 'Voir la précommande'}</span>
                  <ArrowUpRight className="w-4 h-4" />
                </a>
              </div>
            </div>
          </div>
        </div>

        {/* Barre d'action fixe en bas sur mobile (toujours accessible sans scroller) */}
        <div className="md:hidden shrink-0 flex items-center justify-between gap-3 px-4 pt-3 safe-bottom bg-[#0D1424] border-t border-slate-800">
          {isDeal && deal ? (
            <div className="min-w-0">
              <div className="flex items-baseline gap-2">
                <span className="font-mono text-xl font-bold text-emerald-400 tabular-nums whitespace-nowrap">
                  {formatEur(deal.promoPrice)}
                </span>
                <span className="font-mono text-xs text-slate-500 line-through tabular-nums whitespace-nowrap">
                  {formatEur(deal.originalPrice)}
                </span>
              </div>
              <div className="text-xs text-slate-400 truncate">{deal.shop}</div>
            </div>
          ) : upcoming ? (
            <div className="min-w-0">
              <div className="font-mono text-lg font-bold text-sky-300 tabular-nums whitespace-nowrap">
                {upcoming.preorderPrice ? formatEur(upcoming.preorderPrice) : 'À confirmer'}
              </div>
              <div className="text-xs text-slate-400 truncate">{upcoming.shop}</div>
            </div>
          ) : null}

          <div className="flex items-center gap-2 shrink-0">
            {aiAvailable ? (
              <button
                type="button"
                onClick={handleAiClick}
                disabled={aiLoading}
                className="inline-flex items-center gap-1 px-2.5 py-2.5 rounded-xl text-xs font-medium bg-slate-800 text-slate-200 border border-slate-700 cursor-pointer disabled:opacity-50"
              >
                {aiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5 text-amber-400" />}
                <span>IA</span>
              </button>
            ) : null}

            <a
              href={getSafeExternalUrl(item.url)}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-sm font-bold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors whitespace-nowrap"
            >
              <span>{isDeal ? 'Voir l’offre' : 'Précommande'}</span>
              <ArrowUpRight className="w-4 h-4" />
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}
