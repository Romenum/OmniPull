import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ClipboardPaste,
  Globe,
  KeyRound,
  Link2,
  Loader2,
  Lock,
  Search,
  Sparkles,
  X,
} from 'lucide-react';
import { App as CapApp } from '@capacitor/app';
import { StatusBar, Style } from '@capacitor/status-bar';
import { Capacitor } from '@capacitor/core';

import {
  checkHealth,
  createJobId,
  downloadBatchZipBlob,
  downloadSingleBlob,
  extractFirstUrl,
  extractMedia,
  fetchJobProgress,
  fetchPlatforms,
  isDomainAuthenticated,
  localDetectPlatformHint,
} from './lib/api';
import { readClipboardUrl, saveBlobFile } from './lib/native';
import { loadHistory, loadSettings, saveHistory, saveSettings } from './lib/storage';
import {
  AppSettings,
  DownloadRequestPayload,
  ExtractResult,
  HistoryEntry,
  JobProgress,
  MediaQuality,
  PlatformInfo,
} from './types';
import { Header } from './components/Header';
import { BottomNav, TabKey } from './components/BottomNav';
import { ClipboardBanner } from './components/ClipboardBanner';
import { PlatformBadge } from './components/PlatformBadge';
import { SingleMediaView } from './components/SingleMediaView';
import { BatchMediaView } from './components/BatchMediaView';
import { HistoryView } from './components/HistoryView';
import { SettingsView } from './components/SettingsView';

interface ToastState {
  type: 'success' | 'error' | 'info';
  message: string;
}

