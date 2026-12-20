export type PlatformCategory = 'primary' | 'extra' | 'future' | 'web';
export type PlatformStatus = 'active' | 'experimental' | 'future';

export interface PlatformInfo {
  id: string;
  name: string;
  category: PlatformCategory;
  color: string;
  domain: string;
  favicon_url: string | null;
  icon: string;
  supports_audio: boolean;
  supports_gallery: boolean;
  no_watermark_note: boolean;
  status: PlatformStatus;
  description: string;
}

export interface MediaQuality {
  id: string;
  kind: 'video' | 'image' | 'audio';
  label: string;
  short_label: string;
  format_id: string;
  ext: string;
  width: number | null;
  height: number | null;
  fps?: number | null;
  filesize: number | null;
  filesize_label: string | null;
  note: string;
  direct_url: string | null;
  direct_audio_url?: string | null;
  recommended: boolean;
  watermarked: boolean;
  needs_ffmpeg: boolean;
}

export interface MediaItem {
  id: string;
  type: 'video' | 'image' | 'gif';
  title: string;
  thumbnail: string | null;
  source_url: string;
  duration: number | null;
  duration_label: string | null;
  width: number | null;
  height: number | null;
  engine: 'direct' | 'ytdlp' | 'telegram_mtproto';
  watermarked: boolean;
  source_tag?: string;
  suggested_filename: string;
  qualities: MediaQuality[];
}

export interface ExtractResult {
  url: string;
  platform: PlatformInfo;
  mode: 'social' | 'webpage';
  engine: string;
  title: string;
  author: string | null;
  site_name: string | null;
  thumbnail: string | null;
  description: string | null;
  no_watermark: boolean;
  ffmpeg_available: boolean;
  fallback_notice?: string;
  items: MediaItem[];
}

export interface HealthResponse {
  status: string;
  ytdlp_version: string;
  ffmpeg_available: boolean;
  local_ips: string[];
  cookies_count?: number;
  cookies_domains?: string[];
  telegram_authorized?: boolean;
}

export interface TelegramStatus {
  configured: boolean;
  authorized: boolean;
  phone: string | null;
  user: {
    id: number;
    username: string | null;
    first_name: string | null;
  } | null;
  error?: string;
}

export interface CookiesSummary {
  has_cookies: boolean;
  cookie_count: number;
  domains: string[];
}

export interface DownloadRequestPayload {
  source_url: string;
  direct_url?: string | null;
  direct_audio_url?: string | null;
  engine: 'direct' | 'ytdlp' | 'telegram_mtproto';
  format_id?: string | null;
  ext: string;
  filename?: string | null;
  kind: 'video' | 'image' | 'gif' | 'audio';
  needs_ffmpeg?: boolean;
  platform_id?: string | null;
  author?: string | null;
  site_name?: string | null;
  title?: string | null;
  quality_label?: string | null;
  job_id?: string | null;
}

export interface JobProgress {
  job_id: string;
  phase: 'starting' | 'downloading' | 'merging' | 'zipping' | 'done' | 'error';
  percent: number;
  downloaded_bytes: number;
  total_bytes: number | null;
  speed_bps: number | null;
  current_item: number;
  total_items: number;
  message: string;
}

export type ThemeMode = 'dark' | 'light';
export type BatchPreference = 'ask' | 'zip' | 'individual';
export type QualityPreference = 'best' | '1080' | '720';

export interface AppSettings {
  apiBaseUrl: string; // Empty string => relative '/api' (Vite dev proxy)
  theme: ThemeMode;
  defaultQuality: QualityPreference;
  batchPreference: BatchPreference;
  minWebImageSize: number;
  autoCheckClipboard: boolean;
}

export interface HistoryEntry {
  id: string;
  url: string;
  title: string;
  filename: string;
  thumbnail: string | null;
  platform: PlatformInfo;
  kind: 'video' | 'image' | 'gif' | 'audio' | 'zip';
  qualityLabel: string;
  itemCount: number;
  createdAt: string;
  author: string | null;
}
