import { type ReactNode, useEffect, useRef, useState } from 'react';
import {
  ArrowUpRight,
  Calendar,
  Clock,
  EyeOff,
  Layers,
  Loader2,
  Pin,
  Sparkles,
  Star,
  Tag,
  Trash2,
  Users,
} from 'lucide-react';
import type { DealItem, UpcomingRelease } from '../types.ts';

export type CardDensity = 'visual' | 'detailed';

interface BaseCardProps {
  density?: CardDensity;
  aiAvailable: boolean;
  isNew?: boolean;
  isPinned?: boolean;
  onTogglePin?: () => void;
  onDismiss?: () => void;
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

const SWIPE_REVEAL_WIDTH = 84;
const SWIPE_OPEN_THRESHOLD = 52;
const SWIPE_DISMISS_RATIO = 0.45;
const SWIPE_EXIT_MS = 190;

interface SwipeableCardWrapperProps {
  onDismiss?: () => void;
  children: ReactNode;
}

function SwipeableCardWrapper({ onDismiss, children }: SwipeableCardWrapperProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const startXRef = useRef(0);
  const startYRef = useRef(0);
  const startOffsetRef = useRef(0);
  const directionRef = useRef<'undecided' | 'horizontal' | 'vertical'>('undecided');
  const suppressClickUntilRef = useRef(0);
  const exitTimerRef = useRef<number | null>(null);

  const [offsetX, setOffsetX] = useState(0);
  const [isDragging, setIsDragging] = useState(false);
  const [isExiting, setIsExiting] = useState(false);

  useEffect(() => {
    return () => {
      if (exitTimerRef.current !== null) {
        window.clearTimeout(exitTimerRef.current);
      }
    };
  }, []);

  // Referme la carte si l'utilisateur touche ailleurs sur l'écran alors que le bouton est dévoilé
  useEffect(() => {
    if (offsetX >= 0 || isDragging || isExiting) return;
    const handleOutsideTouch = (event: TouchEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOffsetX(0);
      }
    };
    document.addEventListener('touchstart', handleOutsideTouch, { passive: true });
    return () => document.removeEventListener('touchstart', handleOutsideTouch);
  }, [offsetX, isDragging, isExiting]);

  if (!onDismiss) {
    return <>{children}</>;
  }

  const triggerExitDismiss = () => {
    if (isExiting) return;
    const width = containerRef.current?.offsetWidth || 360;
    setIsDragging(false);
    setIsExiting(true);
    setOffsetX(-(width + 32));
    exitTimerRef.current = window.setTimeout(() => {
      onDismiss();
    }, SWIPE_EXIT_MS);
  };

  const handleTouchStart = (e: React.TouchEvent) => {
    if (isExiting) return;
    if (typeof window !== 'undefined' && window.innerWidth >= 640) return;
    if (e.touches.length !== 1) return;

    startXRef.current = e.touches[0].clientX;
    startYRef.current = e.touches[0].clientY;
    startOffsetRef.current = offsetX;
    directionRef.current = 'undecided';
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (isExiting) return;
    if (typeof window !== 'undefined' && window.innerWidth >= 640) return;
    if (directionRef.current === 'vertical') return;
    if (e.touches.length !== 1) return;

    const dx = e.touches[0].clientX - startXRef.current;
    const dy = e.touches[0].clientY - startYRef.current;

    if (directionRef.current === 'undecided') {
      if (Math.abs(dy) > 10 && Math.abs(dy) >= Math.abs(dx)) {
        directionRef.current = 'vertical';
        return;
      }
      if (Math.abs(dx) > 12 && Math.abs(dx) > Math.abs(dy) * 1.5) {
        // Ne pas bloquer un glissement vers la droite si la carte est déjà fermée
        if (startOffsetRef.current === 0 && dx > 0) {
          directionRef.current = 'vertical';
          return;
        }
        directionRef.current = 'horizontal';
        setIsDragging(true);
      } else {
        return;
      }
    }

    const width = containerRef.current?.offsetWidth || 360;
    const nextX = Math.max(-width, Math.min(0, startOffsetRef.current + dx));
    setOffsetX(nextX);
  };

