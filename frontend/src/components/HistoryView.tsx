import { useMemo, useState } from 'react';
import {
  Archive,
  Clock,
  ExternalLink,
  FileAudio,
  Film,
  Image as ImageIcon,
  RotateCw,
  Search,
  Trash2,
} from 'lucide-react';
import { buildProxyUrl } from '../lib/api';
import { HistoryEntry } from '../types';
import { PlatformBadge } from './PlatformBadge';

interface HistoryViewProps {
  entries: HistoryEntry[];
  apiBaseUrl: string;
  onReFetch: (url: string) => void;
  onRemove: (id: string) => void;
  onClearAll: () => void;
}

function formatDate(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleString('pt-BR', {
      day: '2-digit',
      month: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function HistoryView({
  entries,
  apiBaseUrl,
  onReFetch,
  onRemove,
  onClearAll,
}: HistoryViewProps) {
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return entries;
    return entries.filter(
      (e) =>
        e.title.toLowerCase().includes(q) ||
        e.filename.toLowerCase().includes(q) ||
        e.platform.name.toLowerCase().includes(q) ||
        (e.author || '').toLowerCase().includes(q),
    );
  }, [entries, query]);

  if (entries.length === 0) {
    return (
      <div className="animate-fade-in rounded-3xl p-10 glass-panel text-center space-y-3">
        <div className="w-14 h-14 mx-auto rounded-2xl bg-slate-200/70 dark:bg-white/5 flex items-center justify-center text-slate-400">
          <Clock className="w-7 h-7" />
        </div>
        <h2 className="text-base font-bold">Histórico vazio</h2>
        <p className="text-sm text-slate-500 dark:text-slate-400 max-w-xs mx-auto">
          Os vídeos, imagens, áudios e pacotes ZIP que você baixar aparecerão aqui para acesso rápido.
        </p>
      </div>
    );
  }

  return (
    <div className="animate-fade-in space-y-4 pb-8">
      <div className="flex items-center gap-2">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Buscar por nome, perfil ou rede..."
            className="w-full pl-10 pr-4 py-2.5 rounded-2xl glass-panel text-sm outline-none focus:ring-2 focus:ring-indigo-500/40"
          />
        </div>
        <button
          type="button"
          onClick={onClearAll}
          className="px-3.5 py-2.5 rounded-2xl bg-rose-500/10 hover:bg-rose-500/20 text-rose-600 dark:text-rose-400 text-xs font-semibold flex items-center gap-1.5 transition-colors shrink-0"
        >
          <Trash2 className="w-3.5 h-3.5" />
          Limpar
        </button>
      </div>

      <div className="space-y-2.5">
        {filtered.map((entry) => {
          const thumb = entry.thumbnail ? buildProxyUrl(apiBaseUrl, entry.thumbnail) : '';
          const KindIcon =
            entry.kind === 'zip'
              ? Archive
              : entry.kind === 'audio'
                ? FileAudio
                : entry.kind === 'video'
                  ? Film
                  : ImageIcon;

          return (
            <div
              key={entry.id}
              className="rounded-2xl p-3 glass-panel flex items-center gap-3 hover:border-indigo-500/30 transition-colors"
            >
              <div className="w-16 h-16 rounded-xl overflow-hidden bg-slate-900 shrink-0 flex items-center justify-center text-slate-400 relative">
                {thumb ? (
                  <img src={thumb} alt="" className="w-full h-full object-cover" />
                ) : (
                  <KindIcon className="w-6 h-6" />
                )}
                <span className="absolute bottom-1 right-1 p-1 rounded-md bg-black/70 text-white">
                  <KindIcon className="w-3 h-3" />
                </span>
              </div>

              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <PlatformBadge
                    id={entry.platform.id}
                    name={entry.platform.name}
                    color={entry.platform.color}
                    domain={entry.platform.domain}
                    faviconUrl={entry.platform.favicon_url}
                    compact
                  />
                  <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-200/70 dark:bg-white/10 text-slate-600 dark:text-slate-300">
                    {entry.kind === 'zip' ? `${entry.itemCount} itens • ZIP` : entry.qualityLabel}
                  </span>
                </div>
                <p className="text-sm font-semibold truncate">{entry.title}</p>
                <p className="text-[11px] font-mono text-slate-500 dark:text-slate-400 truncate">
                  {entry.filename} • {formatDate(entry.createdAt)}
                </p>
              </div>

              <div className="flex flex-col sm:flex-row items-center gap-1 shrink-0">
                <button
                  type="button"
                  onClick={() => onReFetch(entry.url)}
                  title="Buscar e baixar novamente"
                  className="p-2 rounded-xl bg-indigo-500/10 hover:bg-indigo-500/20 text-indigo-600 dark:text-indigo-400 transition-colors"
                >
                  <RotateCw className="w-4 h-4" />
                </button>
                <a
                  href={entry.url}
                  target="_blank"
                  rel="noreferrer"
                  title="Abrir link original"
                  className="p-2 rounded-xl bg-slate-200/70 dark:bg-white/5 hover:bg-slate-300/70 dark:hover:bg-white/10 text-slate-600 dark:text-slate-300 transition-colors"
                >
                  <ExternalLink className="w-4 h-4" />
                </a>
                <button
                  type="button"
                  onClick={() => onRemove(entry.id)}
                  title="Remover do histórico"
                  className="p-2 rounded-xl hover:bg-rose-500/15 text-slate-400 hover:text-rose-500 transition-colors"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
