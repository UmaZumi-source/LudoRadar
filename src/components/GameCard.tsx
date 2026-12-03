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
} from 'lucide-react';
import type { DealItem, UpcomingRelease } from '../types.ts';

export type CardDensity = 'visual' | 'detailed';

interface BaseCardProps {
  density?: CardDensity;
  aiAvailable: boolean;
  onRequestAiExplain: (kind: 'deal' | 'upcoming', id: string) => Promise<void>;
  onOpenDetail?: (kind: 'deal' | 'upcoming', item: DealItem | UpcomingRelease, resolvedCover: string) => void;
}

interface DealCardProps extends BaseCardProps {
  kind: 'deal';
  item: DealItem;
}

interface UpcomingCardProps extends BaseCardProps {
  kind: 'upcoming';
  item: UpcomingRelease;
}

type GameCardProps = DealCardProps | UpcomingCardProps;

export function resolveCoverUrl(rawUrl: string | undefined, fallbackUrl: string): string {
  const safeFallback = fallbackUrl.startsWith('/') ? `.${fallbackUrl}` : fallbackUrl;
  if (!rawUrl) return safeFallback;
  if (rawUrl.startsWith('./')) return rawUrl;
  if (rawUrl.startsWith('/')) return `.${rawUrl}`;
  try {
    const parsed = new URL(rawUrl);
    if (
      parsed.hostname.endsWith('philibertnet.com') ||
      parsed.hostname === 'www.agorajeux.com' ||
      parsed.hostname === 'www.ludum.fr'
    ) {
      return `/api/cover?url=${encodeURIComponent(rawUrl)}`;
    }
  } catch {
    return safeFallback;
  }
  return rawUrl;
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
    // fallback
  }
  return '#';
}

function AffinityRing({ score, isWishlist }: { score: number; isWishlist: boolean }) {
  const radius = 15;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (Math.min(100, Math.max(0, score)) / 100) * circumference;
  const strokeColor = isWishlist
    ? '#FBBF24'
    : score >= 85
      ? '#34D399'
      : score >= 70
        ? '#38BDF8'
        : '#94A3B8';

  return (
    <div
      className="relative w-10 h-10 rounded-full bg-slate-950/90 backdrop-blur-md flex items-center justify-center shadow-lg border border-slate-700/70"
      title={`Affinité ${score} %`}
    >
      <svg className="w-10 h-10 -rotate-90" viewBox="0 0 38 38" aria-hidden="true">
        <circle cx="19" cy="19" r={radius} fill="none" stroke="rgba(148,163,184,0.2)" strokeWidth="2.8" />
        <circle
          cx="19"
          cy="19"
          r={radius}
          fill="none"
          stroke={strokeColor}
          strokeWidth="2.8"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          strokeLinecap="round"
        />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center font-mono text-[10px] font-bold text-white tabular-nums">
        {score}%
      </span>
    </div>
  );
}

