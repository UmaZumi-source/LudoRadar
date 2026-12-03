"""Couche de persistance SQLite et lecture/écriture config.yaml pour LudoRadar."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "ludoradar.db"
CONFIG_PATH = PROJECT_ROOT / "config.yaml"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_config() -> dict[str, Any]:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def write_config(config: dict[str, Any]) -> None:
    dumped = yaml.safe_dump(config, allow_unicode=True, sort_keys=False, width=100)
    CONFIG_PATH.write_text(dumped, encoding="utf-8")


class LudoDatabase:
    """Base SQLite locale pour ludothèque, wishlist, cache d'enrichissement, offres et alertes."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=20.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS owned_games (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    subtitle TEXT DEFAULT '',
                    ean TEXT DEFAULT '',
                    game_type TEXT DEFAULT 'basegame',
                    categories TEXT DEFAULT '[]',
                    themes TEXT DEFAULT '[]',
                    mechanics TEXT DEFAULT '[]',
                    publishers TEXT DEFAULT '[]',
                    authors TEXT DEFAULT '[]',
                    adjusted_rating REAL DEFAULT 7.5,
                    min_players INTEGER DEFAULT 2,
                    max_players INTEGER DEFAULT 4,
                    playtime_min INTEGER DEFAULT 30,
                    playtime_max INTEGER DEFAULT 60,
                    cover_url TEXT DEFAULT '',
                    myludo_code TEXT DEFAULT '',
                    enriched INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS wishlist_games (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    subtitle TEXT DEFAULT '',
                    ean TEXT DEFAULT '',
                    game_type TEXT DEFAULT 'basegame',
                    categories TEXT DEFAULT '[]',
                    themes TEXT DEFAULT '[]',
                    mechanics TEXT DEFAULT '[]',
                    publishers TEXT DEFAULT '[]',
                    authors TEXT DEFAULT '[]',
                    adjusted_rating REAL DEFAULT 8.0,
                    desire_score REAL DEFAULT 7.5,
                    min_players INTEGER DEFAULT 2,
                    max_players INTEGER DEFAULT 4,
                    playtime_min INTEGER DEFAULT 30,
                    playtime_max INTEGER DEFAULT 60,
                    cover_url TEXT DEFAULT '',
                    myludo_code TEXT DEFAULT '',
                    enriched INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS game_enrichment_cache (
                    normalized_title TEXT PRIMARY KEY,
                    myludo_id TEXT DEFAULT '',
                    specs_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS raw_deals (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    ean TEXT DEFAULT '',
                    shop TEXT NOT NULL,
                    promo_price REAL NOT NULL,
                    original_price REAL NOT NULL,
                    discount_percent INTEGER NOT NULL,
                    condition TEXT DEFAULT 'neuf',
                    in_stock INTEGER DEFAULT 1,
                    url TEXT NOT NULL,
                    source TEXT NOT NULL,
                    scraped_at TEXT NOT NULL,
                    specs_json TEXT NOT NULL,
                    ai_explanation TEXT DEFAULT NULL,
                    ai_summary TEXT DEFAULT NULL
                );

                CREATE TABLE IF NOT EXISTS raw_upcoming (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    ean TEXT DEFAULT '',
                    release_date TEXT NOT NULL,
                    release_date_sort TEXT NOT NULL,
                    publisher TEXT NOT NULL,
                    preorder_price REAL DEFAULT NULL,
                    shop TEXT NOT NULL,
                    url TEXT NOT NULL,
                    source TEXT NOT NULL,
                    scraped_at TEXT NOT NULL,
                    specs_json TEXT NOT NULL,
                    ai_explanation TEXT DEFAULT NULL,
                    ai_summary TEXT DEFAULT NULL
                );

                CREATE TABLE IF NOT EXISTS scan_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sent_alerts (
                    alert_key TEXT PRIMARY KEY,
                    sent_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS custom_list_games (
                    list_key TEXT NOT NULL,
                    list_title TEXT NOT NULL,
                    game_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    ean TEXT DEFAULT '',
                    PRIMARY KEY (list_key, game_id)
                );

                CREATE TABLE IF NOT EXISTS price_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    norm_title TEXT NOT NULL,
                    shop TEXT NOT NULL,
                    price REAL NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_price_history_norm ON price_history(norm_title);

                CREATE TABLE IF NOT EXISTS user_actions (
                    item_key TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    action TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    # ---------------- Owned & Wishlist ----------------

    def get_owned_games(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM owned_games ORDER BY enriched DESC, adjusted_rating DESC, title ASC"
            ).fetchall()
        return [self._row_to_owned(r) for r in rows]

    def _row_to_owned(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": str(r["id"]),
            "title": str(r["title"]),
            "subtitle": str(r["subtitle"] or ""),
            "ean": str(r["ean"] or ""),
            "gameType": str(r["game_type"] or "basegame"),
            "categories": json.loads(r["categories"] or "[]"),
            "themes": json.loads(r["themes"] or "[]"),
            "mechanics": json.loads(r["mechanics"] or "[]"),
            "publishers": json.loads(r["publishers"] or "[]"),
            "authors": json.loads(r["authors"] or "[]"),
            "adjustedRating": float(r["adjusted_rating"] or 7.5),
            "minPlayers": int(r["min_players"] or 2),
            "maxPlayers": int(r["max_players"] or 4),
            "playtimeMin": int(r["playtime_min"] or 30),
            "playtimeMax": int(r["playtime_max"] or 60),
            "coverUrl": str(r["cover_url"] or ""),
            "myludoCode": str(r["myludo_code"] or ""),
            "enriched": bool(r["enriched"]),
        }

    def replace_owned_games(self, games: list[dict[str, Any]], preserve_enrichment: bool = True) -> None:
        existing_map: dict[str, dict[str, Any]] = {}
        existing_covers: dict[str, str] = {}
        for g in self.get_owned_games():
            if g.get("coverUrl"):
                existing_covers[g["id"]] = g["coverUrl"]
            if preserve_enrichment and g.get("enriched"):
                existing_map[g["id"]] = g

        with self._connect() as conn:
            conn.execute("DELETE FROM owned_games")
            for g in games:
                gid = str(g["id"])
                prev = existing_map.get(gid)
                mechanics = g.get("mechanics") or (prev["mechanics"] if prev else [])
                themes = g.get("themes") or (prev["themes"] if prev else [])
                categories = g.get("categories") or (prev["categories"] if prev else [])
                publishers = g.get("publishers") or (prev["publishers"] if prev else [])
                authors = g.get("authors") or (prev["authors"] if prev else [])
                ean = g.get("ean") or (prev["ean"] if prev else "")
                cover_url = str(g.get("coverUrl") or g.get("cover_url") or existing_covers.get(gid) or "")
                enriched = 1 if (g.get("enriched") or mechanics or authors or (prev and prev.get("enriched"))) else 0

                conn.execute(
                    """
                    INSERT OR REPLACE INTO owned_games
                    (id, title, subtitle, ean, game_type, categories, themes, mechanics, publishers, authors,
                     adjusted_rating, min_players, max_players, playtime_min, playtime_max, cover_url, myludo_code, enriched)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        gid,
                        str(g["title"]),
                        str(g.get("subtitle") or ""),
                        str(ean),
                        str(g.get("gameType") or g.get("game_type") or "basegame"),
                        json.dumps(categories, ensure_ascii=False),
                        json.dumps(themes, ensure_ascii=False),
                        json.dumps(mechanics, ensure_ascii=False),
                        json.dumps(publishers, ensure_ascii=False),
                        json.dumps(authors, ensure_ascii=False),
                        float(g.get("adjustedRating", g.get("adjusted_rating", 7.5)) or 7.5),
                        int(g.get("minPlayers", g.get("min_players", 2)) or 2),
                        int(g.get("maxPlayers", g.get("max_players", 4)) or 4),
                        int(g.get("playtimeMin", g.get("playtime_min", 30)) or 30),
                        int(g.get("playtimeMax", g.get("playtime_max", 60)) or 60),
                        cover_url,
                        str(g.get("myludoCode") or g.get("myludo_code") or ""),
                        enriched,
                    ),
                )

    def get_wishlist_games(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM wishlist_games ORDER BY desire_score DESC, title ASC"
            ).fetchall()
        out = []
        for r in rows:
            item = self._row_to_owned(r)
            item["desireScore"] = float(r["desire_score"] or 7.5)
            out.append(item)
        return out

    def replace_wishlist_games(self, games: list[dict[str, Any]], preserve_enrichment: bool = True) -> None:
        existing_map: dict[str, dict[str, Any]] = {}
        if preserve_enrichment:
            for g in self.get_wishlist_games():
                if g.get("enriched"):
                    existing_map[g["id"]] = g

        with self._connect() as conn:
            conn.execute("DELETE FROM wishlist_games")
            for g in games:
                prev = existing_map.get(str(g["id"]))
                mechanics = g.get("mechanics") or (prev["mechanics"] if prev else [])
                themes = g.get("themes") or (prev["themes"] if prev else [])
                categories = g.get("categories") or (prev["categories"] if prev else [])
                publishers = g.get("publishers") or (prev["publishers"] if prev else [])
                authors = g.get("authors") or (prev["authors"] if prev else [])
                ean = g.get("ean") or (prev["ean"] if prev else "")
                enriched = 1 if (g.get("enriched") or mechanics or authors or (prev and prev.get("enriched"))) else 0

                conn.execute(
                    """
                    INSERT OR REPLACE INTO wishlist_games
                    (id, title, subtitle, ean, game_type, categories, themes, mechanics, publishers, authors,
                     adjusted_rating, desire_score, min_players, max_players, playtime_min, playtime_max, cover_url, myludo_code, enriched)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(g["id"]),
                        str(g["title"]),
                        str(g.get("subtitle") or ""),
                        str(ean),
                        str(g.get("gameType") or g.get("game_type") or "basegame"),
                        json.dumps(categories, ensure_ascii=False),
                        json.dumps(themes, ensure_ascii=False),
                        json.dumps(mechanics, ensure_ascii=False),
                        json.dumps(publishers, ensure_ascii=False),
                        json.dumps(authors, ensure_ascii=False),
                        float(g.get("adjustedRating", g.get("adjusted_rating", 8.0)) or 8.0),
                        float(g.get("desireScore", g.get("desire_score", 7.5)) or 7.5),
                        int(g.get("minPlayers", g.get("min_players", 2)) or 2),
                        int(g.get("maxPlayers", g.get("max_players", 4)) or 4),
                        int(g.get("playtimeMin", g.get("playtime_min", 30)) or 30),
                        int(g.get("playtimeMax", g.get("playtime_max", 60)) or 60),
                        str(g.get("coverUrl") or g.get("cover_url") or (prev["coverUrl"] if prev else "")),
                        str(g.get("myludoCode") or g.get("myludo_code") or ""),
                        enriched,
                    ),
                )

    # ---------------- Enrichment Cache ----------------

    def get_cached_specs(self, normalized_title: str, ttl_hours: int = 168) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT specs_json, updated_at FROM game_enrichment_cache WHERE normalized_title = ?",
                (normalized_title,),
            ).fetchone()
        if not row:
            return None
        try:
            updated = datetime.fromisoformat(row["updated_at"])
            if datetime.now(timezone.utc) - updated > timedelta(hours=ttl_hours):
                return None
            return json.loads(row["specs_json"])
        except Exception:
            return None

    def set_cached_specs(self, normalized_title: str, specs: dict[str, Any], myludo_id: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO game_enrichment_cache (normalized_title, myludo_id, specs_json, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_title, myludo_id, json.dumps(specs, ensure_ascii=False), _utc_now()),
            )

    def get_cache_count(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM game_enrichment_cache").fetchone()
        return int(row["cnt"]) if row else 0

    # ---------------- Deals & Upcoming ----------------

    def replace_deals_for_sources(self, deals: list[dict[str, Any]], clear_all: bool = False) -> None:
        with self._connect() as conn:
            if clear_all and deals:
                conn.execute("DELETE FROM raw_deals")
            for d in deals:
                conn.execute(
                    """
                    INSERT INTO raw_deals
                    (id, title, ean, shop, promo_price, original_price, discount_percent, condition,
                     in_stock, url, source, scraped_at, specs_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        title = excluded.title,
                        ean = COALESCE(NULLIF(excluded.ean, ''), raw_deals.ean),
                        shop = excluded.shop,
                        promo_price = excluded.promo_price,
                        original_price = excluded.original_price,
                        discount_percent = excluded.discount_percent,
                        in_stock = excluded.in_stock,
                        url = excluded.url,
                        scraped_at = excluded.scraped_at,
                        specs_json = excluded.specs_json
                    """,
                    (
                        d["id"],
                        d["title"],
                        d.get("ean") or "",
                        d["shop"],
                        float(d["promoPrice"]),
                        float(d["originalPrice"]),
                        int(d["discountPercent"]),
                        d.get("condition", "neuf"),
                        1 if d.get("inStock", True) else 0,
                        d["url"],
                        d["source"],
                        d.get("scrapedAt") or _utc_now(),
                        json.dumps(d["specs"], ensure_ascii=False),
                    ),
                )

    def replace_upcoming_for_sources(self, items: list[dict[str, Any]], clear_all: bool = False) -> None:
        with self._connect() as conn:
            if clear_all and items:
                conn.execute("DELETE FROM raw_upcoming")
            for u in items:
                conn.execute(
                    """
                    INSERT INTO raw_upcoming
                    (id, title, ean, release_date, release_date_sort, publisher, preorder_price,
                     shop, url, source, scraped_at, specs_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        title = excluded.title,
                        ean = COALESCE(NULLIF(excluded.ean, ''), raw_upcoming.ean),
                        release_date = excluded.release_date,
                        release_date_sort = excluded.release_date_sort,
                        publisher = excluded.publisher,
                        preorder_price = excluded.preorder_price,
                        shop = excluded.shop,
                        url = excluded.url,
                        scraped_at = excluded.scraped_at,
                        specs_json = excluded.specs_json
                    """,
                    (
                        u["id"],
                        u["title"],
                        u.get("ean") or "",
                        u["releaseDate"],
                        u["releaseDateSort"],
                        u["publisher"],
                        u.get("preorderPrice"),
                        u["shop"],
                        u["url"],
                        u["source"],
                        u.get("scrapedAt") or _utc_now(),
                        json.dumps(u["specs"], ensure_ascii=False),
                    ),
                )

    def get_stored_deals(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM raw_deals ORDER BY discount_percent DESC").fetchall()
        return [dict(r) for r in rows]

    def get_stored_upcoming(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM raw_upcoming ORDER BY release_date_sort ASC").fetchall()
        return [dict(r) for r in rows]

    def save_ai_enrichment(self, kind: str, item_id: str, explanation: str, summary: str) -> None:
        table = "raw_deals" if kind == "deal" else "raw_upcoming"
        with self._connect() as conn:
            conn.execute(
                f"UPDATE {table} SET ai_explanation = ?, ai_summary = ? WHERE id = ?",
                (explanation, summary, item_id),
            )

    # ---------------- Metadata & Alerts ----------------

    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO scan_metadata (key, value) VALUES (?, ?)", (key, value))

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM scan_metadata WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def save_scan_logs(self, logs: list[dict[str, Any]]) -> None:
        self.set_meta("last_scan_at", _utc_now())
        self.set_meta("last_scan_logs", json.dumps(logs, ensure_ascii=False))

    def get_scan_logs(self) -> list[dict[str, Any]]:
        raw = self.get_meta("last_scan_logs")
        if not raw:
            return []
        try:
            return json.loads(raw)
        except Exception:
            return []

    def was_alert_sent(self, alert_key: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT 1 FROM sent_alerts WHERE alert_key = ?", (alert_key,)).fetchone()
        return row is not None

    def mark_alert_sent(self, alert_key: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO sent_alerts (alert_key, sent_at) VALUES (?, ?)",
                (alert_key, _utc_now()),
            )

    # ---------------- Custom MyLudo Lists ----------------

    def replace_custom_list_games(self, entries: list[dict[str, Any]]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM custom_list_games")
            for item in entries:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO custom_list_games (list_key, list_title, game_id, title, ean)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        str(item["listKey"]),
                        str(item["listTitle"]),
                        str(item["gameId"]),
                        str(item["title"]),
                        str(item.get("ean") or ""),
                    ),
                )

    def get_custom_list_games(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT list_key, list_title, game_id, title, ean FROM custom_list_games").fetchall()
        return [
            {
                "listKey": str(r["list_key"]),
                "listTitle": str(r["list_title"]),
                "gameId": str(r["game_id"]),
                "title": str(r["title"]),
                "ean": str(r["ean"] or ""),
            }
            for r in rows
        ]

    # ---------------- Price History ----------------

    def record_prices(self, entries: list[tuple[str, str, float]]) -> None:
        now = _utc_now()
        with self._connect() as conn:
            for norm_title, shop, price in entries:
                if not norm_title or price <= 0:
                    continue
                # Évite les doublons exacts le même jour pour le même couple (titre, boutique)
                last = conn.execute(
                    """
                    SELECT price, recorded_at FROM price_history
                    WHERE norm_title = ? AND shop = ?
                    ORDER BY id DESC LIMIT 1
                    """,
                    (norm_title, shop),
                ).fetchone()
                if last and abs(float(last["price"]) - float(price)) < 0.01 and str(last["recorded_at"])[:10] == now[:10]:
                    continue
                conn.execute(
                    "INSERT INTO price_history (norm_title, shop, price, recorded_at) VALUES (?, ?, ?, ?)",
                    (norm_title, shop, float(price), now),
                )

    def get_lowest_prices(self) -> dict[str, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT norm_title, MIN(price) AS min_price, COUNT(*) AS obs_count
                FROM price_history
                GROUP BY norm_title
                """
            ).fetchall()
        return {
            str(r["norm_title"]): {"minPrice": float(r["min_price"]), "count": int(r["obs_count"])}
            for r in rows
        }

    # ---------------- User Actions (Favorite / Ignored) ----------------

    def set_user_action(self, item_key: str, title: str, action: str | None) -> None:
        with self._connect() as conn:
            if not action or action == "clear":
                conn.execute("DELETE FROM user_actions WHERE item_key = ?", (item_key,))
            else:
                conn.execute(
                    "INSERT OR REPLACE INTO user_actions (item_key, title, action, updated_at) VALUES (?, ?, ?, ?)",
                    (item_key, title, action, _utc_now()),
                )

    def get_user_actions(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT item_key, action FROM user_actions").fetchall()
        return {str(r["item_key"]): str(r["action"]) for r in rows}
