import {
  CookiesSummary,
  DownloadRequestPayload,
  ExtractResult,
  HealthResponse,
  JobProgress,
  PlatformInfo,
  TelegramStatus,
} from '../types';

function cleanBase(baseUrl: string): string {
  return (baseUrl || '').trim().replace(/\/+$/, '');
}

async function parseError(resp: Response): Promise<string> {
  try {
    const data = await resp.json();
    if (Array.isArray(data?.detail)) {
      return data.detail
        .map((d: { msg?: string }) => d?.msg || JSON.stringify(d))
        .join(' • ');
    }
    if (data?.detail) return String(data.detail);
  } catch {
    // fallback
  }
  return `Erro ${resp.status}: ${resp.statusText || 'falha na comunicação com o servidor'}`;
}

export function buildProxyUrl(baseUrl: string, targetUrl: string | null | undefined): string {
  if (!targetUrl) return '';
  if (targetUrl.startsWith('data:') || targetUrl.startsWith('blob:')) return targetUrl;
  const base = cleanBase(baseUrl);
  if (targetUrl.startsWith('/')) return `${base}${targetUrl}`;
  return `${base}/api/proxy?url=${encodeURIComponent(targetUrl)}`;
}

export async function checkHealth(baseUrl: string): Promise<HealthResponse> {
  const base = cleanBase(baseUrl);
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 7000);
  try {
    const resp = await fetch(`${base}/api/health`, { signal: controller.signal });
    if (!resp.ok) throw new Error(await parseError(resp));
    return (await resp.json()) as HealthResponse;
  } finally {
    window.clearTimeout(timer);
  }
}

export async function fetchPlatforms(baseUrl: string): Promise<PlatformInfo[]> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/platforms`);
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return (data.platforms || []) as PlatformInfo[];
}

export async function fetchCookiesSummary(baseUrl: string): Promise<CookiesSummary> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/cookies`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return (await resp.json()) as CookiesSummary;
}

export async function uploadCookies(
  baseUrl: string,
  content: string,
  merge = true,
): Promise<CookiesSummary> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/cookies`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ content, merge }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return (await resp.json()) as CookiesSummary;
}

export async function deleteCookies(baseUrl: string): Promise<CookiesSummary> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/cookies`, { method: 'DELETE' });
  if (!resp.ok) throw new Error(await parseError(resp));
  return (await resp.json()) as CookiesSummary;
}

export async function fetchTelegramStatus(baseUrl: string): Promise<TelegramStatus> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/telegram/status`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return (await resp.json()) as TelegramStatus;
}

export async function sendTelegramCode(
  baseUrl: string,
  payload: { api_id: number; api_hash: string; phone: string },
): Promise<{ status: string; user?: TelegramStatus['user'] }> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/telegram/send-code`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function verifyTelegramCode(
  baseUrl: string,
  payload: { code: string; password?: string },
): Promise<{ status: string; user?: TelegramStatus['user'] }> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/telegram/verify`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function logoutTelegram(baseUrl: string): Promise<TelegramStatus> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/telegram/logout`, { method: 'DELETE' });
  if (!resp.ok) throw new Error(await parseError(resp));
  return (await resp.json()) as TelegramStatus;
}

export function isDomainAuthenticated(domain: string | undefined, cookieDomains: string[]): boolean {
  if (!domain || !cookieDomains.length) return false;
  const host = domain.toLowerCase().replace(/^www\./, '');
  const aliases: Record<string, string[]> = {
    'x.com': ['x.com', 'twitter.com'],
    'twitter.com': ['x.com', 'twitter.com'],
    't.co': ['x.com', 'twitter.com'],
    'vs.co': ['vsco.co', 'vs.co'],
    'vsco.co': ['vsco.co', 'vs.co'],
    'vk.ru': ['vk.com', 'vk.ru'],
    'vk.com': ['vk.com', 'vk.ru'],
    'vkvideo.ru': ['vk.com', 'vk.ru'],
    'threads.com': ['threads.net', 'threads.com', 'instagram.com'],
    'threads.net': ['threads.net', 'threads.com', 'instagram.com'],
    'instagr.am': ['instagram.com'],
    'fb.watch': ['facebook.com'],
    'fb.com': ['facebook.com'],
    'youtu.be': ['youtube.com'],
    'pin.it': ['pinterest.com'],
    'flic.kr': ['flickr.com', 'flic.kr'],
    'flickr.com': ['flickr.com', 'flic.kr'],
    'redd.it': ['reddit.com'],
    'v.redd.it': ['reddit.com'],
    'i.redd.it': ['reddit.com'],
    'fav.me': ['deviantart.com'],
    'tmblr.co': ['tumblr.com'],
    'dai.ly': ['dailymotion.com'],
    's.kw.ai': ['kwai.com'],
  };
  const candidates = aliases[host] || [host];
  return cookieDomains.some((cd) => {
    const cleanCd = cd.toLowerCase().replace(/^\./, '');
    return candidates.some((c) => c === cleanCd || c.endsWith(`.${cleanCd}`) || cleanCd.endsWith(`.${c}`));
  });
}

export async function detectUrl(
  baseUrl: string,
  url: string,
): Promise<{ valid: boolean; url: string; platform: PlatformInfo | null }> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/detect`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function extractMedia(
  baseUrl: string,
  url: string,
  forceCrawl = false,
  deepCrawl = false,
): Promise<ExtractResult> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/extract`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url, force_crawl: forceCrawl, deep_crawl: deepCrawl }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return (await resp.json()) as ExtractResult;
}