  const handleTouchEnd = () => {
    if (isExiting) return;
    const wasHorizontal = directionRef.current === 'horizontal';
    directionRef.current = 'undecided';

    if (!wasHorizontal) return;

    suppressClickUntilRef.current = Date.now() + 350;
    setIsDragging(false);

    const width = containerRef.current?.offsetWidth || 360;
    const absOffset = Math.abs(offsetX);

    // Glissement long (> 45 % de la largeur) : masquage direct avec animation de sortie
    if (absOffset > width * SWIPE_DISMISS_RATIO) {
      triggerExitDismiss();
      return;
    }

    // Si déjà ouverte et glissement vers la droite, refermer
    if (startOffsetRef.current < 0 && offsetX > startOffsetRef.current + 20) {
      setOffsetX(0);
      return;
    }

    // Glissement court (~80 px) : reste ouverte sur le bouton rouge
    if (absOffset >= SWIPE_OPEN_THRESHOLD) {
      setOffsetX(-SWIPE_REVEAL_WIDTH);
    } else {
      setOffsetX(0);
    }
  };

  const handleForegroundClickCapture = (e: React.MouseEvent) => {
    if (Date.now() < suppressClickUntilRef.current) {
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    if (offsetX < 0 && !isExiting) {
      e.preventDefault();
      e.stopPropagation();
      setOffsetX(0);
    }
  };

  const cardWidth = containerRef.current?.offsetWidth || 360;
  const isPastAutoDismiss = Math.abs(offsetX) > cardWidth * SWIPE_DISMISS_RATIO;
  const showBackdrop = offsetX < 0 || isExiting;

  return (
    <div
      ref={containerRef}
      className={`relative rounded-2xl overflow-hidden sm:overflow-visible min-w-0 h-full ${
        isExiting ? 'transition-opacity duration-200 opacity-0' : ''
      }`}
    >
      {/* Fond rouge révélé derrière la carte à droite sur mobile (< sm) */}
      {showBackdrop ? (
        <div
          className={`sm:hidden absolute inset-0 rounded-2xl flex items-center justify-end transition-colors duration-150 ${
            isPastAutoDismiss ? 'bg-rose-500' : 'bg-rose-600'
          }`}
        >
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              triggerExitDismiss();
            }}
            aria-label="Masquer cette offre"
            className="w-[84px] h-full flex flex-col items-center justify-center gap-1 text-white active:bg-rose-700 cursor-pointer shrink-0 select-none"
          >
            <Trash2
              className={`w-5 h-5 transition-transform duration-150 ${
                isPastAutoDismiss ? 'scale-115' : 'scale-100'
              }`}
            />
            <span className="text-[11px] font-bold tracking-tight">Masquer</span>
          </button>
        </div>
      ) : null}

      {/* Carte au premier plan (touch-pan-y préserve le scroll vertical iOS) */}
      <div
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
        onTouchCancel={handleTouchEnd}
        onClickCapture={handleForegroundClickCapture}
        style={offsetX !== 0 ? { transform: `translateX(${offsetX}px)` } : undefined}
        className={`relative z-10 h-full touch-pan-y ${
          isDragging ? '' : 'transition-transform duration-200 ease-out'
        }`}
      >
        {children}
      </div>
    </div>
  );
}

