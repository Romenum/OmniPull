import { useMemo, useState } from 'react';
import {
  CheckCircle2,
  Clock,
  Download,
  ExternalLink,
  FileAudio,
  FileVideo,
  Image as ImageIcon,
  Loader2,
  Sparkles,
  User,
} from 'lucide-react';
import { buildProxyUrl } from '../lib/api';
import {
  DownloadRequestPayload,
  ExtractResult,
  MediaItem,
  MediaQuality,
  QualityPreference,
} from '../types';
import { PlatformBadge } from './PlatformBadge';

interface SingleMediaViewProps {
  result: ExtractResult;
  item: MediaItem;
  apiBaseUrl: string;
  defaultQuality: QualityPreference;
  isDownloading: boolean;
  onDownload: (payload: DownloadRequestPayload, quality: MediaQuality) => void;
}

function pickInitialQuality(qualities: MediaQuality[], pref: QualityPreference): MediaQuality {
  const nonAudio = qualities.filter((q) => q.kind !== 'audio');
  if (nonAudio.length === 0) return qualities[0];
  if (pref === '1080') {
    const match = nonAudio.find((q) => q.height && q.height <= 1080);
    if (match) return match;
  }
  if (pref === '720') {
    const match = nonAudio.find((q) => q.height && q.height <= 720);
    if (match) return match;
  }
  return nonAudio.find((q) => q.recommended) || nonAudio[0];
}