export function GameCard(props: GameCardProps) {
  const { kind, item, density = 'visual', aiAvailable, onRequestAiExplain, onOpenDetail } = props;
  const resolvedInitial = resolveCoverUrl(item.specs.coverUrl, item.specs.fallbackCoverUrl);
  const [imgSrc, setImgSrc] = useState(resolvedInitial);
  const [imgFailed, setImgFailed] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);

  useEffect(() => {
    setImgSrc(resolveCoverUrl(item.specs.coverUrl, item.specs.fallbackCoverUrl));
    setImgFailed(false);
  }, [item.specs.coverUrl, item.specs.fallbackCoverUrl]);

  const handleImageError = () => {
    if (imgSrc !== item.specs.fallbackCoverUrl && item.specs.fallbackCoverUrl) {
      setImgSrc(item.specs.fallbackCoverUrl);
    } else {
      setImgFailed(true);
    }
  };

  const handleAiClick = async (e: React.MouseEvent) => {
    e.stopPropagation();
    setAiLoading(true);
    try {
      await onRequestAiExplain(kind, item.id);
    } finally {
      setAiLoading(false);
    }
  };

  const isDeal = kind === 'deal';
  const deal = isDeal ? (item as DealItem) : null;
  const upcoming = !isDeal ? (item as UpcomingRelease) : null;

  // ==================== MODE GALERIE VISUELLE (JAQUETTE EN VEDETTE) ====================
  if (density === 'visual') {
    return (
      <article className="group flex flex-col rounded-2xl bg-[#111827] border border-slate-800/90 hover:border-slate-600/90 transition-all duration-200 overflow-hidden shadow-md hover:shadow-xl hover:-translate-y-0.5">
        {/* Scène de jaquette grand format (boîte entière non rognée + halo ambiant) */}
        <div
          role="button"
          tabIndex={0}
          onClick={() => onOpenDetail?.(kind, item, imgSrc)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              onOpenDetail?.(kind, item, imgSrc);
            }
          }}
          className="relative w-full h-56 bg-[#0B101D] overflow-hidden flex items-center justify-center p-3.5 cursor-pointer select-none"
        >
          {!imgFailed ? (
            <>
              {/* Halo ambiant flouté issu de la boîte elle-même */}
              <img
                src={imgSrc}
                alt=""
                aria-hidden="true"
                referrerPolicy="no-referrer"
                className="absolute inset-0 w-full h-full object-cover scale-125 blur-2xl opacity-35 saturate-150 transition-transform duration-300 group-hover:scale-135 pointer-events-none"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-[#111827] via-transparent to-black/45 pointer-events-none" />
              {/* Boîte complète en relief, jamais coupée */}
              <img
                src={imgSrc}
                alt={`Boîte du jeu ${item.title}`}
                loading="lazy"
                referrerPolicy="no-referrer"
                onError={handleImageError}
                className="relative z-10 max-h-full max-w-full object-contain rounded-lg drop-shadow-[0_14px_22px_rgba(0,0,0,0.75)] transition-transform duration-250 ease-out group-hover:scale-[1.04]"
              />
            </>
          ) : (
            <div className="w-full h-full flex flex-col items-center justify-center p-4 text-center bg-gradient-to-br from-slate-800 to-slate-950">
              <Layers className="w-8 h-8 text-slate-500 mb-2" />
              <span className="text-xs font-medium text-slate-400 line-clamp-3">{item.title}</span>
            </div>
          )}

          {/* Ruban haut gauche : % de réduction ou Date de sortie */}
          <div className="absolute top-2.5 left-2.5 z-20 flex flex-col gap-1.5 items-start max-w-[70%]">
            {isDeal && deal ? (
              <span className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-mono text-xs font-bold tabular-nums shadow-lg">
                -{deal.discountPercent} %
              </span>
            ) : upcoming ? (
              <span className="px-2.5 py-1 rounded-lg bg-sky-600/95 text-white font-mono text-[11px] font-semibold shadow-lg inline-flex items-center gap-1 max-w-full">
                <Calendar className="w-3 h-3 shrink-0" />
                <span className="truncate">{upcoming.releaseDate}</span>
              </span>
            ) : null}

            {item.isWishlist ? (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-amber-400 text-slate-950 text-[11px] font-bold shadow-md">
                <Star className="w-3 h-3 fill-slate-950" />
                <span>Wishlist {item.wishlistDesire ? `${item.wishlistDesire}/10` : ''}</span>
              </span>
            ) : null}
          </div>

          {/* Jauge circulaire d'affinité en haut à droite */}
          <div className="absolute top-2.5 right-2.5 z-20">
            <AffinityRing score={item.affinityScore} isWishlist={item.isWishlist} />
          </div>

          {/* Note BGG + badge extension en bas de la jaquette */}
          <div className="absolute bottom-2 left-2.5 right-2.5 z-20 flex items-center justify-between gap-2 pointer-events-none">
            {item.expansion.isExpansion ? (
              <span
                className={`px-2 py-0.5 rounded-md text-[10px] font-semibold backdrop-blur-md border truncate ${
                  item.expansion.baseGameStatus === 'owned'
                    ? 'bg-emerald-950/90 text-emerald-300 border-emerald-500/40'
                    : item.expansion.baseGameStatus === 'wishlist'
                      ? 'bg-amber-950/90 text-amber-300 border-amber-500/40'
                      : 'bg-slate-950/85 text-slate-300 border-slate-700/70'
                }`}
              >
                {item.expansion.baseGameStatus === 'owned'
                  ? `Ext. · Base possédée`
                  : item.expansion.baseGameStatus === 'wishlist'
                    ? `Ext. · Base wishlist`
                    : 'Extension'}
              </span>
            ) : (
              <span />
            )}

            {item.specs.bggRating ? (
              <span className="px-1.5 py-0.5 rounded-md bg-slate-950/90 text-slate-100 font-mono text-[10px] font-semibold tabular-nums border border-slate-700/70 shrink-0">
                BGG {item.specs.bggRating.toFixed(1)}
              </span>
            ) : null}
          </div>
        </div>

        {/* Corps compact & lisible */}
        <div className="flex-1 p-3.5 pt-2.5 flex flex-col justify-between gap-2.5">
          <div className="space-y-2">
            <button
              type="button"
              onClick={() => onOpenDetail?.(kind, item, imgSrc)}
              className="text-left block w-full cursor-pointer"
            >
              <h3 className="text-[15px] font-bold leading-snug text-slate-50 group-hover:text-amber-300 transition-colors line-clamp-2">
                {item.title}
              </h3>
            </button>

            {/* Specs compactes */}
            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-slate-400 font-mono tabular-nums">
              <span className="inline-flex items-center gap-1">
                <Users className="w-3 h-3 text-slate-500" />
                {item.specs.playersLabel}
              </span>
              <span className="text-slate-700">·</span>
              <span className="inline-flex items-center gap-1">
                <Clock className="w-3 h-3 text-slate-500" />
                {item.specs.durationLabel}
              </span>
              <span className="text-slate-700">·</span>
              <span>{item.specs.ageLabel}</span>
            </div>

            {/* Pastilles mécaniques */}
            <div className="flex flex-wrap gap-1">
              {item.specs.mechanics.slice(0, 3).map((mech) => (
                <span
                  key={mech}
                  className="px-2 py-0.5 rounded-md bg-slate-800/85 border border-slate-700/70 text-[10.5px] font-medium text-slate-200 truncate max-w-[140px]"
                >
                  {mech}
                </span>
              ))}
            </div>

            {/* Raison du match en 2 lignes max sans débordement */}
            <div className="bg-[#0B1120]/80 border border-slate-800/90 rounded-lg px-2.5 py-1.5">
              <p className="text-[11.5px] leading-snug text-amber-200/90 line-clamp-2">
                {item.matchReason}
              </p>
            </div>
          </div>

          {/* Pied de carte : Prix + Boutique + CTA */}
          <div className="flex items-center justify-between gap-2 pt-2.5 border-t border-slate-800/80">
            {isDeal && deal ? (
              <div className="min-w-0">
                <div className="flex items-baseline gap-1.5">
                  <span className="font-mono text-base font-bold text-emerald-400 tabular-nums whitespace-nowrap">
                    {formatEur(deal.promoPrice)}
                  </span>
                  <span className="font-mono text-[11px] text-slate-500 line-through tabular-nums whitespace-nowrap">
                    {formatEur(deal.originalPrice)}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400 truncate">{deal.shop}</div>
              </div>
            ) : upcoming ? (
              <div className="min-w-0">
                <div className="font-mono text-sm font-bold text-sky-300 tabular-nums whitespace-nowrap">
                  {upcoming.preorderPrice ? formatEur(upcoming.preorderPrice) : 'À confirmer'}
                </div>
                <div className="text-[11px] text-slate-400 truncate">{upcoming.shop}</div>
              </div>
            ) : null}

            <a
              href={getSafeExternalUrl(item.url)}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-[11px] font-bold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors whitespace-nowrap shrink-0"
            >
              <span>{isDeal ? 'Offre' : 'Voir'}</span>
              <ArrowUpRight className="w-3.5 h-3.5" />
            </a>
          </div>
        </div>
      </article>
    );
  }

  // ==================== MODE LISTE DÉTAILLÉE (FICHE COMPLÈTE) ====================
  const affinityColor =
    item.affinityScore >= 85
      ? 'text-emerald-400'
      : item.affinityScore >= 70
        ? 'text-sky-400'
        : 'text-slate-300';

  return (
    <article className="group flex flex-col sm:flex-row gap-4 p-4 rounded-2xl bg-[#111827] border border-slate-800/90 hover:border-slate-700 transition-colors duration-150">
      {/* Jaquette agrandie et non coupée */}
      <div
        role="button"
        tabIndex={0}
        onClick={() => onOpenDetail?.(kind, item, imgSrc)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            onOpenDetail?.(kind, item, imgSrc);
          }
        }}
        className="relative w-full sm:w-44 md:w-48 h-52 sm:h-auto sm:min-h-[200px] shrink-0 rounded-xl overflow-hidden bg-[#0B101D] border border-slate-800/80 flex items-center justify-center p-3 cursor-pointer"
      >
        {!imgFailed ? (
          <>
            <img
              src={imgSrc}
              alt=""
              aria-hidden="true"
              referrerPolicy="no-referrer"
              className="absolute inset-0 w-full h-full object-cover scale-125 blur-2xl opacity-35 saturate-150 pointer-events-none"
            />
            <img
              src={imgSrc}
              alt={`Boîte du jeu ${item.title}`}
              loading="lazy"
              referrerPolicy="no-referrer"
              onError={handleImageError}
              className="relative z-10 max-h-full max-w-full object-contain rounded-md drop-shadow-[0_12px_20px_rgba(0,0,0,0.75)] transition-transform duration-200 ease-out group-hover:scale-[1.04]"
            />
          </>
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center p-3 text-center">
            <Layers className="w-7 h-7 text-slate-500 mb-2" />
            <span className="text-xs font-medium text-slate-400 line-clamp-3">{item.title}</span>
          </div>
        )}

        {isDeal && deal ? (
          <div className="absolute top-2 left-2 z-20 px-2 py-0.5 rounded-md bg-emerald-600 text-white font-mono text-xs font-bold tabular-nums shadow-md">
            -{deal.discountPercent} %
          </div>
        ) : upcoming ? (
          <div className="absolute top-2 left-2 z-20 max-w-[calc(100%-16px)] truncate px-2 py-0.5 rounded-md bg-sky-600 text-white font-mono text-[11px] font-semibold shadow-md flex items-center gap-1">
            <Calendar className="w-3 h-3 shrink-0" />
            <span className="truncate">{upcoming.releaseDate}</span>
          </div>
        ) : null}

        {item.specs.bggRating ? (
          <div className="absolute bottom-2 right-2 z-20 px-1.5 py-0.5 rounded bg-slate-950/90 text-slate-200 font-mono text-[11px] tabular-nums border border-slate-700/70">
            BGG {item.specs.bggRating.toFixed(1)}
          </div>
        ) : null}
      </div>

      {/* Contenu complet */}
      <div className="flex-1 min-w-0 flex flex-col justify-between gap-2.5">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs font-medium">
            {item.isWishlist ? (
              <span className="inline-flex items-center gap-1 text-amber-400 font-semibold">
                <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />
                Wishlist {item.wishlistDesire ? `(${item.wishlistDesire}/10)` : ''}
              </span>
            ) : null}
            {item.isWishlist ? <span className="text-slate-600">·</span> : null}
            <span className={`font-mono tabular-nums font-semibold ${affinityColor}`}>
              Affinité {item.affinityScore} %
            </span>
            {item.expansion.isExpansion ? (
              <>
                <span className="text-slate-600">·</span>
                <span
                  className={
                    item.expansion.baseGameStatus === 'owned'
                      ? 'text-emerald-400'
                      : item.expansion.baseGameStatus === 'wishlist'
                        ? 'text-amber-300'
                        : 'text-slate-400'
                  }
                >
                  {item.expansion.baseGameStatus === 'owned'
                    ? `Extension · Base possédée (${item.expansion.baseGameTitle})`
                    : item.expansion.baseGameStatus === 'wishlist'
                      ? `Extension · Base en wishlist (${item.expansion.baseGameTitle})`
                      : 'Extension (jeu de base requis)'}
                </span>
              </>
            ) : null}
          </div>

          <button
            type="button"
            onClick={() => onOpenDetail?.(kind, item, imgSrc)}
            className="text-left block w-full cursor-pointer"
          >
            <h3 className="text-[17px] font-bold leading-snug text-slate-50 group-hover:text-amber-300 transition-colors tracking-tight">
              {item.title}
            </h3>
          </button>

          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-slate-400 font-mono tabular-nums">
            <span className="inline-flex items-center gap-1">
              <Users className="w-3.5 h-3.5 text-slate-500" />
              {item.specs.playersLabel}
            </span>
            <span className="text-slate-700">·</span>
            <span className="inline-flex items-center gap-1">
              <Clock className="w-3.5 h-3.5 text-slate-500" />
              {item.specs.durationLabel}
            </span>
            <span className="text-slate-700">·</span>
            <span>{item.specs.ageLabel}</span>
            {upcoming?.publisher ? (
              <>
                <span className="text-slate-700">·</span>
                <span className="font-sans text-slate-300 truncate max-w-[180px]">{upcoming.publisher}</span>
              </>
            ) : null}
          </div>

          <div className="flex flex-wrap gap-1.5 pt-0.5">
            {item.specs.mechanics.map((mech) => (
              <span
                key={mech}
                className="px-2 py-0.5 rounded-md bg-slate-800/85 border border-slate-700/70 text-[11px] font-medium text-slate-200"
              >
                {mech}
              </span>
            ))}
          </div>

          <p className="text-[13px] leading-relaxed text-slate-300 line-clamp-3 pt-0.5">
            {item.specs.summaryFr}
          </p>

          <div className="mt-1 px-3 py-2 rounded-lg bg-[#0B1120]/85 border border-slate-800/80">
            <div className="flex items-center justify-between gap-2 mb-0.5">
              <span className="text-[11px] font-medium text-amber-400/90">
                Pourquoi ce jeu vous correspond
              </span>
              {item.aiEnhanced ? <span className="text-[11px] text-slate-500">Enrichi par Gemini</span> : null}
            </div>
            <p className="text-xs leading-relaxed text-slate-200">{item.matchReason}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2.5 border-t border-slate-800/70">
          {isDeal && deal ? (
            <div className="flex items-baseline gap-2.5 min-w-0">
              <span className="font-mono text-lg font-bold text-emerald-400 tabular-nums whitespace-nowrap">
                {formatEur(deal.promoPrice)}
              </span>
              <span className="font-mono text-xs text-slate-500 line-through tabular-nums whitespace-nowrap">
                {formatEur(deal.originalPrice)}
              </span>
              <span className="text-xs text-slate-400 truncate flex items-center gap-1">
                <Tag className="w-3 h-3 text-slate-500 shrink-0" />
                <span className="truncate">{deal.shop}</span>
              </span>
            </div>
          ) : upcoming ? (
            <div className="flex items-baseline gap-2.5 min-w-0">
              {upcoming.preorderPrice ? (
                <span className="font-mono text-base font-bold text-sky-300 tabular-nums whitespace-nowrap">
                  {formatEur(upcoming.preorderPrice)}
                </span>
              ) : (
                <span className="text-xs text-slate-400 whitespace-nowrap">Prix à confirmer</span>
              )}
              <span className="text-xs text-slate-400 truncate">{upcoming.shop}</span>
            </div>
          ) : null}

          <div className="flex items-center gap-2 shrink-0">
            {aiAvailable ? (
              <button
                type="button"
                onClick={handleAiClick}
                disabled={aiLoading}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700/80 transition-colors cursor-pointer disabled:opacity-50"
              >
                {aiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5 text-amber-400" />}
                <span>IA</span>
              </button>
            ) : null}

            <a
              href={getSafeExternalUrl(item.url)}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-bold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors whitespace-nowrap"
            >
              <span>{isDeal ? 'Voir l’offre' : 'Précommande'}</span>
              <ArrowUpRight className="w-3.5 h-3.5" />
            </a>
          </div>
        </div>
      </div>
    </article>
  );
}
