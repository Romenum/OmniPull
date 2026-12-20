import { ClipboardPaste, X } from 'lucide-react';
import { localDetectPlatformHint } from '../lib/api';
import { PlatformBadge } from './PlatformBadge';

interface ClipboardBannerProps {
  url: string;
  onPasteAndFetch: (url: string) => void;
  onDismiss: () => void;
}

export function ClipboardBanner({ url, onPasteAndFetch, onDismiss }: ClipboardBannerProps) {
  const hint = localDetectPlatformHint(url);
  const shortUrl = url.length > 52 ? `${url.slice(0, 52)}...` : url;

  return (
    <div className="animate-slide-up rounded-2xl p-3.5 bg-indigo-500/10 dark:bg-indigo-500/15 border border-indigo-500/25 flex items-center gap-3">
      <div className="w-9 h-9 rounded-xl bg-indigo-500 text-white flex items-center justify-center shrink-0">
        <ClipboardPaste className="w-4 h-4" />
      </div>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-xs font-semibold text-indigo-700 dark:text-indigo-300">
            Link na área de transferência
          </span>
          {hint && (
            <PlatformBadge
              id={hint.id}
              name={hint.name}
              color={hint.color}
              domain={hint.domain}
              noWatermark={hint.noWatermark}
              compact
            />
          )}
        </div>
        <p className="text-xs text-slate-600 dark:text-slate-300 truncate mt-0.5">{shortUrl}</p>
      </div>

      <div className="flex items-center gap-1.5 shrink-0">
        <button
          type="button"
          onClick={() => onPasteAndFetch(url)}
          className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors"
        >
          Colar
        </button>
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Ignorar sugestão"
          className="p-1.5 rounded-lg text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 hover:bg-black/5 dark:hover:bg-white/10 transition-colors"
        >
          <X className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}