export function App() {
  const [settings, setSettings] = useState<AppSettings>(() => loadSettings());
  const [history, setHistory] = useState<HistoryEntry[]>(() => loadHistory());
  const [tab, setTab] = useState<TabKey>('home');

  const [urlInput, setUrlInput] = useState('');
  const [forceCrawl, setForceCrawl] = useState(false);
  const [deepCrawl, setDeepCrawl] = useState(false);
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [downloadProgressText, setDownloadProgressText] = useState<string | null>(null);
  const [jobProgress, setJobProgress] = useState<JobProgress | null>(null);
  const progressTimer = useRef<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ExtractResult | null>(null);
  const [serverOnline, setServerOnline] = useState<boolean | null>(null);
  const [cookieDomains, setCookieDomains] = useState<string[]>([]);
  const [telegramAuthorized, setTelegramAuthorized] = useState(false);
  const [platforms, setPlatforms] = useState<PlatformInfo[]>([]);

  const [clipboardUrl, setClipboardUrl] = useState<string | null>(null);
  const [dismissedClipboardUrl, setDismissedClipboardUrl] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastState | null>(null);
  const toastTimer = useRef<number | null>(null);

  const showToast = useCallback((type: ToastState['type'], message: string) => {
    setToast({ type, message });
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 4200);
  }, []);

  // Theme sync
  useEffect(() => {
    const root = document.documentElement;
    if (settings.theme === 'dark') {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
    if (Capacitor.isNativePlatform()) {
      StatusBar.setStyle({
        style: settings.theme === 'dark' ? Style.Dark : Style.Light,
      }).catch(() => {});
      StatusBar.setBackgroundColor({
        color: settings.theme === 'dark' ? '#0b0f19' : '#f8fafc',
      }).catch(() => {});
    }
  }, [settings.theme]);

  const updateSettings = useCallback((patch: Partial<AppSettings>) => {
    setSettings((prev) => {
      const next = { ...prev, ...patch };
      saveSettings(next);
      return next;
    });
  }, []);

  const addHistory = useCallback((entry: HistoryEntry) => {
    setHistory((prev) => {
      const next = [entry, ...prev].slice(0, 100);
      saveHistory(next);
      return next;
    });
  }, []);

  // Initial server health check & platforms load
  useEffect(() => {
    checkHealth(settings.apiBaseUrl)
      .then((res) => {
        setServerOnline(true);
        setCookieDomains(res.cookies_domains || []);
        setTelegramAuthorized(Boolean(res.telegram_authorized));
        fetchPlatforms(settings.apiBaseUrl)
          .then(setPlatforms)
          .catch(() => {});
      })
      .catch(() => setServerOnline(false));
  }, [settings.apiBaseUrl]);

  const performExtract = useCallback(
    async (rawUrl: string, crawlOverride?: boolean) => {
      const cleaned = extractFirstUrl(rawUrl) || rawUrl.trim();
      if (!cleaned) {
        setError('Cole um link válido de rede social ou página da internet.');
        return;
      }
      setTab('home');
      setUrlInput(cleaned);
      setClipboardUrl(null);
      setError(null);
      setResult(null);
      setLoading(true);
      try {
        const data = await extractMedia(
          settings.apiBaseUrl,
          cleaned,
          crawlOverride ?? forceCrawl,
          deepCrawl,
        );
        setResult(data);
        setServerOnline(true);
        if (data.no_watermark) {
          showToast('success', 'TikTok detectado — versão sem marca d’água pronta!');
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Erro ao analisar o link.';
        setError(msg);
      } finally {
        setLoading(false);
      }
    },
    [settings.apiBaseUrl, forceCrawl, deepCrawl, showToast],
  );

  // Clipboard detection on mount & focus/resume
  const checkClipboard = useCallback(async () => {
    if (!settings.autoCheckClipboard) return;
    const found = await readClipboardUrl();
    if (
      found &&
      found !== dismissedClipboardUrl &&
      found !== urlInput.trim()
    ) {
      setClipboardUrl(found);
    }
  }, [settings.autoCheckClipboard, dismissedClipboardUrl, urlInput]);

  useEffect(() => {
    checkClipboard();
    const onFocus = () => {
      checkClipboard();
    };
    window.addEventListener('focus', onFocus);

    let capListener: { remove: () => Promise<void> } | null = null;
    if (Capacitor.isNativePlatform()) {
      CapApp.addListener('appStateChange', ({ isActive }) => {
        if (isActive) checkClipboard();
      }).then((handle) => {
        capListener = handle;
      });
    }

    return () => {
      window.removeEventListener('focus', onFocus);
      capListener?.remove().catch(() => {});
    };
  }, [checkClipboard]);

  // Android Share Sheet intent handler (dispatched by MainActivity.java or URL query ?url=)
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const sharedQuery = params.get('url') || params.get('text');
    if (sharedQuery) {
      const extracted = extractFirstUrl(sharedQuery);
      if (extracted) {
        performExtract(extracted);
        window.history.replaceState({}, '', window.location.pathname);
      }
    }

    const onSharedIntent = (event: Event) => {
      const custom = event as CustomEvent<{ text?: string }>;
      const sharedUrl = extractFirstUrl(custom.detail?.text || '');
      if (sharedUrl) {
        performExtract(sharedUrl);
      }
    };

    const onCapturedMedia = (event: Event) => {
      try {
        const custom = event as CustomEvent<{ json?: string }>;
        const parsed = JSON.parse(custom.detail?.json || '{}') as {
          url?: string;
          title?: string;
          items?: Array<{
            url: string;
            type: 'video' | 'image';
            width?: number;
            height?: number;
            title?: string;
          }>;
        };
        const rawItems = parsed.items || [];
        if (rawItems.length === 0) {
          showToast('info', 'Nenhuma mídia encontrada na página capturada.');
          return;
        }
        const capturedUrl = parsed.url || urlInput;
        const hint = localDetectPlatformHint(capturedUrl);
        const siteDomain = hint?.domain || 'web';
        const converted: ExtractResult = {
          url: capturedUrl,
          platform: {
            id: hint?.id || 'webpage',
            name: hint?.name || 'Página Web',
            category: 'web',
            color: hint?.color || '#6366F1',
            domain: siteDomain,
            favicon_url: siteDomain !== 'web' ? `https://www.google.com/s2/favicons?domain=${siteDomain}&sz=64` : null,
            icon: hint?.id || 'globe',
            supports_audio: false,
            supports_gallery: true,
            no_watermark_note: false,
            status: 'active',
            description: 'Capturado via WebView do App',
          },
          mode: 'webpage',
          engine: 'webview',
          title: parsed.title || 'Captura WebView',
          author: null,
          site_name: hint?.name || siteDomain,
          thumbnail: rawItems[0]?.url || null,
          description: 'Mídias capturadas diretamente no navegador interno do app.',
          no_watermark: false,
          ffmpeg_available: false,
          items: rawItems.map((it, idx) => {
            const isVid = it.type === 'video';
            const extMatch = it.url.toLowerCase().match(/\.(mp4|webm|mov|jpg|jpeg|png|webp|gif)(?:\?|$)/);
            const ext = extMatch ? (extMatch[1] === 'jpeg' ? 'jpg' : extMatch[1]) : (isVid ? 'mp4' : 'jpg');
            const w = it.width && it.width > 0 ? it.width : null;
            const h = it.height && it.height > 0 ? it.height : null;
            const dim = w && h ? `${w}×${h}` : ext.toUpperCase();
            return {
              id: `wv_${idx + 1}`,
              type: isVid ? 'video' : (ext === 'gif' ? 'gif' : 'image'),
              title: it.title || `${parsed.title || 'Mídia'} #${idx + 1}`,
              thumbnail: isVid ? null : it.url,
              source_url: capturedUrl,
              duration: null,
              duration_label: null,
              width: w,
              height: h,
              engine: 'direct',
              watermarked: false,
              suggested_filename: `${siteDomain.replace(/[^a-z0-9]/gi, '_')}_${String(idx + 1).padStart(2, '0')}.${ext}`,
              qualities: [
                {
                  id: `wv_q_${idx + 1}`,
                  kind: isVid ? 'video' : 'image',
                  label: `${dim} (${ext.toUpperCase()})`,
                  short_label: dim,
                  format_id: 'direct',
                  ext,
                  width: w,
                  height: h,
                  filesize: null,
                  filesize_label: null,
                  note: `WebView • ${ext.toUpperCase()}`,
                  direct_url: it.url,
                  recommended: true,
                  watermarked: false,
                  needs_ffmpeg: false,
                },
              ],
            };
          }),
        };
        setError(null);
        setResult(converted);
        setTab('home');
        showToast('success', `${converted.items.length} mídias capturadas via WebView!`);
      } catch {
        showToast('error', 'Falha ao ler as mídias capturadas do WebView.');
      }
    };

    window.addEventListener('omnipull:shared-url', onSharedIntent);
    window.addEventListener('omnipull:captured-media', onCapturedMedia);
    return () => {
      window.removeEventListener('omnipull:shared-url', onSharedIntent);
      window.removeEventListener('omnipull:captured-media', onCapturedMedia);
    };
  }, [performExtract, showToast, urlInput]);

  const detectedHint = useMemo(() => localDetectPlatformHint(urlInput), [urlInput]);

  const handlePasteButton = async () => {
    const found = await readClipboardUrl();
    if (found) {
      performExtract(found);
    } else {
      showToast('info', 'Nenhum link encontrado na área de transferência.');
    }
  };

  const stopProgressPolling = useCallback(() => {
    if (progressTimer.current) {
      window.clearInterval(progressTimer.current);
      progressTimer.current = null;
    }
    setJobProgress(null);
  }, []);

  const startProgressPolling = useCallback(
    (jobId: string, initialMessage: string) => {
      stopProgressPolling();
      setDownloadProgressText(initialMessage);
      setJobProgress({
        job_id: jobId,
        phase: 'starting',
        percent: 0,
        downloaded_bytes: 0,
        total_bytes: null,
        speed_bps: null,
        current_item: 1,
        total_items: 1,
        message: initialMessage,
      });
      progressTimer.current = window.setInterval(() => {
        fetchJobProgress(settings.apiBaseUrl, jobId)
          .then((jp) => {
            setJobProgress(jp);
            if (jp.message) setDownloadProgressText(jp.message);
          })
          .catch(() => {});
      }, 450);
    },
    [settings.apiBaseUrl, stopProgressPolling],
  );

  useEffect(() => stopProgressPolling, [stopProgressPolling]);

  const handleDownloadSingle = async (
    payload: DownloadRequestPayload,
    quality: MediaQuality,
  ) => {
    if (!result) return;
    const jobId = createJobId();
    setDownloading(true);
    startProgressPolling(jobId, `Baixando ${quality.short_label}...`);
    try {
      const { blob, filename } = await downloadSingleBlob(settings.apiBaseUrl, {
        ...payload,
        job_id: jobId,
      });
      const savedPath = await saveBlobFile(blob, filename);
      addHistory({
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        url: result.url,
        title: payload.title || result.title,
        filename,
        thumbnail: result.thumbnail,
        platform: result.platform,
        kind: quality.kind === 'audio' ? 'audio' : result.items[0]?.type || 'video',
        qualityLabel: quality.short_label,
        itemCount: 1,
        createdAt: new Date().toISOString(),
        author: result.author,
      });
      showToast('success', `Salvo em ${savedPath}`);
    } catch (err) {
      showToast('error', err instanceof Error ? err.message : 'Falha ao baixar.');
    } finally {
      stopProgressPolling();
      setDownloading(false);
      setDownloadProgressText(null);
    }
  };

  const handleDownloadZip = async (items: DownloadRequestPayload[]) => {
    if (!result || items.length === 0) return;
    const jobId = createJobId();
    setDownloading(true);
    startProgressPolling(jobId, `Preparando ${items.length} arquivos para ZIP...`);
    try {
      const { blob, filename } = await downloadBatchZipBlob(settings.apiBaseUrl, {
        items,
        platform_id: result.platform.id,
        author: result.author,
        site_name: result.site_name,
        title: result.title,
        job_id: jobId,
      });
      const savedPath = await saveBlobFile(blob, filename);
      addHistory({
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        url: result.url,
        title: result.title,
        filename,
        thumbnail: result.thumbnail,
        platform: result.platform,
        kind: 'zip',
        qualityLabel: 'ZIP',
        itemCount: items.length,
        createdAt: new Date().toISOString(),
        author: result.author,
      });
      showToast('success', `ZIP salvo em ${savedPath}`);
    } catch (err) {
      showToast('error', err instanceof Error ? err.message : 'Falha ao gerar ZIP.');
    } finally {
      stopProgressPolling();
      setDownloading(false);
      setDownloadProgressText(null);
    }
  };

  const handleDownloadIndividuals = async (items: DownloadRequestPayload[]) => {
    if (!result || items.length === 0) return;
    setDownloading(true);
    let okCount = 0;
    try {
      for (let i = 0; i < items.length; i += 1) {
        const jobId = createJobId();
        startProgressPolling(jobId, `Baixando ${i + 1} de ${items.length}...`);
        try {
          const { blob, filename } = await downloadSingleBlob(settings.apiBaseUrl, {
            ...items[i],
            job_id: jobId,
          });
          await saveBlobFile(blob, filename);
          okCount += 1;
        } catch (err) {
          console.warn('Falha item lote:', err);
        } finally {
          stopProgressPolling();
        }
      }
      if (okCount > 0) {
        addHistory({
          id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
          url: result.url,
          title: result.title,
          filename: `${okCount} arquivos individuais`,
          thumbnail: result.thumbnail,
          platform: result.platform,
          kind: result.items[0]?.type || 'image',
          qualityLabel: `${okCount} itens`,
          itemCount: okCount,
          createdAt: new Date().toISOString(),
          author: result.author,
        });
        showToast('success', `${okCount} de ${items.length} arquivos salvos!`);
      } else {
        showToast('error', 'Não foi possível baixar os arquivos selecionados.');
      }
    } finally {
      stopProgressPolling();
      setDownloading(false);
      setDownloadProgressText(null);
    }
  };

  const primaryPlatforms = useMemo(
    () => platforms.filter((p) => p.category === 'primary'),
    [platforms],
  );
  const extraPlatforms = useMemo(
    () => platforms.filter((p) => p.category === 'extra'),
    [platforms],
  );
  const nichePlatforms = useMemo(
    () => platforms.filter((p) => p.category === 'future'),
    [platforms],
  );

  return (
    <div className="min-h-screen flex flex-col bg-gradient-to-b from-slate-100 via-slate-50 to-slate-100 dark:from-surface-950 dark:via-surface-900 dark:to-surface-950">
      <Header
        theme={settings.theme}
        onToggleTheme={() =>
          updateSettings({ theme: settings.theme === 'dark' ? 'light' : 'dark' })
        }
        serverOnline={serverOnline}
        onOpenSettings={() => setTab('settings')}
      />

      <main className="flex-1 w-full max-w-4xl mx-auto px-4 pt-5 pb-24 space-y-5">
        {tab === 'home' && (
          <>
            {/* Clipboard quick-paste suggestion */}
            {clipboardUrl && !loading && (
              <ClipboardBanner
                url={clipboardUrl}
                onPasteAndFetch={(u) => performExtract(u)}
                onDismiss={() => {
                  setDismissedClipboardUrl(clipboardUrl);
                  setClipboardUrl(null);
                }}
              />
            )}

            {/* Hero URL input card */}
            <section className="rounded-3xl p-4 sm:p-6 glass-panel shadow-xl shadow-black/5 dark:shadow-black/30 space-y-4">
              {!result && (
                <div className="space-y-1">
                  <h2 className="text-xl sm:text-2xl font-extrabold tracking-tight">
                    Cole um link e baixe na{' '}
                    <span className="text-transparent bg-clip-text bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500">
                      maior qualidade
                    </span>
                  </h2>
                  <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">
                    Redes sociais (incluindo TikTok sem marca d&apos;água) ou rastreio completo de fotos e vídeos de qualquer site.
                  </p>
                </div>
              )}

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  performExtract(urlInput);
                }}
                className="space-y-3"
              >
                <div className="relative flex items-center gap-2 p-1.5 rounded-2xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 focus-within:ring-2 focus-within:ring-indigo-500/40 focus-within:border-indigo-500/50 transition-all">
                  <div className="pl-2.5 text-slate-400 shrink-0">
                    <Link2 className="w-5 h-5" />
                  </div>
                  <input
                    type="text"
                    value={urlInput}
                    onChange={(e) => {
                      setUrlInput(e.target.value);
                      if (error) setError(null);
                    }}
                    placeholder="https://www.instagram.com/reel/... ou qualquer página"
                    autoCapitalize="none"
                    autoCorrect="off"
                    className="flex-1 min-w-0 py-2.5 bg-transparent text-sm outline-none placeholder:text-slate-400 dark:placeholder:text-slate-500"
                  />
                  {urlInput ? (
                    <button
                      type="button"
                      onClick={() => {
                        setUrlInput('');
                        setResult(null);
                        setError(null);
                      }}
                      aria-label="Limpar link"
                      className="p-2 rounded-xl text-slate-400 hover:text-slate-700 dark:hover:text-white transition-colors"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={handlePasteButton}
                      className="px-2.5 py-1.5 rounded-xl bg-white dark:bg-surface-800 border border-slate-200 dark:border-white/10 text-xs font-semibold flex items-center gap-1 hover:border-indigo-400/60 transition-colors shrink-0"
                    >
                      <ClipboardPaste className="w-3.5 h-3.5 text-indigo-500" />
                      Colar
                    </button>
                  )}

                  <button
                    type="submit"
                    disabled={loading || !urlInput.trim()}
                    className="px-4 py-2.5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 hover:brightness-110 disabled:opacity-50 text-white text-xs sm:text-sm font-semibold flex items-center gap-1.5 shadow-lg shadow-indigo-500/20 shrink-0 transition-all"
                  >
                    {loading ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Search className="w-4 h-4" />
                    )}
                    <span className="hidden sm:inline">Buscar</span>
                  </button>
                </div>

                {/* Live detected source badge + mode toggle */}
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="min-h-[26px] flex items-center gap-2 flex-wrap">
                    {detectedHint ? (
                      <>
                        <PlatformBadge
                          id={detectedHint.id}
                          name={detectedHint.name}
                          color={detectedHint.color}
                          domain={detectedHint.domain}
                          noWatermark={detectedHint.noWatermark}
                          compact
                        />
                        {detectedHint.id !== 'webpage' && (
                          (detectedHint.id === 'telegram' ? telegramAuthorized : isDomainAuthenticated(detectedHint.domain, cookieDomains)) ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30">
                              <KeyRound className="w-2.5 h-2.5" />
                              {detectedHint.id === 'telegram' ? 'Telegram conectado' : 'Cookies ativos'}
                            </span>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setTab('settings')}
                              title="Clique para configurar autenticação nos Ajustes"
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-amber-500/10 hover:bg-amber-500/20 text-amber-700 dark:text-amber-300 border border-amber-500/25 transition-colors"
                            >
                              <Lock className="w-2.5 h-2.5" />
                              {detectedHint.id === 'telegram' ? 'Sem login Telegram' : 'Sem cookies'}
                            </button>
                          )
                        )}
                      </>
                    ) : (
                      <span className="text-[11px] text-slate-400 flex items-center gap-1">
                        <Sparkles className="w-3 h-3" />
                        Detecção automática de fonte e favicon
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-3 flex-wrap">
                    <label className="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-500 dark:text-slate-400 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={forceCrawl}
                        onChange={(e) => setForceCrawl(e.target.checked)}
                        className="w-3.5 h-3.5 accent-indigo-600 rounded"
                      />
                      <Globe className="w-3.5 h-3.5" />
                      Rastrear página inteira
                    </label>
                    <label
                      className="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-500 dark:text-slate-400 cursor-pointer select-none"
                      title="Segue os links das miniaturas para buscar imagens em tamanho original"
                    >
                      <input
                        type="checkbox"
                        checked={deepCrawl}
                        onChange={(e) => setDeepCrawl(e.target.checked)}
                        className="w-3.5 h-3.5 accent-indigo-600 rounded"
                      />
                      Seguir links das miniaturas
                    </label>
                  </div>
                </div>
              </form>
            </section>

            {/* Error state */}
            {error && (
              <div className="animate-fade-in rounded-2xl p-4 bg-rose-500/10 border border-rose-500/25 flex items-start gap-3 text-sm text-rose-700 dark:text-rose-300">
                <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
                <div className="space-y-2 flex-1">
                  <div>
                    <p className="font-semibold">Não foi possível buscar este link</p>
                    <p className="text-xs opacity-90 mt-0.5">{error}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {/(login|autentica|cookies|401|403)/i.test(error) && (
                      <button
                        type="button"
                        onClick={() => setTab('settings')}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 text-amber-800 dark:text-amber-200 text-xs font-semibold transition-colors"
                      >
                        <KeyRound className="w-3.5 h-3.5" />
                        Configurar cookies nos Ajustes
                      </button>
                    )}
                    {/(403|anti-bot|cloudflare|behance|deviantart|vsco|500px)/i.test(error) && urlInput.trim() && (
                      <button
                        type="button"
                        onClick={() => {
                          const target = extractFirstUrl(urlInput) || urlInput.trim();
                          const bridge = (window as unknown as {
                            OmniPullNative?: { openCaptureWebView?: (u: string) => void };
                          }).OmniPullNative;
                          if (bridge?.openCaptureWebView) {
                            bridge.openCaptureWebView(target);
                          } else {
                            showToast('info', 'Captura via WebView nativa funciona no APK Android.');
                            window.open(target, '_blank', 'noreferrer');
                          }
                        }}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-500/20 hover:bg-indigo-500/30 text-indigo-800 dark:text-indigo-200 text-xs font-semibold transition-colors"
                      >
                        <Globe className="w-3.5 h-3.5" />
                        Capturar via WebView do App
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Loading skeleton */}
            {loading && (
              <div className="animate-fade-in rounded-3xl p-8 glass-panel flex flex-col items-center justify-center gap-3 text-center">
                <div className="w-12 h-12 rounded-2xl bg-indigo-500/15 flex items-center justify-center">
                  <Loader2 className="w-6 h-6 text-indigo-500 animate-spin" />
                </div>
                <div>
                  <p className="text-sm font-semibold">
                    {detectedHint
                      ? `Analisando mídia em ${detectedHint.name}...`
                      : 'Buscando mídias na maior qualidade...'}
                  </p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Verificando resoluções disponíveis e removendo marcas d&apos;água quando possível.
                  </p>
                </div>
              </div>
            )}

            {/* Result view */}
            {!loading && result && (
              result.items.length === 1 && result.mode === 'social' ? (
                <SingleMediaView
                  result={result}
                  item={result.items[0]}
                  apiBaseUrl={settings.apiBaseUrl}
                  defaultQuality={settings.defaultQuality}
                  isDownloading={downloading}
                  onDownload={handleDownloadSingle}
                />
              ) : (
                <BatchMediaView
                  result={result}
                  apiBaseUrl={settings.apiBaseUrl}
                  minImageSizeDefault={settings.minWebImageSize}
                  batchPreference={settings.batchPreference}
                  isDownloading={downloading}
                  onDownloadZip={handleDownloadZip}
                  onDownloadIndividuals={handleDownloadIndividuals}
                />
              )
            )}

            {/* Supported sources overview when idle */}
            {!loading && !result && platforms.length > 0 && (
              <section className="rounded-3xl p-4 sm:p-5 glass-panel space-y-4">
                <h3 className="text-sm font-bold">Compatível com</h3>

                {primaryPlatforms.length > 0 && (
                  <div className="space-y-2">
                    <p className="text-[11px] uppercase tracking-wider font-semibold text-slate-500 dark:text-slate-400">
                      Principais
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {primaryPlatforms.map((p) => (
                        <PlatformBadge
                          key={p.id}
                          id={p.id}
                          name={p.name}
                          color={p.color}
                          domain={p.domain}
                          faviconUrl={p.favicon_url}
                          compact
                        />
                      ))}
                    </div>
                  </div>
                )}

                {extraPlatforms.length > 0 && (
                  <div className="space-y-2 pt-3 border-t border-slate-200/70 dark:border-white/10">
                    <p className="text-[11px] uppercase tracking-wider font-semibold text-slate-500 dark:text-slate-400">
                      Extras incluídas
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {extraPlatforms.map((p) => (
                        <PlatformBadge
                          key={p.id}
                          id={p.id}
                          name={p.name}
                          color={p.color}
                          domain={p.domain}
                          faviconUrl={p.favicon_url}
                          compact
                        />
                      ))}
                    </div>
                  </div>
                )}

                {nichePlatforms.length > 0 && (
                  <div className="space-y-2 pt-3 border-t border-slate-200/70 dark:border-white/10">
                    <p className="text-[11px] uppercase tracking-wider font-semibold text-slate-500 dark:text-slate-400">
                      Fotografia &amp; Arte
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {nichePlatforms.map((p) => (
                        <PlatformBadge
                          key={p.id}
                          id={p.id}
                          name={p.name}
                          color={p.color}
                          domain={p.domain}
                          faviconUrl={p.favicon_url}
                          compact
                        />
                      ))}
                    </div>
                  </div>
                )}
              </section>
            )}
          </>
        )}

        {tab === 'history' && (
          <HistoryView
            entries={history}
            apiBaseUrl={settings.apiBaseUrl}
            onReFetch={(u) => performExtract(u)}
            onRemove={(id) => {
              setHistory((prev) => {
                const next = prev.filter((item) => item.id !== id);
                saveHistory(next);
                return next;
              });
            }}
            onClearAll={() => {
              setHistory([]);
              saveHistory([]);
              showToast('info', 'Histórico limpo.');
            }}
          />
        )}

        {tab === 'settings' && (
          <SettingsView
            settings={settings}
            onUpdate={updateSettings}
            onConnectionStatus={setServerOnline}
            onCookiesChanged={setCookieDomains}
            onTelegramChanged={setTelegramAuthorized}
          />
        )}
      </main>

      {/* Download progress card */}
      {downloadProgressText && (
        <div className="fixed top-20 left-1/2 -translate-x-1/2 z-40 w-[calc(100%-2rem)] max-w-sm rounded-2xl p-3.5 bg-slate-900/95 dark:bg-surface-800/95 text-white border border-indigo-500/40 shadow-2xl backdrop-blur-xl animate-fade-in space-y-2">
          <div className="flex items-center justify-between gap-2 text-xs font-semibold">
            <div className="flex items-center gap-2 min-w-0">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-400 shrink-0" />
              <span className="truncate">{jobProgress?.message || downloadProgressText}</span>
            </div>
            <span className="text-indigo-300 font-mono tabular-nums shrink-0">
              {Math.round(jobProgress?.percent ?? 0)}%
            </span>
          </div>

          <div className="h-2 w-full rounded-full bg-white/10 overflow-hidden">
            <div
              className="h-full rounded-full bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500 transition-all duration-300"
              style={{ width: `${Math.max(2, Math.min(100, jobProgress?.percent ?? 0))}%` }}
            />
          </div>

          {jobProgress && (jobProgress.downloaded_bytes > 0 || (jobProgress.speed_bps ?? 0) > 0) && (
            <div className="flex items-center justify-between text-[10px] font-mono text-slate-300 tabular-nums">
              <span>
                {(jobProgress.downloaded_bytes / (1024 * 1024)).toFixed(1)} MB
                {jobProgress.total_bytes
                  ? ` / ${(jobProgress.total_bytes / (1024 * 1024)).toFixed(1)} MB`
                  : ''}
              </span>
              <span>
                {jobProgress.speed_bps && jobProgress.speed_bps > 0
                  ? `${(jobProgress.speed_bps / (1024 * 1024)).toFixed(2)} MB/s`
                  : jobProgress.phase === 'zipping'
                    ? 'Compactando...'
                    : jobProgress.phase === 'merging'
                      ? 'Mesclando...'
                      : ''}
              </span>
            </div>
          )}
        </div>
      )}

      {/* Toast notification */}
      {toast && (
        <div className="fixed bottom-20 left-1/2 -translate-x-1/2 z-50 w-[calc(100%-2rem)] max-w-sm animate-slide-up">
          <div
            className={`px-4 py-3 rounded-2xl shadow-2xl border text-xs font-semibold flex items-center gap-2.5 backdrop-blur-xl ${
              toast.type === 'success'
                ? 'bg-emerald-600/95 text-white border-emerald-400/40'
                : toast.type === 'error'
                  ? 'bg-rose-600/95 text-white border-rose-400/40'
                  : 'bg-slate-800/95 text-white border-white/15'
            }`}
          >
            {toast.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            ) : toast.type === 'error' ? (
              <AlertCircle className="w-4 h-4 shrink-0" />
            ) : (
              <Sparkles className="w-4 h-4 shrink-0" />
            )}
            <span className="truncate">{toast.message}</span>
          </div>
        </div>
      )}

      <BottomNav active={tab} onChange={setTab} historyCount={history.length} />
    </div>
  );
}

export default App;
