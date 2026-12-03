import { useEffect, useState } from 'react';
import { Check, Copy, FileCode2 } from 'lucide-react';

export function AutomationView() {
  const [files, setFiles] = useState<Record<string, string>>({});
  const [selectedFile, setSelectedFile] = useState<string>('config.yaml');
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    fetch('/api/deliverables')
      .then((r) => r.json())
      .then((data) => {
        const map = (data.files || {}) as Record<string, string>;
        setFiles(map);
        const keys = Object.keys(map);
        if (keys.length > 0 && !map[selectedFile]) {
          setSelectedFile(keys[0]);
        }
      })
      .catch(() => {});
  }, []);

  const fileList = Object.keys(files);
  const currentContent = files[selectedFile] || '';

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(currentContent);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // clipboard unavailable
    }
  };

  return (
    <section className="space-y-5">
      <div className="p-5 rounded-xl bg-[#111827] border border-slate-800 space-y-2">
        <h2 className="text-base font-semibold text-slate-100">
          Architecture Python 3.12+ (FastAPI + Playwright) & Automatisation GitHub Actions
        </h2>
        <p className="text-xs text-slate-400 leading-relaxed max-w-3xl">
          L’intégralité du moteur LudoRadar repose sur un backend Python unifié : ingestion Playwright MyLudo, scrapers modulaires (Meeple Malin, Knapix, Ludum, Philibert, MyLudo Sorties, LudoVox RSS), cache SQLite persistant, alertes Telegram/Discord dédupliquées et déploiement gratuit GitHub Pages.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <aside className="lg:col-span-3 rounded-xl bg-[#111827] border border-slate-800 p-3 space-y-1">
          <div className="px-2.5 py-1.5 text-[11px] font-medium text-slate-400">
            Fichiers inclus dans le projet
          </div>
          {fileList.map((name) => (
            <button
              key={name}
              type="button"
              onClick={() => setSelectedFile(name)}
              className={`w-full text-left flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-mono transition-colors cursor-pointer ${
                selectedFile === name
                  ? 'bg-slate-800 text-amber-300 font-medium'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
              }`}
            >
              <FileCode2 className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate">{name}</span>
            </button>
          ))}
        </aside>

        <div className="lg:col-span-9 rounded-xl bg-[#111827] border border-slate-800 overflow-hidden flex flex-col">
          <div className="flex items-center justify-between gap-4 px-4 py-3 border-b border-slate-800 bg-[#0B1120]/60">
            <span className="font-mono text-xs text-slate-200 truncate">{selectedFile}</span>
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copied ? 'Copié' : 'Copier'}</span>
            </button>
          </div>
          <pre className="p-4 text-xs font-mono text-slate-300 overflow-auto max-h-[600px] leading-relaxed">
            <code>{currentContent}</code>
          </pre>
        </div>
      </div>
    </section>
  );
}