export function GameCard(props: GameCardProps) {
  const {
    kind,
    item,
    density = 'visual',
    aiAvailable,
    isNew = false,
    isPinned = false,
    onTogglePin,
    onDismiss,
    onRequestAiExplain,
    onOpenDetail,
  } = props;
  const resolvedInitial = resolveCoverUrl(item.specs.coverUrl, item.specs.fallbackCoverUrl);
  const [imgSrc, setImgSrc] = useState(resolvedInitial);
  const [imgFailed, setImgFailed] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);

  useEffect(() => {
    setImgSrc(resolveCoverUrl(item.specs.coverUrl, item.specs.fallbackCoverUrl));
    setImgFailed(false);
  }, [item.specs.coverUrl, item.specs.fallbackCoverUrl]);

  const handleImageError = () => {
    const safeFallback = item.specs.fallbackCoverUrl?.startsWith('/')
      ? `.${item.specs.fallbackCoverUrl}`
      : item.specs.fallbackCoverUrl;
    if (imgSrc !== safeFallback && safeFallback) {
      setImgSrc(safeFallback);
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

  const handlePinClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    onTogglePin?.();
  };

  const handleDismissClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    onDismiss?.();
  };

  const isDeal = kind === 'deal';
  const deal = isDeal ? (item as DealItem) : null;
  const upcoming = !isDeal ? (item as UpcomingRelease) : null;
  const otherOffersCount = deal?.otherOffers?.length ?? 0;

  const affinityBadgeClasses = item.isWishlist
    ? 'bg-amber-400/95 text-slate-950 border-amber-300/60'
    : item.affinityScore >= 85
      ? 'bg-emerald-950/90 text-emerald-300 border-emerald-500/50'
      : item.affinityScore >= 70
        ? 'bg-sky-950/90 text-sky-300 border-sky-500/50'
        : 'bg-slate-950/90 text-slate-300 border-slate-700/70';

  // ==================== MODE GALERIE VISUELLE ====================
  // Mobile (< sm) : carte horizontale compacte et très lisible (~3× moins de scroll sur iPhone)
  // Tablette / Desktop (sm+) : carte vitrine verticale avec grande jaquette
  if (density === 'visual') {
    return (
      <SwipeableCardWrapper onDismiss={onDismiss}>
        <article
          className={`group h-full flex flex-row sm:flex-col rounded-2xl bg-[#111827] border transition-all duration-200 overflow-hidden shadow-md sm:hover:shadow-xl sm:hover:-translate-y-0.5 min-w-0 ${
            isPinned
              ? 'border-amber-400/60 hover:border-amber-400/80'
              : 'border-slate-800/90 hover:border-slate-600/90'
          }`}
        >
        {/* Vignette mobile / Grande jaquette desktop */}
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
          className="relative w-[104px] sm:w-full min-h-[136px] sm:h-56 shrink-0 bg-[#0B101D] overflow-hidden flex items-center justify-center p-2 sm:p-3.5 cursor-pointer select-none"
        >
          {!imgFailed ? (
            <>
              <img
                src={imgSrc}
                alt=""
                aria-hidden="true"
                referrerPolicy="no-referrer"
                className="absolute inset-0 w-full h-full object-cover scale-125 blur-2xl opacity-35 saturate-150 transition-transform duration-300 sm:group-hover:scale-135 pointer-events-none"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-[#111827]/90 via-transparent to-black/45 pointer-events-none" />
              <img
                src={imgSrc}
                alt={`Boîte du jeu ${item.title}`}
                loading="lazy"
                referrerPolicy="no-referrer"
                onError={handleImageError}
                className="relative z-10 max-h-[112px] sm:max-h-full max-w-full object-contain rounded-lg drop-shadow-[0_10px_18px_rgba(0,0,0,0.75)] transition-transform duration-250 ease-out sm:group-hover:scale-[1.04]"
              />
            </>
          ) : (
            <div className="w-full h-full flex flex-col items-center justify-center p-2 sm:p-4 text-center bg-gradient-to-br from-slate-800 to-slate-950">
              <Layers className="w-6 h-6 sm:w-8 sm:h-8 text-slate-500 mb-1.5" />
              <span className="text-[11px] sm:text-xs font-medium text-slate-400 line-clamp-3">{item.title}</span>
            </div>
          )}

          {/* Badge promo / date / nouveau haut gauche */}
          <div className="absolute top-1.5 left-1.5 sm:top-2.5 sm:left-2.5 z-20 flex flex-col gap-1 items-start max-w-[calc(100%-12px)] sm:max-w-[70%]">
            {isDeal && deal ? (
              <span className="px-1.5 py-0.5 sm:px-2.5 sm:py-1 rounded-md sm:rounded-lg bg-emerald-600 text-white font-mono text-[11px] sm:text-xs font-bold tabular-nums shadow-lg">
                -{deal.discountPercent}%
              </span>
            ) : upcoming ? (
              <span className="hidden sm:inline-flex px-2.5 py-1 rounded-lg bg-sky-600/95 text-white font-mono text-[11px] font-semibold shadow-lg items-center gap-1 max-w-full">
                <Calendar className="w-3 h-3 shrink-0" />
                <span className="truncate">{upcoming.releaseDate}</span>
              </span>
            ) : null}

            {isNew ? (
              <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-md bg-cyan-500/90 text-slate-950 text-[10px] font-bold tracking-wide uppercase shadow-md">
                Nouveau
              </span>
            ) : null}

            {item.isWishlist ? (
              <span className="hidden sm:inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-amber-400 text-slate-950 text-[11px] font-bold shadow-md">
                <Star className="w-3 h-3 fill-slate-950" />
                <span>Wishlist {item.wishlistDesire ? `${item.wishlistDesire}/10` : ''}</span>
              </span>
            ) : null}
          </div>

          {/* Mobile : pilule affinité compacte en bas droite de la vignette */}
          <div className="sm:hidden absolute bottom-1.5 right-1.5 z-20">
            <span
              className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-md border font-mono text-[11px] font-bold tabular-nums shadow-md backdrop-blur-md ${affinityBadgeClasses}`}
            >
              {item.isWishlist ? <Star className="w-2.5 h-2.5 fill-slate-950 shrink-0" /> : null}
              <span>{item.affinityScore}%</span>
            </span>
          </div>

          {/* Desktop : jauge circulaire d'affinité en haut à droite */}
          <div className="hidden sm:block absolute top-2.5 right-2.5 z-20">
            <AffinityRing score={item.affinityScore} isWishlist={item.isWishlist} />
          </div>

          {/* Desktop : Note BGG + badge extension en bas de la jaquette */}
          <div className="hidden sm:flex absolute bottom-2 left-2.5 right-2.5 z-20 items-center justify-between gap-2 pointer-events-none">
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
                  ? 'Ext. · Base possédée'
                  : item.expansion.baseGameStatus === 'wishlist'
                    ? 'Ext. · Base wishlist'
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
        <div className="flex-1 min-w-0 p-3 sm:p-3.5 sm:pt-2.5 flex flex-col justify-between gap-2">
          <div className="space-y-1.5 sm:space-y-2 min-w-0">
            {/* Mobile : date sortie + badge Nouveau en tête */}
            {(upcoming || isNew) ? (
              <div className="sm:hidden flex items-center justify-between gap-1.5 min-w-0">
                {upcoming ? (
                  <div className="inline-flex items-center gap-1 text-xs font-mono font-semibold text-sky-400 min-w-0">
                    <Calendar className="w-3 h-3 shrink-0" />
                    <span className="truncate">{upcoming.releaseDate}</span>
                  </div>
                ) : (
                  <span />
                )}
                {isNew ? (
                  <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-400/40 text-cyan-300 text-[10px] font-bold uppercase tracking-wide shrink-0">
                    Nouveau
                  </span>
                ) : null}
              </div>
            ) : null}

            <div className="flex items-start justify-between gap-1.5 min-w-0">
              <button
                type="button"
                onClick={() => onOpenDetail?.(kind, item, imgSrc)}
                className="text-left block flex-1 min-w-0 cursor-pointer"
              >
                <h3 className="text-[15px] font-bold leading-snug text-slate-50 group-hover:text-amber-300 transition-colors line-clamp-2 break-words">
                  {item.title}
                </h3>
              </button>

              {onTogglePin ? (
                <button
                  type="button"
                  onClick={handlePinClick}
                  aria-label={isPinned ? 'Retirer des épinglés' : 'Épingler ce jeu'}
                  title={isPinned ? 'Retirer des épinglés' : 'Épingler ce jeu'}
                  className={`p-1.5 -mt-0.5 -mr-1 rounded-lg transition-colors shrink-0 cursor-pointer ${
                    isPinned
                      ? 'text-amber-400 bg-amber-400/15'
                      : 'text-slate-500 hover:text-slate-200 hover:bg-slate-800/70'
                  }`}
                >
                  <Pin className={`w-3.5 h-3.5 ${isPinned ? 'fill-amber-400' : ''}`} />
                </button>
              ) : null}
            </div>

            {/* Specs compactes et lisibles */}
            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs sm:text-[11px] text-slate-400 font-mono tabular-nums">
              <span className="inline-flex items-center gap-1">
                <Users className="w-3 h-3 text-slate-500 shrink-0" />
                <span>{item.specs.playersLabel.replace(' joueurs', ' j')}</span>
              </span>
              <span className="text-slate-700">·</span>
              <span className="inline-flex items-center gap-1">
                <Clock className="w-3 h-3 text-slate-500 shrink-0" />
                <span>{item.specs.durationLabel}</span>
              </span>
              <span className="hidden sm:inline text-slate-700">·</span>
              <span className="hidden sm:inline">{item.specs.ageLabel}</span>
              {item.specs.bggRating ? (
                <span className="sm:hidden text-amber-300/90">· BGG {item.specs.bggRating.toFixed(1)}</span>
              ) : null}
            </div>

            {/* Mobile : badge wishlist / extension inline si pertinent */}
            {(item.isWishlist || item.expansion.isExpansion) ? (
              <div className="flex sm:hidden flex-wrap items-center gap-1">
                {item.isWishlist ? (
                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-400/15 border border-amber-400/40 text-amber-300 text-[11px] font-semibold">
                    <Star className="w-2.5 h-2.5 fill-amber-400 text-amber-400" />
                    Wishlist{item.wishlistDesire ? ` ${item.wishlistDesire}/10` : ''}
                  </span>
                ) : null}
                {item.expansion.isExpansion ? (
                  <span className="px-1.5 py-0.5 rounded bg-emerald-950/70 border border-emerald-500/30 text-emerald-300 text-[11px] font-medium truncate max-w-full">
                    {item.expansion.baseGameStatus === 'owned' ? 'Ext. (base possédée)' : 'Extension'}
                  </span>
                ) : null}
              </div>
            ) : null}

            {/* Pastilles mécaniques (desktop uniquement pour garder la carte iPhone légère) */}
            <div className="hidden sm:flex flex-wrap gap-1">
              {item.specs.mechanics.slice(0, 3).map((mech) => (
                <span
                  key={mech}
                  className="px-2 py-0.5 rounded-md bg-slate-800/85 border border-slate-700/70 text-[10.5px] font-medium text-slate-200 truncate max-w-[140px]"
                >
                  {mech}
                </span>
              ))}
            </div>

            {/* Raison du match */}
            <button
              type="button"
              onClick={() => onOpenDetail?.(kind, item, imgSrc)}
              className="w-full text-left bg-[#0B1120]/80 border border-slate-800/90 rounded-lg px-2 py-1 sm:px-2.5 sm:py-1.5 cursor-pointer"
            >
              <p className="text-xs sm:text-[11.5px] leading-snug text-amber-200/90 line-clamp-2 break-words">
                {item.matchReason}
              </p>
            </button>
          </div>

          {/* Pied de carte : Prix + Boutique + Actions */}
          <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-800/80 min-w-0">
            {isDeal && deal ? (
              <div className="min-w-0">
                <div className="flex items-baseline gap-1.5 flex-wrap">
                  <span className="font-mono text-base font-bold text-emerald-400 tabular-nums whitespace-nowrap">
                    {formatEur(deal.promoPrice)}
                  </span>
                  <span className="font-mono text-xs sm:text-[11px] text-slate-500 line-through tabular-nums whitespace-nowrap">
                    {formatEur(deal.originalPrice)}
                  </span>
                </div>
                <div className="flex items-center gap-1.5 text-xs sm:text-[11px] text-slate-400 min-w-0">
                  <span className="truncate">{deal.shop}</span>
                  {otherOffersCount > 0 ? (
                    <span className="px-1 py-0.2 rounded bg-slate-800 text-slate-300 font-mono text-[10px] shrink-0">
                      +{otherOffersCount}
                    </span>
                  ) : null}
                </div>
              </div>
            ) : upcoming ? (
              <div className="min-w-0">
                <div className="font-mono text-sm font-bold text-sky-300 tabular-nums whitespace-nowrap">
                  {upcoming.preorderPrice ? formatEur(upcoming.preorderPrice) : 'À confirmer'}
                </div>
                <div className="text-xs sm:text-[11px] text-slate-400 truncate">{upcoming.shop}</div>
              </div>
            ) : null}

            <div className="flex items-center gap-1.5 shrink-0">
              {onDismiss ? (
                <button
                  type="button"
                  onClick={handleDismissClick}
                  aria-label="Masquer cette offre"
                  title="Masquer cette offre"
                  className="hidden sm:inline-flex items-center justify-center p-1.5 rounded-lg text-slate-500 hover:text-slate-200 hover:bg-slate-800 opacity-0 group-hover:opacity-100 focus-visible:opacity-100 transition-all cursor-pointer"
                >
                  <EyeOff className="w-3.5 h-3.5" />
                </button>
              ) : null}

              <a
                href={getSafeExternalUrl(item.url)}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs sm:text-[11px] font-bold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors whitespace-nowrap shrink-0"
              >
                <span>{isDeal ? 'Offre' : 'Voir'}</span>
                <ArrowUpRight className="w-3.5 h-3.5" />
              </a>
            </div>
          </div>
        </div>
      </article>
      </SwipeableCardWrapper>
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
    <SwipeableCardWrapper onDismiss={onDismiss}>
      <article
        className={`group flex flex-col sm:flex-row gap-3.5 sm:gap-4 p-3.5 sm:p-4 rounded-2xl bg-[#111827] border transition-colors duration-150 min-w-0 ${
          isPinned
            ? 'border-amber-400/60 hover:border-amber-400/80'
            : 'border-slate-800/90 hover:border-slate-700'
        }`}
      >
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
        className="relative w-full sm:w-44 md:w-48 h-40 sm:h-auto sm:min-h-[200px] shrink-0 rounded-xl overflow-hidden bg-[#0B101D] border border-slate-800/80 flex items-center justify-center p-3 cursor-pointer"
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
              className="relative z-10 max-h-full max-w-full object-contain rounded-md drop-shadow-[0_12px_20px_rgba(0,0,0,0.75)] transition-transform duration-200 ease-out sm:group-hover:scale-[1.04]"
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
        <div className="space-y-2 min-w-0">
          <div className="flex items-start justify-between gap-2">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-medium min-w-0">
              {isNew ? (
                <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-400/40 text-cyan-300 text-[10px] font-bold uppercase tracking-wide">
                  Nouveau
                </span>
              ) : null}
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
                    className={`break-words ${
                      item.expansion.baseGameStatus === 'owned'
                        ? 'text-emerald-400'
                        : item.expansion.baseGameStatus === 'wishlist'
                          ? 'text-amber-300'
                          : 'text-slate-400'
                    }`}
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

            {onTogglePin ? (
              <button
                type="button"
                onClick={handlePinClick}
                aria-label={isPinned ? 'Retirer des épinglés' : 'Épingler ce jeu'}
                title={isPinned ? 'Retirer des épinglés' : 'Épingler ce jeu'}
                className={`p-1.5 rounded-lg transition-colors shrink-0 cursor-pointer ${
                  isPinned
                    ? 'text-amber-400 bg-amber-400/15'
                    : 'text-slate-500 hover:text-slate-200 hover:bg-slate-800/70'
                }`}
              >
                <Pin className={`w-4 h-4 ${isPinned ? 'fill-amber-400' : ''}`} />
              </button>
            ) : null}
          </div>

          <button
            type="button"
            onClick={() => onOpenDetail?.(kind, item, imgSrc)}
            className="text-left block w-full cursor-pointer min-w-0"
          >
            <h3 className="text-base sm:text-[17px] font-bold leading-snug text-slate-50 group-hover:text-amber-300 transition-colors tracking-tight break-words">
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
                className="px-2 py-0.5 rounded-md bg-slate-800/85 border border-slate-700/70 text-xs sm:text-[11px] font-medium text-slate-200"
              >
                {mech}
              </span>
            ))}
          </div>

          <p className="text-sm sm:text-[13px] leading-relaxed text-slate-300 line-clamp-3 pt-0.5 break-words">
            {item.specs.summaryFr}
          </p>

          <div className="mt-1 px-3 py-2 rounded-lg bg-[#0B1120]/85 border border-slate-800/80">
            <div className="flex items-center justify-between gap-2 mb-0.5">
              <span className="text-xs sm:text-[11px] font-medium text-amber-400/90">
                Pourquoi ce jeu vous correspond
              </span>
              {item.aiEnhanced ? <span className="text-[11px] text-slate-500">Enrichi par Gemini</span> : null}
            </div>
            <p className="text-xs sm:text-xs leading-relaxed text-slate-200 break-words">{item.matchReason}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2.5 border-t border-slate-800/70">
          {isDeal && deal ? (
            <div className="flex items-baseline gap-2 flex-wrap min-w-0">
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
              {otherOffersCount > 0 ? (
                <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono text-[10px]">
                  +{otherOffersCount} boutique{otherOffersCount > 1 ? 's' : ''}
                </span>
              ) : null}
            </div>
          ) : upcoming ? (
            <div className="flex items-baseline gap-2 flex-wrap min-w-0">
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
            {onDismiss ? (
              <button
                type="button"
                onClick={handleDismissClick}
                aria-label="Masquer cette offre"
                title="Masquer cette offre"
                className="inline-flex items-center gap-1 px-2.5 py-2 sm:py-1.5 rounded-lg text-xs font-medium bg-slate-900 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-800 transition-colors cursor-pointer"
              >
                <EyeOff className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Masquer</span>
              </button>
            ) : null}

            {aiAvailable ? (
              <button
                type="button"
                onClick={handleAiClick}
                disabled={aiLoading}
                className="inline-flex items-center gap-1.5 px-2.5 py-2 sm:py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700/80 transition-colors cursor-pointer disabled:opacity-50"
              >
                {aiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5 text-amber-400" />}
                <span>IA</span>
              </button>
            ) : null}

            <a
              href={getSafeExternalUrl(item.url)}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 sm:py-1.5 rounded-lg text-xs font-bold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors whitespace-nowrap"
            >
              <span>{isDeal ? 'Voir l’offre' : 'Précommande'}</span>
              <ArrowUpRight className="w-3.5 h-3.5" />
            </a>
          </div>
        </div>
      </div>
    </article>
    </SwipeableCardWrapper>
  );
}
