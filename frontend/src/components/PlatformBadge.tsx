import { useState } from 'react';
import { Sparkles } from 'lucide-react';
import { PlatformIconGlyph } from '../lib/platformIcons';

interface PlatformBadgeProps {
  id: string;
  name: string;
  color: string;
  domain?: string;
  faviconUrl?: string | null;
  noWatermark?: boolean;
  compact?: boolean;
}

export function PlatformBadge({
  id,
  name,
  color,
  domain,
  faviconUrl,
  noWatermark,
  compact = false,
}: PlatformBadgeProps) {
  const [imgFailed, setImgFailed] = useState(false);
  const resolvedFavicon =
    faviconUrl || (domain && domain !== 'web' ? `https://www.google.com/s2/favicons?domain=${domain}&sz=64` : null);

  return (
    <div className="inline-flex items-center gap-1.5 flex-wrap">
      <span
        className={`inline-flex items-center gap-1.5 rounded-full font-semibold border ${
          compact ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-1 text-xs'
        }`}
        style={{
          borderColor: `${color}45`,
          backgroundColor: `${color}18`,
        }}
      >
        {resolvedFavicon && !imgFailed ? (
          <img
            src={resolvedFavicon}
            alt=""
            onError={() => setImgFailed(true)}
            className={compact ? 'w-3.5 h-3.5 rounded-sm object-contain' : 'w-4 h-4 rounded-sm object-contain'}
          />
        ) : (
          <span style={{ color }}>
            <PlatformIconGlyph platformId={id} className={compact ? 'w-3 h-3' : 'w-3.5 h-3.5'} />
          </span>
        )}
        <span className="text-slate-800 dark:text-slate-100">{name}</span>
      </span>

      {noWatermark && (
        <span
          className={`inline-flex items-center gap-1 rounded-full font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30 ${
            compact ? 'px-2 py-0.5 text-[10px]' : 'px-2.5 py-1 text-xs'
          }`}
        >
          <Sparkles className="w-3 h-3" />
          Sem marca d&apos;água
        </span>
      )}
    </div>
  );
}