export async function downloadSingleBlob(
  baseUrl: string,
  payload: DownloadRequestPayload,
): Promise<{ blob: Blob; filename: string }> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/download`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));

  const headerName = resp.headers.get('X-Suggested-Filename');
  const filename = headerName
    ? decodeURIComponent(headerName)
    : payload.filename || `download.${payload.ext || 'mp4'}`;
  const blob = await resp.blob();
  return { blob, filename };
}

export function createJobId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `job_${Date.now()}_${Math.random().toString(36).slice(2, 9)}`;
}

export async function fetchJobProgress(baseUrl: string, jobId: string): Promise<JobProgress> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/jobs/${encodeURIComponent(jobId)}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return (await resp.json()) as JobProgress;
}

export async function downloadBatchZipBlob(
  baseUrl: string,
  payload: {
    items: DownloadRequestPayload[];
    platform_id: string;
    author?: string | null;
    site_name?: string | null;
    title?: string | null;
    job_id?: string | null;
  },
): Promise<{ blob: Blob; filename: string }> {
  const base = cleanBase(baseUrl);
  const resp = await fetch(`${base}/api/download/batch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));

  const headerName = resp.headers.get('X-Suggested-Filename');
  const filename = headerName ? decodeURIComponent(headerName) : 'omnipull_lote.zip';
  const blob = await resp.blob();
  return { blob, filename };
}

export function extractFirstUrl(text: string): string | null {
  if (!text) return null;
  const match = text.match(/https?:\/\/[^\s<>"')\]}]+/i);
  return match ? match[0].replace(/[.,;:!?]+$/, '') : null;
}

export function localDetectPlatformHint(rawUrl: string): {
  id: string;
  name: string;
  color: string;
  domain: string;
  noWatermark?: boolean;
} | null {
  const urlStr = extractFirstUrl(rawUrl.trim());
  if (!urlStr) return null;
  try {
    const parsed = new URL(urlStr);
    const host = parsed.hostname.replace(/^www\./, '').toLowerCase();
    const rules: Array<[RegExp, string, string, string, boolean?]> = [
      [/(^|\.)(instagram\.com|instagr\.am)$/, 'instagram', 'Instagram', '#E1306C'],
      [/(^|\.)(tiktok\.com|vm\.tiktok\.com|vt\.tiktok\.com)$/, 'tiktok', 'TikTok', '#00F2EA', true],
      [/(^|\.)(facebook\.com|fb\.watch|fb\.com|m\.facebook\.com)$/, 'facebook', 'Facebook', '#1877F2'],
      [/(^|\.)(twitter\.com|x\.com|t\.co|vxtwitter\.com|fxtwitter\.com)$/, 'twitter', 'X / Twitter', '#1D9BF0'],
      [/(^|\.)(threads\.net|threads\.com)$/, 'threads', 'Threads', '#A3A3A3'],
      [/(^|\.)(pinterest\.[a-z.]+|pin\.it)$/, 'pinterest', 'Pinterest', '#E60023'],
      [/(^|\.)(reddit\.com|redd\.it|v\.redd\.it|i\.redd\.it)$/, 'reddit', 'Reddit', '#FF4500'],
      [/(^|\.)vsco\.co$/, 'vsco', 'VSCO', '#C9B99B'],
      [/(^|\.)(vk\.com|vk\.ru|vkvideo\.ru)$/, 'vk', 'VK', '#0077FF'],
      [/(^|\.)(youtube\.com|youtu\.be|music\.youtube\.com)$/, 'youtube', 'YouTube', '#FF0000'],
      [/(^|\.)bsky\.app$/, 'bluesky', 'Bluesky', '#0085FF'],
      [/(^|\.)(tumblr\.com|tmblr\.co)$/, 'tumblr', 'Tumblr', '#35465C'],
      [/(^|\.)(mastodon\.[a-z.]+|mstdn\.[a-z.]+|fosstodon\.org)$/, 'mastodon', 'Mastodon', '#6364FF'],
      [/(^|\.)imgur\.com$/, 'imgur', 'Imgur', '#1BB76E'],
      [/(^|\.)vimeo\.com$/, 'vimeo', 'Vimeo', '#1AB7EA'],
      [/(^|\.)(dailymotion\.com|dai\.ly)$/, 'dailymotion', 'Dailymotion', '#00AAFF'],
      [/(^|\.)streamable\.com$/, 'streamable', 'Streamable', '#0F90FA'],
      [/(^|\.)(kwai\.com|kwai-video\.com|s\.kw\.ai)$/, 'kwai', 'Kwai', '#FF5000'],
      [/(^|\.)twitch\.tv$/, 'twitch', 'Twitch', '#9146FF'],
      [/(^|\.)(t\.me|telegram\.me)$/, 'telegram', 'Telegram', '#26A5E4'],
      [/(^|\.)(flickr\.com|flic\.kr)$/, 'flickr', 'Flickr', '#FF0084'],
      [/(^|\.)500px\.com$/, '500px', '500px', '#0099E5'],
      [/(^|\.)behance\.net$/, 'behance', 'Behance', '#1769FF'],
      [/(^|\.)(deviantart\.com|fav\.me)$/, 'deviantart', 'DeviantArt', '#00E59B'],
      [/(^|\.)artstation\.com$/, 'artstation', 'ArtStation', '#13AFF0'],
    ];
    for (const [re, id, name, color, noWm] of rules) {
      if (re.test(host)) {
        return { id, name, color, domain: host, noWatermark: noWm };
      }
    }
    return { id: 'webpage', name: host || 'Página Web', color: '#6366F1', domain: host };
  } catch {
    return null;
  }
}
