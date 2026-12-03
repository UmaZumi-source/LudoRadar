import { useEffect, useRef, useState } from 'react';
import {
  CheckCircle2,
  Download,
  ExternalLink,
  FileJson,
  FileSpreadsheet,
  RefreshCw,
  Search,
  Star,
  Upload,
} from 'lucide-react';
import type { DashboardPayload, OwnedGame, WishlistGame } from '../types.ts';

interface LibraryViewProps {
  profileUrl: string;
  ownedCount?: number;
  wishlistCount?: number;
  isStaticMode?: boolean;
  onDataUpdated: (payload: DashboardPayload) => void;
}

export function LibraryView({
  profileUrl,
  ownedCount = 0,
  wishlistCount = 0,
  isStaticMode = false,
  onDataUpdated,
}: LibraryViewProps) {
  const [owned, setOwned] = useState<OwnedGame[]>([]);
  const [wishlist, setWishlist] = useState<WishlistGame[]>([]);
  const [loading, setLoading] = useState(!isStaticMode);
  const [tab, setTab] = useState<'owned' | 'wishlist'>('owned');
  const [query, setQuery] = useState('');
  const [urlInput, setUrlInput] = useState(profileUrl);
  const [statusMessage, setStatusMessage] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const jsonInputRef = useRef<HTMLInputElement>(null);
  const csvInputRef = useRef<HTMLInputElement>(null);

  const fetchLibrary = async () => {
    if (isStaticMode) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const res = await fetch('/api/library');
      if (!res.ok) return;
      const data = await res.json();
      setOwned(data.owned || []);
      setWishlist(data.wishlist || []);
    } catch {
      // static mode fallback
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchLibrary();
  }, [isStaticMode]);

  if (isStaticMode) {
    return (
      <section className="space-y-4">
        <div className="p-4 sm:p-6 rounded-2xl bg-[#111827] border border-slate-800 space-y-4">
          <div className="space-y-1">
            <h2 className="text-base sm:text-lg font-bold text-white">Profil MyLudo synchronisé</h2>
            <p className="text-sm text-slate-400 leading-relaxed">
              Sur GitHub Pages, votre ludothèque et votre wishlist sont synchronisées automatiquement chaque matin via GitHub Actions pour exclure vos jeux déjà possédés et calculer vos scores d’affinité.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="p-3.5 rounded-xl bg-[#090D16] border border-slate-800">
              <div className="text-xs text-slate-400">Jeux possédés</div>
              <div className="mt-1 font-mono text-2xl font-bold text-white tabular-nums">{ownedCount}</div>
            </div>
            <div className="p-3.5 rounded-xl bg-[#090D16] border border-slate-800">
              <div className="text-xs text-slate-400">Wishlist MyLudo</div>
              <div className="mt-1 font-mono text-2xl font-bold text-amber-400 tabular-nums">{wishlistCount}</div>
            </div>
          </div>

          <a
            href={profileUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-bold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors"
          >
            <span>Ouvrir mon profil MyLudo</span>
            <ExternalLink className="w-4 h-4" />
          </a>
        </div>
      </section>
    );
  }

  const handleProfileSync = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setStatusMessage(null);
    try {
      const res = await fetch('/api/myludo/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profileUrl: urlInput }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Erreur de synchronisation');
      setStatusMessage({ type: 'ok', text: data.note });
      if (data.dashboard) onDataUpdated(data.dashboard);
    } catch (err) {
      setStatusMessage({
        type: 'err',
        text: err instanceof Error ? err.message : 'Impossible de vérifier le profil MyLudo',
      });
    } finally {
      setBusy(false);
    }
  };

  const handleJsonUpload = async (file: File) => {
    setBusy(true);
    setStatusMessage(null);
    try {
      const text = await file.text();
      const isCsv = file.name.toLowerCase().endsWith('.csv') || (!text.trim().startsWith('[') && !text.trim().startsWith('{'));
      const payloadBody = isCsv ? { csv: text } : { data: JSON.parse(text) };
      const res = await fetch('/api/import/owned', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payloadBody),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail || 'Import ludothèque échoué');
      setStatusMessage({
        type: 'ok',
        text: `${data.importedCount} jeux possédés importés (${isCsv ? 'CSV' : 'JSON'}). Le profil d’affinité et l’exclusion stricte EAN/titre ont été recalculés.`,
      });
      if (data.dashboard) onDataUpdated(data.dashboard);
      await fetchLibrary();
    } catch (err) {
      setStatusMessage({
        type: 'err',
        text: err instanceof Error ? err.message : 'Fichier ludothèque invalide',
      });
    } finally {
      setBusy(false);
    }
  };

  const handleCsvUpload = async (file: File) => {
    setBusy(true);
    setStatusMessage(null);
    try {
      const csv = await file.text();
      const res = await fetch('/api/import/wishlist', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ csv }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Import CSV échoué');
      setStatusMessage({
        type: 'ok',
        text: `${data.importedCount} titres Wishlist importés avec pondération Envie.`,
      });
      if (data.dashboard) onDataUpdated(data.dashboard);
      await fetchLibrary();
    } catch (err) {
      setStatusMessage({
        type: 'err',
        text: err instanceof Error ? err.message : 'Fichier CSV invalide',
      });
    } finally {
      setBusy(false);
    }
  };

  const downloadSampleJson = () => {
    const sample = owned.map((g) => ({
      ID: g.id,
      Titre: g.title,
      EAN: g.ean,
      'Catégorie(s)': g.categories.join(', '),
      'Thème(s)': g.themes.join(', '),
      'Mécanisme(s)': g.mechanics.join(', '),
      'Éditeur(s)': g.publishers.join(', '),
      'Auteur(s)': g.authors.join(', '),
      'Note ajustée': g.adjustedRating,
    }));
    const blob = new Blob([JSON.stringify(sample, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'myludo_owned_export.json';
    a.click();
    URL.revokeObjectURL(url);
  };

  const downloadSampleCsv = () => {
    const header = 'ID;Titre;EAN;Catégorie(s);Thème(s);Mécanisme(s);Éditeur(s);Auteur(s);Note ajustée;Envie';
    const rows = wishlist.map((w) =>
      [
        w.id,
        `"${w.title.replace(/"/g, '""')}"`,
        w.ean,
        `"${w.categories.join(', ')}"`,
        `"${w.themes.join(', ')}"`,
        `"${w.mechanics.join(', ')}"`,
        `"${w.publishers.join(', ')}"`,
        `"${w.authors.join(', ')}"`,
        w.adjustedRating,
        w.desireScore,
      ].join(';'),
    );
    const blob = new Blob([[header, ...rows].join('\n')], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'myludo_wishlist_export.csv';
    a.click();
    URL.revokeObjectURL(url);
  };

  const q = query.trim().toLowerCase();
  const filteredOwned = owned.filter(
    (g) =>
      !q ||
      g.title.toLowerCase().includes(q) ||
      g.mechanics.some((m) => m.toLowerCase().includes(q)) ||
      g.authors.some((a) => a.toLowerCase().includes(q)) ||
      g.ean.includes(q),
  );
  const filteredWishlist = wishlist.filter(
    (w) =>
      !q ||
      w.title.toLowerCase().includes(q) ||
      w.mechanics.some((m) => m.toLowerCase().includes(q)) ||
      w.authors.some((a) => a.toLowerCase().includes(q)) ||
      w.ean.includes(q),
  );

  const [visibleLimit, setVisibleLimit] = useState(60);
  const currentList = tab === 'owned' ? filteredOwned : filteredWishlist;
  const visibleRows = currentList.slice(0, visibleLimit);

  return (
    <section className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Profil MyLudo */}
        <form
          onSubmit={handleProfileSync}
          className="p-4 sm:p-5 rounded-xl bg-[#111827] border border-slate-800 space-y-3"
        >
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-100">Profil MyLudo (Playwright)</h2>
            <a
              href={urlInput}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs text-amber-400 hover:text-amber-300"
            >
              <span>Ouvrir</span>
              <ExternalLink className="w-3 h-3" />
            </a>
          </div>
          <p className="text-xs text-slate-400 leading-relaxed">
            Synchronise automatiquement votre ludothèque complète et votre wishlist (score Envie inclus) via Playwright avec cache SQLite.
          </p>
          <input
            type="url"
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            placeholder="https://www.myludo.fr/#!/profil/umamira-15912"
            className="w-full px-3 py-2 rounded-lg bg-[#0B1120] border border-slate-700 text-base sm:text-xs text-slate-100 focus:outline-none focus:border-amber-400"
          />
          <button
            type="submit"
            disabled={busy}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 sm:py-2 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
            <span>{busy ? 'Synchronisation Playwright…' : 'Synchroniser depuis MyLudo'}</span>
          </button>
        </form>

        {/* Import JSON Ludothèque */}
        <div className="p-4 sm:p-5 rounded-xl bg-[#111827] border border-slate-800 flex flex-col justify-between gap-3">
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <FileJson className="w-4 h-4 text-emerald-400 shrink-0" />
                <span>Import Ludothèque (CSV / JSON)</span>
              </h2>
              <button
                type="button"
                onClick={downloadSampleJson}
                className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-slate-200 cursor-pointer shrink-0"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Modèle</span>
              </button>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">
              Export CSV ou JSON officiel MyLudo (<span className="font-mono text-slate-300">ID, Titre, EAN, Mécanisme(s), Note ajustée</span>). Exclut automatiquement tous vos jeux possédés.
            </p>
          </div>

          <input
            ref={jsonInputRef}
            type="file"
            accept=".csv,.json,text/csv,application/json"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) handleJsonUpload(file);
              e.target.value = '';
            }}
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => jsonInputRef.current?.click()}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 sm:py-2 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white transition-colors cursor-pointer disabled:opacity-50"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>Importer un CSV ou JSON MyLudo</span>
          </button>
        </div>

        {/* Import CSV Wishlist */}
        <div className="p-4 sm:p-5 rounded-xl bg-[#111827] border border-slate-800 flex flex-col justify-between gap-3">
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <FileSpreadsheet className="w-4 h-4 text-amber-400 shrink-0" />
                <span>Import Wishlist (CSV)</span>
              </h2>
              <button
                type="button"
                onClick={downloadSampleCsv}
                className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-slate-200 cursor-pointer shrink-0"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Modèle</span>
              </button>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">
              Export CSV MyLudo avec colonne <span className="font-mono text-slate-300">Envie</span> (0 à 10) pour remonter vos priorités absolues en haut des colonnes.
            </p>
          </div>

          <input
            ref={csvInputRef}
            type="file"
            accept=".csv,text/csv"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) handleCsvUpload(file);
              e.target.value = '';
            }}
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => csvInputRef.current?.click()}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 sm:py-2 rounded-lg text-xs font-semibold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors cursor-pointer disabled:opacity-50"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>Importer un fichier CSV Wishlist</span>
          </button>
        </div>
      </div>

      {statusMessage ? (
        <div
          className={`flex items-center gap-2.5 px-4 py-3 rounded-lg border text-xs ${
            statusMessage.type === 'ok'
              ? 'bg-emerald-950/40 border-emerald-800/70 text-emerald-200'
              : 'bg-rose-950/40 border-rose-800/70 text-rose-200'
          }`}
        >
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span className="break-words">{statusMessage.text}</span>
        </div>
      ) : null}

      {/* Table Ludothèque / Wishlist */}
      <div className="rounded-xl bg-[#111827] border border-slate-800 overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 sm:px-5 py-3.5 border-b border-slate-800">
          <div className="flex items-center gap-1 p-1 rounded-lg bg-[#0B1120] border border-slate-800 w-full sm:w-auto">
            <button
              type="button"
              onClick={() => {
                setTab('owned');
                setVisibleLimit(60);
              }}
              className={`flex-1 sm:flex-initial px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap cursor-pointer ${
                tab === 'owned' ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Possédés ({owned.length})
            </button>
            <button
              type="button"
              onClick={() => {
                setTab('wishlist');
                setVisibleLimit(60);
              }}
              className={`flex-1 sm:flex-initial px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap cursor-pointer ${
                tab === 'wishlist' ? 'bg-slate-800 text-amber-300' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Wishlist ({wishlist.length})
            </button>
          </div>

          <div className="relative w-full sm:w-72">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setVisibleLimit(60);
              }}
              placeholder="Filtrer par titre, mécanique, auteur…"
              className="w-full pl-8 pr-3 py-2 sm:py-1.5 rounded-lg bg-[#0B1120] border border-slate-800 text-base sm:text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-slate-600"
            />
          </div>
        </div>

        {/* Liste mobile sans scroll horizontal */}
        <div className="md:hidden divide-y divide-slate-800/70">
          {loading ? (
            <div className="py-8 text-center text-xs text-slate-500">Chargement de la ludothèque…</div>
          ) : visibleRows.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-500">Aucun titre ne correspond à votre filtre.</div>
          ) : (
            visibleRows.map((game) => (
              <div key={game.id} className="p-3.5 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  {game.coverUrl ? (
                    <img
                      src={game.coverUrl}
                      alt=""
                      loading="lazy"
                      referrerPolicy="no-referrer"
                      className="w-10 h-10 rounded-md object-cover bg-slate-900 border border-slate-800 shrink-0"
                    />
                  ) : null}
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-slate-100 truncate">{game.title}</div>
                    <div className="text-xs text-slate-400 truncate">
                      {game.mechanics.slice(0, 2).join(' · ') || game.authors.join(', ') || '—'}
                    </div>
                  </div>
                </div>
                <div className="font-mono text-xs tabular-nums whitespace-nowrap shrink-0">
                  {tab === 'owned' ? (
                    <span className="text-emerald-400 font-semibold">{game.adjustedRating.toFixed(1)}/10</span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-amber-400 font-semibold">
                      <Star className="w-3 h-3 fill-amber-400" />
                      {((game as WishlistGame).desireScore ?? 8).toFixed(1)}
                    </span>
                  )}
                </div>
              </div>
            ))
          )}
        </div>

        {/* Table Desktop */}
        <div className="hidden md:block overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-800 text-[11px] font-medium text-slate-400 bg-[#0B1120]/50">
                <th className="py-2.5 px-5">Titre</th>
                <th className="py-2.5 px-4">EAN</th>
                <th className="py-2.5 px-4">Mécaniques</th>
                <th className="py-2.5 px-4">Auteur(s)</th>
                <th className="py-2.5 px-4">Éditeur(s)</th>
                <th className="py-2.5 px-5 text-right">{tab === 'owned' ? 'Note' : 'Envie'}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 text-xs">
              {loading ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-slate-500">
                    Chargement de la ludothèque SQLite…
                  </td>
                </tr>
              ) : visibleRows.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-slate-500">
                    Aucun titre ne correspond à votre filtre.
                  </td>
                </tr>
              ) : (
                visibleRows.map((game) => (
                  <tr key={game.id} className="hover:bg-slate-800/35 transition-colors">
                    <td className="py-2.5 px-5 font-medium text-slate-100">
                      <div className="flex items-center gap-3">
                        {game.coverUrl ? (
                          <img
                            src={game.coverUrl}
                            alt=""
                            loading="lazy"
                            referrerPolicy="no-referrer"
                            className="w-10 h-10 rounded-md object-cover bg-slate-900 border border-slate-800 shrink-0 shadow-sm"
                          />
                        ) : null}
                        <span className="truncate max-w-[260px]">{game.title}</span>
                      </div>
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[11px] text-slate-400 tabular-nums">
                      {game.ean || '—'}
                    </td>
                    <td className="py-2.5 px-4 text-slate-300">{game.mechanics.join(' · ') || '—'}</td>
                    <td className="py-2.5 px-4 text-slate-300">{game.authors.join(', ') || '—'}</td>
                    <td className="py-2.5 px-4 text-slate-400">{game.publishers.join(', ') || '—'}</td>
                    <td className="py-2.5 px-5 text-right font-mono tabular-nums whitespace-nowrap">
                      {tab === 'owned' ? (
                        <span className="text-emerald-400 font-semibold">
                          {game.adjustedRating.toFixed(1)} / 10
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-amber-400 font-semibold">
                          <Star className="w-3 h-3 fill-amber-400" />
                          {((game as WishlistGame).desireScore ?? 8).toFixed(1)} / 10
                        </span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {currentList.length > visibleLimit ? (
          <div className="px-4 sm:px-5 py-3 border-t border-slate-800 bg-[#0B1120]/40 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-slate-400 font-mono tabular-nums">
              {visibleRows.length} / {currentList.length} titres
            </span>
            <button
              type="button"
              onClick={() => setVisibleLimit((n) => n + 100)}
              className="px-3.5 py-2 sm:py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 font-medium transition-colors cursor-pointer"
            >
              Afficher 100 de plus
            </button>
          </div>
        ) : null}
      </div>
    </section>
  );
}
