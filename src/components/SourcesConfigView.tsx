import { useState } from 'react';
import { Check, Save } from 'lucide-react';
import type { DashboardPayload, LudoRadarConfig, ScanSourceLog } from '../types.ts';

interface SourcesConfigViewProps {
  config: LudoRadarConfig;
  logs: ScanSourceLog[];
  isStaticMode?: boolean;
  onConfigSaved: (payload: DashboardPayload) => void;
}

export function SourcesConfigView({
  config,
  logs,
  isStaticMode = false,
  onConfigSaved,
}: SourcesConfigViewProps) {
  const [draft, setDraft] = useState<LudoRadarConfig>(() => JSON.parse(JSON.stringify(config)));
  const [saving, setSaving] = useState(false);
  const [savedToast, setSavedToast] = useState(false);

  const toggleShop = (key: string) => {
    if (isStaticMode) return;
    setDraft((prev) => ({
      ...prev,
      shops: {
        ...prev.shops,
        [key]: {
          ...prev.shops[key],
          enabled: !prev.shops[key].enabled,
        },
      },
    }));
  };

  const handleSave = async () => {
    if (isStaticMode) return;
    setSaving(true);
    setSavedToast(false);
    try {
      const res = await fetch('/api/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(draft),
      });
      const data = await res.json();
      if (res.ok) {
        onConfigSaved(data);
        setSavedToast(true);
        setTimeout(() => setSavedToast(false), 2600);
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 sm:gap-6">
        {/* Seuils & Règles (config.yaml) */}
        <div className="lg:col-span-5 p-4 sm:p-5 rounded-xl bg-[#111827] border border-slate-800 space-y-5">
          <div>
            <h2 className="text-base font-semibold text-slate-100">Seuils & filtres (config.yaml)</h2>
            <p className="text-xs text-slate-400 mt-1 leading-relaxed">
              {isStaticMode
                ? 'Lecture seule sur GitHub Pages : modifiez config.yaml sur le dépôt pour ajuster les seuils de la veille quotidienne.'
                : 'Les modifications mettent immédiatement à jour config.yaml et le tableau de bord.'}
            </p>
          </div>

          <div className="space-y-4">
            <div className="space-y-1.5">
              <div className="flex justify-between gap-2 text-xs">
                <label htmlFor="min-disc" className="text-slate-300 font-medium">
                  Réduction minimum par défaut
                </label>
                <span className="font-mono text-emerald-400 tabular-nums shrink-0">
                  {draft.filters.min_discount_percent} %
                </span>
              </div>
              <input
                id="min-disc"
                type="range"
                min={0}
                max={60}
                step={5}
                disabled={isStaticMode}
                value={draft.filters.min_discount_percent}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    filters: { ...p.filters, min_discount_percent: Number(e.target.value) },
                  }))
                }
                className="w-full accent-amber-400 disabled:opacity-60"
              />
            </div>

            <div className="space-y-1.5">
              <div className="flex justify-between gap-2 text-xs">
                <label htmlFor="max-price" className="text-slate-300 font-medium">
                  Prix plafond des promotions
                </label>
                <span className="font-mono text-slate-200 tabular-nums shrink-0">
                  {draft.filters.max_price_eur} €
                </span>
              </div>
              <input
                id="max-price"
                type="range"
                min={15}
                max={150}
                step={5}
                disabled={isStaticMode}
                value={draft.filters.max_price_eur}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    filters: { ...p.filters, max_price_eur: Number(e.target.value) },
                  }))
                }
                className="w-full accent-amber-400 disabled:opacity-60"
              />
            </div>

            <div className="space-y-1.5">
              <div className="flex justify-between gap-2 text-xs">
                <label htmlFor="min-aff" className="text-slate-300 font-medium">
                  Seuil d’alerte Telegram / Discord
                </label>
                <span className="font-mono text-amber-400 tabular-nums shrink-0">
                  {draft.filters.min_affinity_alert_percent} %
                </span>
              </div>
              <input
                id="min-aff"
                type="range"
                min={65}
                max={95}
                step={5}
                disabled={isStaticMode}
                value={draft.filters.min_affinity_alert_percent}
                onChange={(e) =>
                  setDraft((p) => ({
                    ...p,
                    filters: { ...p.filters, min_affinity_alert_percent: Number(e.target.value) },
                  }))
                }
                className="w-full accent-amber-400 disabled:opacity-60"
              />
            </div>

            <div className="pt-2 space-y-3 border-t border-slate-800">
              <label className="flex items-center justify-between gap-3 text-xs text-slate-300 cursor-pointer">
                <span>Exclure les ruptures de stock par défaut</span>
                <input
                  type="checkbox"
                  disabled={isStaticMode}
                  checked={draft.filters.exclude_out_of_stock}
                  onChange={(e) =>
                    setDraft((p) => ({
                      ...p,
                      filters: { ...p.filters, exclude_out_of_stock: e.target.checked },
                    }))
                  }
                  className="w-4 h-4 accent-amber-400 shrink-0"
                />
              </label>

              <label className="flex items-center justify-between gap-3 text-xs text-slate-300 cursor-pointer">
                <span>Version française (VF) uniquement</span>
                <input
                  type="checkbox"
                  disabled={isStaticMode}
                  checked={draft.filters.french_only ?? true}
                  onChange={(e) =>
                    setDraft((p) => ({
                      ...p,
                      filters: { ...p.filters, french_only: e.target.checked },
                    }))
                  }
                  className="w-4 h-4 accent-amber-400 shrink-0"
                />
              </label>

              <label className="flex items-center justify-between gap-3 text-xs text-slate-300 cursor-pointer">
                <span>Exclure les accessoires non-jeux (sleeves, inserts…)</span>
                <input
                  type="checkbox"
                  disabled={isStaticMode}
                  checked={draft.filters.exclude_accessories ?? true}
                  onChange={(e) =>
                    setDraft((p) => ({
                      ...p,
                      filters: { ...p.filters, exclude_accessories: e.target.checked },
                    }))
                  }
                  className="w-4 h-4 accent-amber-400 shrink-0"
                />
              </label>

              <label className="flex items-center justify-between gap-3 text-xs text-slate-300 cursor-pointer">
                <span>Inclure les offres d’occasion Okkazéo</span>
                <input
                  type="checkbox"
                  disabled={isStaticMode}
                  checked={draft.filters.include_okkazeo_used}
                  onChange={(e) =>
                    setDraft((p) => ({
                      ...p,
                      filters: { ...p.filters, include_okkazeo_used: e.target.checked },
                    }))
                  }
                  className="w-4 h-4 accent-amber-400 shrink-0"
                />
              </label>

              <label className="flex items-center justify-between gap-3 text-xs text-slate-300 cursor-pointer">
                <span>Alertes Telegram Bot (≥ {draft.filters.min_affinity_alert_percent} %)</span>
                <input
                  type="checkbox"
                  disabled={isStaticMode}
                  checked={draft.notifications.telegram_enabled}
                  onChange={(e) =>
                    setDraft((p) => ({
                      ...p,
                      notifications: { ...p.notifications, telegram_enabled: e.target.checked },
                    }))
                  }
                  className="w-4 h-4 accent-amber-400 shrink-0"
                />
              </label>

              <label className="flex items-center justify-between gap-3 text-xs text-slate-300 cursor-pointer">
                <span>Alertes Webhook Discord</span>
                <input
                  type="checkbox"
                  disabled={isStaticMode}
                  checked={draft.notifications.discord_enabled}
                  onChange={(e) =>
                    setDraft((p) => ({
                      ...p,
                      notifications: { ...p.notifications, discord_enabled: e.target.checked },
                    }))
                  }
                  className="w-4 h-4 accent-amber-400 shrink-0"
                />
              </label>
            </div>
          </div>

          {!isStaticMode ? (
            <button
              type="button"
              onClick={handleSave}
              disabled={saving}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-xs font-semibold bg-amber-400 hover:bg-amber-300 text-slate-950 transition-colors cursor-pointer disabled:opacity-50"
            >
              {savedToast ? <Check className="w-4 h-4" /> : <Save className="w-4 h-4" />}
              <span>{savedToast ? 'Enregistré dans config.yaml' : 'Enregistrer la configuration'}</span>
            </button>
          ) : null}
        </div>

        {/* Boutiques & Sources modulaires */}
        <div className="lg:col-span-7 p-4 sm:p-5 rounded-xl bg-[#111827] border border-slate-800 space-y-4">
          <div>
            <h2 className="text-base font-semibold text-slate-100">Sources de veille activées</h2>
            <p className="text-xs text-slate-400 mt-1">
              Agrégateurs, boutiques spécialisées et flux de sorties VF surveillés.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {Object.entries(draft.shops).map(([key, shop]) => (
              <label
                key={key}
                className={`flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-lg border text-xs transition-colors ${
                  isStaticMode ? '' : 'cursor-pointer'
                } ${
                  shop.enabled
                    ? 'bg-[#0B1120] border-slate-700 text-slate-100'
                    : 'bg-[#0B1120]/40 border-slate-800/70 text-slate-500'
                }`}
              >
                <div className="min-w-0">
                  <div className="font-medium truncate">{shop.label}</div>
                  <div className="text-[11px] text-slate-500">
                    {shop.type === 'both'
                      ? 'Promos & Précommandes'
                      : shop.type === 'deals'
                        ? 'Promos / Bons plans'
                        : 'Futures sorties'}
                  </div>
                </div>
                <input
                  type="checkbox"
                  disabled={isStaticMode}
                  checked={shop.enabled}
                  onChange={() => toggleShop(key)}
                  className="w-4 h-4 accent-amber-400 shrink-0"
                />
              </label>
            ))}
          </div>
        </div>
      </div>

      {/* Journal du dernier scan */}
      <div className="rounded-xl bg-[#111827] border border-slate-800 overflow-hidden">
        <div className="px-4 sm:px-5 py-3.5 border-b border-slate-800">
          <h2 className="text-sm font-semibold text-slate-100">Rapport du dernier scan par source</h2>
        </div>

        {/* Cartes empilées sur mobile (zéro scroll horizontal) */}
        <div className="md:hidden divide-y divide-slate-800/70">
          {logs.map((log, idx) => (
            <div key={`${log.source}-${idx}`} className="p-3.5 space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-semibold text-slate-100 truncate">{log.source}</span>
                <span className="font-mono text-xs text-emerald-400 tabular-nums shrink-0">
                  {log.itemsFound} entrées
                </span>
              </div>
              <p className="text-xs text-slate-300 leading-relaxed break-words">{log.message}</p>
              <div className="flex items-center justify-between text-[11px] text-slate-500 font-mono">
                <span>{log.category === 'deals' ? 'Promos' : log.category === 'upcoming' ? 'Sorties' : 'MyLudo'}</span>
                <span>{log.durationMs} ms</span>
              </div>
            </div>
          ))}
        </div>

        {/* Table Desktop */}
        <div className="hidden md:block overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-[11px] text-slate-400 bg-[#0B1120]/50">
                <th className="py-2.5 px-5">Source</th>
                <th className="py-2.5 px-4">Type</th>
                <th className="py-2.5 px-4">Résultat</th>
                <th className="py-2.5 px-4 text-right">Entrées</th>
                <th className="py-2.5 px-5 text-right">Durée</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {logs.map((log, idx) => (
                <tr key={`${log.source}-${idx}`} className="hover:bg-slate-800/30">
                  <td className="py-2.5 px-5 font-medium text-slate-100">{log.source}</td>
                  <td className="py-2.5 px-4 text-slate-400">
                    {log.category === 'deals' ? 'Promos' : log.category === 'upcoming' ? 'Sorties' : 'MyLudo'}
                  </td>
                  <td className="py-2.5 px-4 text-slate-300">{log.message}</td>
                  <td className="py-2.5 px-4 text-right font-mono tabular-nums text-slate-200">
                    {log.itemsFound}
                  </td>
                  <td className="py-2.5 px-5 text-right font-mono tabular-nums text-slate-400">
                    {log.durationMs} ms
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