export function SingleMediaView({
  result,
  item,
  apiBaseUrl,
  defaultQuality,
  isDownloading,
  onDownload,
}: SingleMediaViewProps) {
  const videoOrImageQualities = useMemo(
    () => item.qualities.filter((q) => q.kind !== 'audio'),
    [item.qualities],
  );
  const audioQualities = useMemo(
    () => item.qualities.filter((q) => q.kind === 'audio'),
    [item.qualities],
  );

  const [mode, setMode] = useState<'media' | 'audio'>(
    videoOrImageQualities.length > 0 ? 'media' : 'audio',
  );
  const [selectedId, setSelectedId] = useState<string>(
    () => pickInitialQuality(item.qualities, defaultQuality).id,
  );
  const [thumbErr, setThumbErr] = useState(false);

  const activeList = mode === 'audio' ? audioQualities : videoOrImageQualities;
  const selectedQuality =
    activeList.find((q) => q.id === selectedId) || activeList[0] || item.qualities[0];

  const previewFilename = useMemo(() => {
    const base = item.suggested_filename.replace(/\.[^.]+$/, '');
    const suffix =
      selectedQuality.kind === 'audio'
        ? '_audio'
        : selectedQuality.short_label &&
            !['original', 'padrao', 'melhor'].includes(selectedQuality.short_label.toLowerCase())
          ? `_${selectedQuality.short_label.replace(/[^a-zA-Z0-9_-]/g, '')}`
          : '';
    const cleaned = base.replace(/_(HD|SD|WM|orig|Original|\d+p|\d+w|audio)$/i, '');
    return `${cleaned}${suffix}.${selectedQuality.ext}`;
  }, [item.suggested_filename, selectedQuality]);

  const thumbUrl = item.thumbnail ? buildProxyUrl(apiBaseUrl, item.thumbnail) : '';

  const handleSwitchMode = (next: 'media' | 'audio') => {
    setMode(next);
    const list = next === 'audio' ? audioQualities : videoOrImageQualities;
    if (list.length > 0) setSelectedId(list[0].id);
  };

  const handleSubmit = () => {
    const payload: DownloadRequestPayload = {
      source_url: item.source_url,
      direct_url: selectedQuality.direct_url,
      direct_audio_url: selectedQuality.direct_audio_url ?? null,
      engine: selectedQuality.direct_url && !selectedQuality.needs_ffmpeg ? 'direct' : item.engine,
      format_id: selectedQuality.format_id,
      ext: selectedQuality.ext,
      filename: previewFilename,
      kind: selectedQuality.kind === 'audio' ? 'audio' : item.type,
      needs_ffmpeg: selectedQuality.needs_ffmpeg,
      platform_id: result.platform.id,
      author: result.author,
      site_name: result.site_name,
      title: item.title,
      quality_label: selectedQuality.short_label,
    };
    onDownload(payload, selectedQuality);
  };

  return (
    <div className="animate-slide-up rounded-3xl overflow-hidden glass-panel shadow-xl shadow-black/10 dark:shadow-black/30">
      {/* Thumbnail & metadata */}
      <div className="relative bg-slate-900 aspect-video sm:aspect-[16/8] max-h-72 overflow-hidden">
        {thumbUrl && !thumbErr ? (
          <img
            src={thumbUrl}
            alt={item.title}
            onError={() => setThumbErr(true)}
            className="w-full h-full object-cover"
          />
        ) : (
          <div className="w-full h-full flex items-center justify-center bg-gradient-to-br from-slate-800 to-slate-900 text-slate-400">
            {item.type === 'video' ? (
              <FileVideo className="w-12 h-12 opacity-60" />
            ) : (
              <ImageIcon className="w-12 h-12 opacity-60" />
            )}
          </div>
        )}
        <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/25 to-transparent" />

        <div className="absolute top-3 left-3 right-3 flex items-start justify-between gap-2">
          <PlatformBadge
            id={result.platform.id}
            name={result.platform.name}
            color={result.platform.color}
            domain={result.platform.domain}
            faviconUrl={result.platform.favicon_url}
            noWatermark={result.no_watermark}
          />
          {item.duration_label && (
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-black/70 backdrop-blur text-white text-xs font-medium">
              <Clock className="w-3 h-3" />
              {item.duration_label}
            </span>
          )}
        </div>

        <div className="absolute bottom-3 left-4 right-4 text-white">
          <h2 className="text-base sm:text-lg font-bold leading-snug line-clamp-2">
            {item.title}
          </h2>
          <div className="flex items-center gap-3 mt-1.5 text-xs text-slate-200">
            {(result.author || result.site_name) && (
              <span className="inline-flex items-center gap-1 truncate">
                <User className="w-3.5 h-3.5 shrink-0" />
                {result.author ? `@${result.author.replace(/^@/, '')}` : result.site_name}
              </span>
            )}
            <a
              href={result.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-indigo-300 hover:text-white transition-colors shrink-0"
            >
              <ExternalLink className="w-3 h-3" />
              Abrir origem
            </a>
          </div>
        </div>
      </div>

      {/* Quality & format picker */}
      <div className="p-4 sm:p-5 space-y-4">
        {result.fallback_notice && (
          <div className="text-xs rounded-xl px-3 py-2 bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-500/25">
            {result.fallback_notice}
          </div>
        )}

        {audioQualities.length > 0 && videoOrImageQualities.length > 0 && (
          <div className="grid grid-cols-2 p-1 rounded-2xl bg-slate-200/70 dark:bg-surface-900/70 gap-1">
            <button
              type="button"
              onClick={() => handleSwitchMode('media')}
              className={`flex items-center justify-center gap-2 py-2 rounded-xl text-xs font-semibold transition-all ${
                mode === 'media'
                  ? 'bg-white dark:bg-surface-800 text-slate-900 dark:text-white shadow'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              <FileVideo className="w-4 h-4" />
              Vídeo ({videoOrImageQualities.length})
            </button>
            <button
              type="button"
              onClick={() => handleSwitchMode('audio')}
              className={`flex items-center justify-center gap-2 py-2 rounded-xl text-xs font-semibold transition-all ${
                mode === 'audio'
                  ? 'bg-white dark:bg-surface-800 text-slate-900 dark:text-white shadow'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              <FileAudio className="w-4 h-4" />
              Somente áudio ({audioQualities.length})
            </button>
          </div>
        )}

        <div>
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              {activeList.length > 1 ? 'Escolha a qualidade' : 'Qualidade detectada'}
            </span>
            {mode === 'media' && !result.ffmpeg_available && item.type === 'video' && (
              <span className="text-[11px] text-amber-600 dark:text-amber-400">
                Instale FFmpeg para mesclar 1080p+/MP3
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {activeList.map((q) => {
              const selected = q.id === selectedQuality.id;
              return (
                <button
                  key={q.id}
                  type="button"
                  onClick={() => setSelectedId(q.id)}
                  className={`flex items-center justify-between gap-2 p-3 rounded-2xl border text-left transition-all ${
                    selected
                      ? 'border-indigo-500 bg-indigo-500/10 dark:bg-indigo-500/15 ring-1 ring-indigo-500/40'
                      : 'border-slate-200 dark:border-white/10 hover:border-indigo-400/50 bg-white/50 dark:bg-surface-900/40'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="text-sm font-semibold truncate">{q.label}</span>
                      {q.recommended && (
                        <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-md bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 text-[10px] font-bold shrink-0">
                          <Sparkles className="w-2.5 h-2.5" />
                          Melhor
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 truncate">
                      {q.note}
                      {q.filesize_label ? ` • ~${q.filesize_label}` : ''}
                    </p>
                  </div>
                  <CheckCircle2
                    className={`w-5 h-5 shrink-0 transition-colors ${
                      selected
                        ? 'text-indigo-500 dark:text-indigo-400'
                        : 'text-slate-300 dark:text-white/15'
                    }`}
                  />
                </button>
              );
            })}
          </div>
        </div>

        {/* Filename preview */}
        <div className="rounded-xl px-3 py-2.5 bg-slate-100 dark:bg-surface-900/60 border border-slate-200/80 dark:border-white/5">
          <p className="text-[10px] uppercase tracking-wider font-semibold text-slate-500 dark:text-slate-400">
            Nome do arquivo
          </p>
          <p className="text-xs font-mono text-slate-700 dark:text-slate-200 truncate mt-0.5">
            {previewFilename}
          </p>
        </div>

        {/* Download CTA */}
        <button
          type="button"
          disabled={isDownloading}
          onClick={handleSubmit}
          className="w-full py-3.5 px-5 rounded-2xl bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-600 hover:brightness-110 active:scale-[0.99] text-white font-semibold text-sm flex items-center justify-center gap-2 shadow-lg shadow-indigo-500/25 disabled:opacity-60 transition-all"
        >
          {isDownloading ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              Baixando em {selectedQuality.short_label}...
            </>
          ) : (
            <>
              <Download className="w-4 h-4" />
              Baixar {selectedQuality.label}
            </>
          )}
        </button>
      </div>
    </div>
  );
}
