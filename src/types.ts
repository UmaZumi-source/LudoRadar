export interface OwnedGame {
  id: string;
  title: string;
  ean: string;
  categories: string[];
  themes: string[];
  mechanics: string[];
  publishers: string[];
  authors: string[];
  adjustedRating: number;
  minPlayers: number;
  maxPlayers: number;
  playtimeMin: number;
  playtimeMax: number;
  coverUrl?: string;
  gameType?: string;
  enriched?: boolean;
}

export interface WishlistGame extends OwnedGame {
  desireScore: number; // 0 to 10 ("Envie")
}

export interface GameSpecs {
  playersLabel: string;
  minPlayers: number;
  maxPlayers: number;
  durationLabel: string;
  minDuration: number;
  maxDuration: number;
  ageLabel: string;
  mechanics: string[];
  themes: string[];
  authors: string[];
  publishers: string[];
  summaryFr: string;
  coverUrl: string;
  fallbackCoverUrl: string;
  bggId?: number;
  bggRating?: number;
}

export interface ExpansionInfo {
  isExpansion: boolean;
  baseGameTitle?: string;
  baseGameStatus: 'owned' | 'wishlist' | 'unknown';
}

export interface OtherOffer {
  shop: string;
  price: number;
  url: string;
}

export interface DealItem {
  id: string;
  title: string;
  ean?: string;
  shop: string;
  promoPrice: number;
  originalPrice: number;
  discountPercent: number;
  condition: 'neuf' | 'occasion';
  inStock: boolean;
  url: string;
  source: string;
  scrapedAt: string;
  freeShippingEur?: number | null;
  lowestSeenPrice?: number;
  isLowestPrice?: boolean;
  otherOffers?: OtherOffer[];
  specs: GameSpecs;
  isWishlist: boolean;
  wishlistDesire?: number;
  customListName?: string | null;
  affinityScore: number;
  matchReason: string;
  aiEnhanced?: boolean;
  expansion: ExpansionInfo;
}

export interface UpcomingRelease {
  id: string;
  title: string;
  ean?: string;
  releaseDate: string;
  releaseDateSort: string;
  publisher: string;
  preorderPrice?: number;
  shop: string;
  freeShippingEur?: number | null;
  url: string;
  source: string;
  scrapedAt: string;
  specs: GameSpecs;
  isWishlist: boolean;
  wishlistDesire?: number;
  customListName?: string | null;
  affinityScore: number;
  matchReason: string;
  aiEnhanced?: boolean;
  expansion: ExpansionInfo;
}

export interface WeightedFacet {
  name: string;
  weight: number;
  count: number;
}

export interface ProfileSummary {
  myludoProfileUrl: string;
  username: string;
  avatarUrl?: string;
  ownedCount: number;
  wishlistCount: number;
  topMechanics: WeightedFacet[];
  topThemes: WeightedFacet[];
  topAuthors: WeightedFacet[];
  topPublishers: WeightedFacet[];
  preferredPlayers: string;
  lastScanAt: string;
  aiAvailable: boolean;
  cacheEntriesCount: number;
}

export interface ShopConfigEntry {
  enabled: boolean;
  label: string;
  type: 'deals' | 'upcoming' | 'both';
  rss_feeds?: string[];
  aggregator_fallback_url?: string;
}

export interface LudoRadarConfig {
  profile: {
    myludo_url: string;
    username: string;
    fallback_owned_json: string;
    fallback_wishlist_csv: string;
  };
  filters: {
    min_discount_percent: number;
    max_price_eur: number;
    exclude_out_of_stock: boolean;
    include_okkazeo_used: boolean;
    french_only?: boolean;
    exclude_accessories?: boolean;
    min_affinity_alert_percent: number;
  };
  shops: Record<string, ShopConfigEntry>;
  scraping: {
    request_delay_seconds: number;
    timeout_seconds: number;
    cache_ttl_hours: number;
    user_agent: string;
  };
  scoring: {
    weights: {
      mechanics: number;
      themes: number;
      authors: number;
      publishers: number;
      player_count: number;
    };
    wishlist_base_score: number;
    wishlist_desire_multiplier: number;
  };
  ai: {
    enabled_when_key_present: boolean;
    provider: string;
    model: string;
  };
  notifications: {
    notify_on_wishlist: boolean;
    notify_on_high_affinity: boolean;
    high_affinity_threshold: number;
    telegram_enabled: boolean;
    discord_enabled: boolean;
  };
}

export interface ScanSourceLog {
  source: string;
  category: 'deals' | 'upcoming' | 'myludo';
  status: 'ok' | 'partial' | 'fallback' | 'error';
  itemsFound: number;
  durationMs: number;
  message: string;
}

export interface DashboardPayload {
  profile: ProfileSummary;
  deals: DealItem[];
  upcoming: UpcomingRelease[];
  config: LudoRadarConfig;
  lastScanLogs: ScanSourceLog[];
  excludedOwnedCount: number;
}
