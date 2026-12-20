import { useMemo, useState } from 'react';
import {
  Archive,
  Check,
  CheckSquare,
  Download,
  ExternalLink,
  Film,
  Image as ImageIcon,
  Loader2,
  Maximize2,
  Square,
  X,
} from 'lucide-react';
import { buildProxyUrl } from '../lib/api';
import { BatchPreference, DownloadRequestPayload, ExtractResult, MediaItem } from '../types';
import { PlatformBadge } from './PlatformBadge';

interface BatchMediaViewProps {
  result: ExtractResult;
  apiBaseUrl: string;
  minImageSizeDefault: number;
  batchPreference: BatchPreference;
  isDownloading: boolean;
  onDownloadZip: (items: DownloadRequestPayload[]) => void;
  onDownloadIndividuals: (items: DownloadRequestPayload[]) => void;
}

type TypeFilter = 'all' | 'image' | 'video' | 'gif';

export function BatchMediaView({
  result,
  apiBaseUrl,
  minImageSizeDefault,
  batchPreference,
  isDownloading,
  onDownloadZip,
  onDownloadIndividuals,
}: BatchMediaViewProps) {
  const [typeFilter, setTypeFilter] = useState<TypeFilter>('all');
  const [minSize, setMinSize] = useState<number>(
    result.mode === 'webpage' ? minImageSizeDefault : 0,
  );
  const [selectedIds, setSelectedIds] = useState<Set<string>>(
    () => new Set(result.items.map((it) => it.id)),
  );
  const [qualityChoice, setQualityChoice] = useState<Record<string, string>>(() => {
    const map: Record<string, string> = {};
    for (const it of result.items) {
      map[it.id] = (it.qualities.find((q) => q.recommended) || it.qualities[0])?.id || '';
    }
    return map;
  });
  const [previewItem, setPreviewItem] = useState<MediaItem | null>(null);
  const [measuredDims, setMeasuredDims] = useState<Record<string, { w: number; h: number }>>({});

  const sizeFilteredItems = useMemo(() => {
    return result.items.filter((item) => {
      if (minSize > 0 && item.type === 'image') {
        const w = item.width || measuredDims[item.id]?.w || 0;
        const h = item.height || measuredDims[item.id]?.h || 0;
        const maxDim = Math.max(w, h);
        if (maxDim > 0 && maxDim < minSize) return false;
      }
      return true;
    });
  }, [result.items, minSize, measuredDims]);

  const counts = useMemo(() => {
    return {
      all: sizeFilteredItems.length,
      video: sizeFilteredItems.filter((i) => i.type === 'video').length,
      image: sizeFilteredItems.filter((i) => i.type === 'image').length,
      gif: sizeFilteredItems.filter((i) => i.type === 'gif').length,
    };
  }, [sizeFilteredItems]);

  const filteredItems = useMemo(() => {
    if (typeFilter === 'all') return sizeFilteredItems;
    return sizeFilteredItems.filter((item) => item.type === typeFilter);
  }, [sizeFilteredItems, typeFilter]);

  const visibleSelectedIds = useMemo(
    () => filteredItems.filter((i) => selectedIds.has(i.id)).map((i) => i.id),
    [filteredItems, selectedIds],
  );

  const toggleItem = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectAllVisible = () => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const item of filteredItems) next.add(item.id);
      return next;
    });
  };

  const clearSelection = () => {
    setSelectedIds(new Set());
  };

  const buildSelectedPayloads = (): DownloadRequestPayload[] => {
    return filteredItems
      .filter((item) => selectedIds.has(item.id))
      .map((item) => {
        const q =
          item.qualities.find((x) => x.id === qualityChoice[item.id]) ||
          item.qualities[0];
        return {
          source_url: item.source_url,
          direct_url: q.direct_url,
          direct_audio_url: q.direct_audio_url ?? null,
          engine: q.direct_url && !q.needs_ffmpeg ? 'direct' : item.engine,
          format_id: q.format_id,
          ext: q.ext,
          filename: item.suggested_filename.replace(/\.[^.]+$/, `.${q.ext}`),
          kind: q.kind === 'audio' ? 'audio' : item.type,
          needs_ffmpeg: q.needs_ffmpeg,
          platform_id: result.platform.id,
          author: result.author,
          site_name: result.site_name,
          title: item.title,
          quality_label: q.short_label,
        };
      });
  };

  const selectedCount = visibleSelectedIds.length;

  return (
    <div className="animate-slide-up space-y-4 pb-28">
      {/* Summary Header */}
      <div className="rounded-3xl p-4 sm:p-5 glass-panel space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <PlatformBadge
              id={result.platform.id}
              name={result.platform.name}
              color={result.platform.color}
              domain={result.platform.domain}
              faviconUrl={result.platform.favicon_url}
              noWatermark={result.no_watermark}
            />
            <h2 className="text-base sm:text-lg font-bold mt-2 line-clamp-2">{result.title}</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 truncate">
              {result.author ? `@${result.author.replace(/^@/, '')}` : result.site_name} •{' '}
              {result.items.length} {result.items.length === 1 ? 'mídia encontrada' : 'mídias encontradas'}
            </p>
          </div>
          <a
            href={result.url}
            target="_blank"
            rel="noreferrer"
            title="Abrir página original"
            className="p-2 rounded-xl bg-slate-200/70 dark:bg-white/5 hover:bg-slate-300/70 dark:hover:bg-white/10 transition-colors shrink-0"
          >
            <ExternalLink className="w-4 h-4" />
          </a>
        </div>

        {/* Filters */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-200/70 dark:border-white/10">
          <div className="flex items-center gap-1.5 flex-wrap">
            {(
              [
                ['all', `Todas (${counts.all})`],
                ['video', `Vídeos (${counts.video})`],
                ['image', `Imagens (${counts.image})`],
                ['gif', `GIFs (${counts.gif})`],
              ] as Array<[TypeFilter, string]>
            )
              .filter(([key]) => key === 'all' || counts[key] > 0)
              .map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setTypeFilter(key)}
                  className={`px-3 py-1 rounded-full text-xs font-semibold transition-colors ${
                    typeFilter === key
                      ? 'bg-indigo-600 text-white'
                      : 'bg-slate-200/70 dark:bg-white/5 text-slate-600 dark:text-slate-300 hover:bg-slate-300/70 dark:hover:bg-white/10'
                  }`}
                >
                  {label}
                </button>
              ))}
          </div>

          <div className="flex items-center gap-2">
            {result.mode === 'webpage' && (
              <select
                value={minSize}
                onChange={(e) => setMinSize(Number(e.target.value))}
                className="text-xs rounded-lg px-2.5 py-1 bg-slate-200/70 dark:bg-surface-900 border border-slate-300/50 dark:border-white/10 outline-none"
                title="Filtrar tamanho mínimo de imagens conhecidas"
              >
                <option value={0}>Qualquer tamanho</option>
                <option value={200}>Mín. 200px</option>
                <option value={400}>Mín. 400px</option>
                <option value={800}>Mín. 800px</option>
              </select>
            )}

            <button
              type="button"
              onClick={selectedCount === filteredItems.length ? clearSelection : selectAllVisible}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-200/70 dark:bg-white/5 hover:bg-slate-300/70 dark:hover:bg-white/10 transition-colors"
            >
              {selectedCount === filteredItems.length && filteredItems.length > 0 ? (
                <>
                  <Square className="w-3.5 h-3.5" />
                  Limpar
                </>
              ) : (
                <>
                  <CheckSquare className="w-3.5 h-3.5" />
                  Tudo
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Grid */}
      {filteredItems.length === 0 ? (
        <div className="rounded-3xl p-8 glass-panel text-center text-sm text-slate-500 dark:text-slate-400">
          Nenhuma mídia corresponde aos filtros atuais. Tente reduzir o tamanho mínimo.
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
          {filteredItems.map((item) => {
            const isSelected = selectedIds.has(item.id);
            const thumb = item.thumbnail ? buildProxyUrl(apiBaseUrl, item.thumbnail) : '';
            const currentQId = qualityChoice[item.id] || item.qualities[0]?.id;
            const currentQ = item.qualities.find((q) => q.id === currentQId) || item.qualities[0];

            return (
              <div
                key={item.id}
                className={`group rounded-2xl overflow-hidden border transition-all bg-white dark:bg-surface-800 ${
                  isSelected
                    ? 'border-indigo-500 ring-2 ring-indigo-500/30 shadow-md'
                    : 'border-slate-200 dark:border-white/10 opacity-75 hover:opacity-100'
                }`}
              >
                <div
                  role="button"
                  tabIndex={0}
                  onClick={() => toggleItem(item.id)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      toggleItem(item.id);
                    }
                  }}
                  className="relative aspect-square bg-slate-900 overflow-hidden cursor-pointer"
                >
                  {thumb ? (
                    <img
                      src={thumb}
                      alt={item.title}
                      loading="lazy"
                      decoding="async"
                      onLoad={(e) => {
                        if (!item.width || !item.height) {
                          const nw = e.currentTarget.naturalWidth;
                          const nh = e.currentTarget.naturalHeight;
                          if (nw > 0 && nh > 0) {
                            setMeasuredDims((prev) =>
                              prev[item.id] ? prev : { ...prev, [item.id]: { w: nw, h: nh } },
                            );
                          }
                        }
                      }}
                      className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                    />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center text-slate-400">
                      {item.type === 'video' ? (
                        <Film className="w-8 h-8" />
                      ) : (
                        <ImageIcon className="w-8 h-8" />
                      )}
                    </div>
                  )}

                  {/* Type badge */}
                  <span className="absolute bottom-2 left-2 px-1.5 py-0.5 rounded-md bg-black/75 text-white text-[10px] font-semibold uppercase tracking-wide">
                    {item.type === 'video' ? 'Vídeo' : item.type === 'gif' ? 'GIF' : currentQ?.ext?.toUpperCase() || 'IMG'}
                    {item.duration_label ? ` • ${item.duration_label}` : ''}
                  </span>

                  {/* Check indicator */}
                  <span
                    className={`absolute top-2 left-2 w-6 h-6 rounded-full flex items-center justify-center transition-all border ${
                      isSelected
                        ? 'bg-indigo-600 border-indigo-400 text-white shadow'
                        : 'bg-black/45 border-white/50 text-transparent'
                    }`}
                  >
                    <Check className="w-3.5 h-3.5" strokeWidth={3} />
                  </span>

                  {/* Quick preview button */}
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setPreviewItem(item);
                    }}
                    aria-label="Ampliar prévia"
                    className="absolute top-2 right-2 w-6 h-6 rounded-full bg-black/50 hover:bg-black/80 text-white flex items-center justify-center transition-colors"
                  >
                    <Maximize2 className="w-3 h-3" />
                  </button>
                </div>

                {/* Quality selector per item when multiple qualities exist */}
                <div className="p-2 space-y-1">
                  <p className="text-[11px] font-medium truncate text-slate-700 dark:text-slate-200">
                    {item.title}
                  </p>
                  {item.qualities.length > 1 ? (
                    <select
                      value={currentQId}
                      onChange={(e) =>
                        setQualityChoice((prev) => ({ ...prev, [item.id]: e.target.value }))
                      }
                      className="w-full text-[10px] rounded-md px-1.5 py-1 bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 outline-none"
                    >
                      {item.qualities.map((q) => (
                        <option key={q.id} value={q.id}>
                          {q.label}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <p className="text-[10px] text-slate-500 dark:text-slate-400 truncate">
                      {[
                        (item.width && item.height
                          ? `${item.width}×${item.height}`
                          : measuredDims[item.id]
                            ? `${measuredDims[item.id].w}×${measuredDims[item.id].h}`
                            : null),
                        currentQ?.ext?.toUpperCase(),
                        currentQ?.filesize_label,
                      ]
                        .filter(Boolean)
                        .join(' • ')}
                    </p>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Sticky action bar */}
      {selectedCount > 0 && (
        <div className="fixed bottom-20 inset-x-0 z-20 pb-3 safe-bottom pointer-events-none">
          <div className="max-w-4xl mx-auto px-4">
            <div className="pointer-events-auto rounded-2xl p-3.5 glass-panel shadow-2xl border border-indigo-500/30 flex items-center justify-between gap-2 flex-wrap">
            <div className="text-xs sm:text-sm font-semibold">
              <span className="text-indigo-600 dark:text-indigo-400">{selectedCount}</span>{' '}
              {selectedCount === 1 ? 'selecionado' : 'selecionados'}
            </div>

            <div className="flex items-center gap-2">
              {batchPreference !== 'zip' && (
                <button
                  type="button"
                  disabled={isDownloading}
                  onClick={() => onDownloadIndividuals(buildSelectedPayloads())}
                  className="px-3.5 py-2 rounded-xl bg-slate-200 hover:bg-slate-300 dark:bg-white/10 dark:hover:bg-white/15 text-xs font-semibold flex items-center gap-1.5 disabled:opacity-60 transition-colors"
                >
                  {isDownloading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Download className="w-3.5 h-3.5" />
                  )}
                  Individuais
                </button>
              )}

              {batchPreference !== 'individual' && (
                <button
                  type="button"
                  disabled={isDownloading}
                  onClick={() => onDownloadZip(buildSelectedPayloads())}
                  className="px-4 py-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 hover:brightness-110 text-white text-xs font-semibold flex items-center gap-1.5 shadow-lg shadow-indigo-500/25 disabled:opacity-60 transition-all"
                >
                  {isDownloading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Archive className="w-3.5 h-3.5" />
                  )}
                  Baixar ZIP
                </button>
              )}
            </div>
            </div>
          </div>
        </div>
      )}

      {/* Lightbox preview modal */}
      {previewItem && (
        <div
          className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-4 animate-fade-in"
          onClick={() => setPreviewItem(null)}
        >
          <div
            className="relative max-w-3xl w-full rounded-3xl overflow-hidden bg-surface-900 border border-white/10"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setPreviewItem(null)}
              className="absolute top-3 right-3 z-10 w-9 h-9 rounded-full bg-black/60 hover:bg-black text-white flex items-center justify-center"
            >
              <X className="w-5 h-5" />
            </button>
            <div className="max-h-[75vh] flex items-center justify-center bg-black">
              {previewItem.type === 'video' && previewItem.qualities[0]?.direct_url ? (
                <video
                  src={buildProxyUrl(apiBaseUrl, previewItem.qualities[0].direct_url)}
                  controls
                  autoPlay
                  className="max-h-[75vh] w-full object-contain"
                />
              ) : (
                <img
                  src={buildProxyUrl(
                    apiBaseUrl,
                    previewItem.thumbnail || previewItem.qualities[0]?.direct_url,
                  )}
                  alt={previewItem.title}
                  className="max-h-[75vh] w-auto object-contain"
                />
              )}
            </div>
            <div className="p-3.5 flex items-center justify-between gap-3 text-white text-xs">
              <span className="truncate">{previewItem.title}</span>
              <span className="text-slate-400 shrink-0 font-mono">{previewItem.suggested_filename}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
