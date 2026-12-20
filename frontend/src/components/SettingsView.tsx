import { useEffect, useState } from 'react';
import {
  CheckCircle2,
  KeyRound,
  Loader2,
  LogOut,
  Moon,
  RefreshCw,
  Send,
  Server,
  Smartphone,
  Sun,
  Trash2,
  Upload,
  XCircle,
} from 'lucide-react';
import {
  checkHealth,
  deleteCookies,
  fetchCookiesSummary,
  fetchPlatforms,
  fetchTelegramStatus,
  logoutTelegram,
  sendTelegramCode,
  uploadCookies,
  verifyTelegramCode,
} from '../lib/api';
import { AppSettings, CookiesSummary, HealthResponse, PlatformInfo, TelegramStatus } from '../types';
import { PlatformBadge } from './PlatformBadge';

interface SettingsViewProps {
  settings: AppSettings;
  onUpdate: (patch: Partial<AppSettings>) => void;
  onConnectionStatus: (online: boolean) => void;
  onCookiesChanged?: (domains: string[]) => void;
  onTelegramChanged?: (authorized: boolean) => void;
}

export function SettingsView({
  settings,
  onUpdate,
  onConnectionStatus,
  onCookiesChanged,
  onTelegramChanged,
}: SettingsViewProps) {
  const [urlDraft, setUrlDraft] = useState(settings.apiBaseUrl);
  const [testing, setTesting] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [platforms, setPlatforms] = useState<PlatformInfo[]>([]);
  const [cookiesSummary, setCookiesSummary] = useState<CookiesSummary | null>(null);
  const [cookieText, setCookieText] = useState('');
  const [cookieMerge, setCookieMerge] = useState(true);
  const [cookieBusy, setCookieBusy] = useState(false);
  const [cookieMsg, setCookieMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const [tgStatus, setTgStatus] = useState<TelegramStatus | null>(null);
  const [tgApiId, setTgApiId] = useState('');
  const [tgApiHash, setTgApiHash] = useState('');
  const [tgPhone, setTgPhone] = useState('');
  const [tgCode, setTgCode] = useState('');
  const [tgPassword, setTgPassword] = useState('');
  const [tgStep, setTgStep] = useState<'form' | 'code' | '2fa'>('form');
  const [tgBusy, setTgBusy] = useState(false);
  const [tgMsg, setTgMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const runHealthCheck = async (targetUrl: string) => {
    setTesting(true);
    setHealthError(null);
    try {
      const res = await checkHealth(targetUrl);
      setHealth(res);
      onConnectionStatus(true);
      onCookiesChanged?.(res.cookies_domains || []);
      onTelegramChanged?.(Boolean(res.telegram_authorized));
      try {
        const [list, ck, tg] = await Promise.all([
          fetchPlatforms(targetUrl),
          fetchCookiesSummary(targetUrl),
          fetchTelegramStatus(targetUrl),
        ]);
        setPlatforms(list);
        setCookiesSummary(ck);
        setTgStatus(tg);
      } catch {
        // optional
      }
    } catch (err) {
      setHealth(null);
      setHealthError(err instanceof Error ? err.message : 'Servidor inacessível');
      onConnectionStatus(false);
    } finally {
      setTesting(false);
    }
  };

  const handleSaveCookiesText = async (raw: string) => {
    if (!raw.trim()) return;
    setCookieBusy(true);
    setCookieMsg(null);
    try {
      const summary = await uploadCookies(settings.apiBaseUrl, raw, cookieMerge);
      setCookiesSummary(summary);
      onCookiesChanged?.(summary.domains);
      setCookieText('');
      setCookieMsg({
        ok: true,
        text: `${summary.cookie_count} cookies salvos (${summary.domains.length} domínios).`,
      });
    } catch (err) {
      setCookieMsg({
        ok: false,
        text: err instanceof Error ? err.message : 'Erro ao salvar cookies.',
      });
    } finally {
      setCookieBusy(false);
    }
  };

  const handleClearCookies = async () => {
    setCookieBusy(true);
    setCookieMsg(null);
    try {
      const summary = await deleteCookies(settings.apiBaseUrl);
      setCookiesSummary(summary);
      onCookiesChanged?.([]);
      setCookieMsg({ ok: true, text: 'Cookies removidos do servidor.' });
    } catch (err) {
      setCookieMsg({
        ok: false,
        text: err instanceof Error ? err.message : 'Erro ao remover cookies.',
      });
    } finally {
      setCookieBusy(false);
    }
  };

  const handleTgSendCode = async () => {
    const apiIdNum = Number(tgApiId.trim());
    if (!apiIdNum || !tgApiHash.trim() || !tgPhone.trim()) {
      setTgMsg({ ok: false, text: 'Preencha API ID, API Hash e Telefone com DDI.' });
      return;
    }
    setTgBusy(true);
    setTgMsg(null);
    try {
      const res = await sendTelegramCode(settings.apiBaseUrl, {
        api_id: apiIdNum,
        api_hash: tgApiHash.trim(),
        phone: tgPhone.trim(),
      });
      if (res.status === 'already_authorized') {
        const st = await fetchTelegramStatus(settings.apiBaseUrl);
        setTgStatus(st);
        onTelegramChanged?.(true);
        setTgMsg({ ok: true, text: 'Conta do Telegram já conectada!' });
      } else {
        setTgStep('code');
        setTgMsg({ ok: true, text: 'Código enviado! Confira a mensagem no seu aplicativo do Telegram.' });
      }
    } catch (err) {
      setTgMsg({ ok: false, text: err instanceof Error ? err.message : 'Erro ao enviar código.' });
    } finally {
      setTgBusy(false);
    }
  };

  const handleTgVerify = async () => {
    setTgBusy(true);
    setTgMsg(null);
    try {
      const res = await verifyTelegramCode(settings.apiBaseUrl, {
        code: tgCode.trim(),
        password: tgPassword.trim() || undefined,
      });
      if (res.status === '2fa_required') {
        setTgStep('2fa');
        setTgMsg({ ok: true, text: 'Sua conta tem verificação em duas etapas. Digite a senha.' });
      } else {
        const st = await fetchTelegramStatus(settings.apiBaseUrl);
        setTgStatus(st);
        onTelegramChanged?.(true);
        setTgStep('form');
        setTgCode('');
        setTgPassword('');
        setTgMsg({ ok: true, text: 'Telegram conectado com sucesso!' });
      }
    } catch (err) {
      setTgMsg({ ok: false, text: err instanceof Error ? err.message : 'Código ou senha inválidos.' });
    } finally {
      setTgBusy(false);
    }
  };

  const handleTgLogout = async () => {
    setTgBusy(true);
    setTgMsg(null);
    try {
      const st = await logoutTelegram(settings.apiBaseUrl);
      setTgStatus(st);
      onTelegramChanged?.(false);
      setTgStep('form');
      setTgMsg({ ok: true, text: 'Sessão do Telegram desconectada.' });
    } catch (err) {
      setTgMsg({ ok: false, text: err instanceof Error ? err.message : 'Erro ao desconectar.' });
    } finally {
      setTgBusy(false);
    }
  };

  useEffect(() => {
    runHealthCheck(settings.apiBaseUrl);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSaveUrl = () => {
    const cleaned = urlDraft.trim().replace(/\/+$/, '');
    setUrlDraft(cleaned);
    onUpdate({ apiBaseUrl: cleaned });
    runHealthCheck(cleaned);
  };

  const primaryPlatforms = platforms.filter((p) => p.category === 'primary');
  const extraPlatforms = platforms.filter((p) => p.category === 'extra');
  const futurePlatforms = platforms.filter((p) => p.category === 'future');

  return (
    <div className="animate-fade-in space-y-4 pb-8">
      {/* Backend connection */}
      <section className="rounded-3xl p-4 sm:p-5 glass-panel space-y-4">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center">
            <Server className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-sm font-bold">Servidor de Extração (Backend Python)</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              No PC deixe vazio (proxy local). No celular APK, informe o IP da rede ou URL na nuvem.
            </p>
          </div>
        </div>

        <div className="flex gap-2">
          <input
            type="text"
            value={urlDraft}
            onChange={(e) => setUrlDraft(e.target.value)}
            placeholder="Ex: http://192.168.1.15:8000 (vazio = local)"
            className="flex-1 px-3.5 py-2.5 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-xs sm:text-sm font-mono outline-none focus:ring-2 focus:ring-indigo-500/40"
          />
          <button
            type="button"
            disabled={testing}
            onClick={handleSaveUrl}
            className="px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold flex items-center gap-1.5 disabled:opacity-60 shrink-0 transition-colors"
          >
            {testing ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
            Testar
          </button>
        </div>

        {health && (
          <div className="rounded-2xl p-3 bg-emerald-500/10 border border-emerald-500/25 text-xs space-y-1.5">
            <div className="flex items-center gap-1.5 font-semibold text-emerald-700 dark:text-emerald-300">
              <CheckCircle2 className="w-4 h-4" />
              Conectado! Motor yt-dlp {health.ytdlp_version}
            </div>
            <p className="text-slate-600 dark:text-slate-300">
              FFmpeg:{' '}
              <strong className={health.ffmpeg_available ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'}>
                {health.ffmpeg_available
                  ? 'Instalado (Full HD/4K e MP3 ativos)'
                  : 'Não encontrado (usando formatos progressivos diretos)'}
              </strong>
            </p>
            {health.local_ips.length > 0 && (
              <div className="flex items-center gap-1.5 flex-wrap pt-1 text-slate-600 dark:text-slate-300">
                <Smartphone className="w-3.5 h-3.5 text-indigo-500" />
                <span>IPs para usar no APK (mesmo Wi-Fi):</span>
                {health.local_ips.map((ip) => (
                  <code
                    key={ip}
                    className="px-1.5 py-0.5 rounded bg-black/5 dark:bg-white/10 font-mono text-[11px]"
                  >
                    http://{ip}:8000
                  </code>
                ))}
              </div>
            )}
          </div>
        )}

        {healthError && (
          <div className="rounded-2xl p-3 bg-rose-500/10 border border-rose-500/25 text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2">
            <XCircle className="w-4 h-4 shrink-0" />
            <span>Não foi possível conectar: {healthError}</span>
          </div>
        )}
      </section>

      {/* Cookies / Authentication */}
      <section className="rounded-3xl p-4 sm:p-5 glass-panel space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-amber-500/15 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0">
              <KeyRound className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-sm font-bold">Autenticação &amp; Cookies (cookies.txt)</h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Salvos no servidor Python — vale automaticamente para o PC e para o APK no celular.
              </p>
            </div>
          </div>

          {cookiesSummary?.has_cookies && (
            <button
              type="button"
              disabled={cookieBusy}
              onClick={handleClearCookies}
              className="px-2.5 py-1.5 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 text-rose-600 dark:text-rose-400 text-xs font-semibold flex items-center gap-1 shrink-0 transition-colors"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Limpar
            </button>
          )}
        </div>

        {cookiesSummary?.has_cookies ? (
          <div className="rounded-2xl p-3 bg-emerald-500/10 border border-emerald-500/25 text-xs space-y-2">
            <p className="font-semibold text-emerald-700 dark:text-emerald-300">
              {cookiesSummary.cookie_count} cookies ativos em {cookiesSummary.domains.length}{' '}
              {cookiesSummary.domains.length === 1 ? 'domínio' : 'domínios'}:
            </p>
            <div className="flex flex-wrap gap-1.5">
              {cookiesSummary.domains.slice(0, 18).map((dom) => (
                <span
                  key={dom}
                  className="px-2 py-0.5 rounded-full bg-black/5 dark:bg-white/10 font-mono text-[11px]"
                >
                  {dom}
                </span>
              ))}
              {cookiesSummary.domains.length > 18 && (
                <span className="px-2 py-0.5 text-[11px] text-slate-500">
                  +{cookiesSummary.domains.length - 18} outros
                </span>
              )}
            </div>
          </div>
        ) : (
          <div className="rounded-2xl p-3 bg-slate-100 dark:bg-surface-900/60 border border-slate-200/80 dark:border-white/5 text-xs text-slate-600 dark:text-slate-300">
            Nenhum cookie configurado. Links públicos funcionam normalmente; para conteúdos privados ou com login (Instagram, Facebook, Vimeo, Tumblr), exporte o{' '}
            <code className="font-mono">cookies.txt</code> do navegador (ex.: extensão{' '}
            <strong>Get cookies.txt LOCALLY</strong>) e envie abaixo.
          </div>
        )}

        <div className="space-y-2.5">
          <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={cookieMerge}
              onChange={(e) => setCookieMerge(e.target.checked)}
              className="w-3.5 h-3.5 accent-indigo-600 rounded"
            />
            Mesclar com cookies já salvos (adiciona novos e atualiza existentes)
          </label>

          <label className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold cursor-pointer transition-colors">
            <Upload className="w-3.5 h-3.5" />
            Selecionar arquivo cookies.txt
            <input
              type="file"
              accept=".txt,text/plain"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                const reader = new FileReader();
                reader.onload = () => {
                  handleSaveCookiesText(String(reader.result || ''));
                };
                reader.readAsText(file);
                e.target.value = '';
              }}
            />
          </label>

          <div className="space-y-1.5">
            <textarea
              rows={3}
              value={cookieText}
              onChange={(e) => setCookieText(e.target.value)}
              placeholder="Ou cole aqui o conteúdo do seu cookies.txt (formato Netscape)..."
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-[11px] font-mono outline-none focus:ring-2 focus:ring-indigo-500/40"
            />
            {cookieText.trim() && (
              <button
                type="button"
                disabled={cookieBusy}
                onClick={() => handleSaveCookiesText(cookieText)}
                className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold disabled:opacity-60 transition-colors"
              >
                {cookieBusy ? 'Salvando...' : 'Salvar cookies colados'}
              </button>
            )}
          </div>
        </div>

        {cookieMsg && (
          <p
            className={`text-xs font-medium ${
              cookieMsg.ok
                ? 'text-emerald-600 dark:text-emerald-400'
                : 'text-rose-600 dark:text-rose-400'
            }`}
          >
            {cookieMsg.text}
          </p>
        )}
      </section>

      {/* Telegram MTProto */}
      <section className="rounded-3xl p-4 sm:p-5 glass-panel space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-sky-500/15 text-sky-600 dark:text-sky-400 flex items-center justify-center shrink-0">
              <Send className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-sm font-bold">Telegram (Canais Privados &amp; Bloqueados)</h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Conexão oficial MTProto para baixar galerias completas, canais privados (<code className="font-mono">t.me/c/...</code>) e bloqueados na web.
              </p>
            </div>
          </div>

          {tgStatus?.authorized && (
            <button
              type="button"
              disabled={tgBusy}
              onClick={handleTgLogout}
              className="px-2.5 py-1.5 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 text-rose-600 dark:text-rose-400 text-xs font-semibold flex items-center gap-1 shrink-0 transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" />
              Sair
            </button>
          )}
        </div>

        {tgStatus?.authorized ? (
          <div className="rounded-2xl p-3 bg-emerald-500/10 border border-emerald-500/25 text-xs space-y-1">
            <p className="font-semibold text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5">
              <CheckCircle2 className="w-4 h-4" />
              Conectado como {tgStatus.user?.first_name || 'Usuário'}{' '}
              {tgStatus.user?.username ? `(@${tgStatus.user.username})` : ''}
            </p>
            <p className="text-slate-600 dark:text-slate-300">
              Links do Telegram agora usam sua sessão MTProto automaticamente (com suporte a álbuns inteiros).
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            <p className="text-xs text-slate-600 dark:text-slate-300">
              Obtenha gratuitamente seu <code className="font-mono">API ID</code> e{' '}
              <code className="font-mono">API Hash</code> em{' '}
              <a
                href="https://my.telegram.org/apps"
                target="_blank"
                rel="noreferrer"
                className="text-sky-500 hover:underline font-medium"
              >
                my.telegram.org/apps
              </a>
              .
            </p>

            {tgStep === 'form' && (
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <input
                  type="text"
                  value={tgApiId}
                  onChange={(e) => setTgApiId(e.target.value)}
                  placeholder="API ID (números)"
                  className="px-3 py-2 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-xs font-mono outline-none"
                />
                <input
                  type="text"
                  value={tgApiHash}
                  onChange={(e) => setTgApiHash(e.target.value)}
                  placeholder="API Hash"
                  className="px-3 py-2 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-xs font-mono outline-none"
                />
                <input
                  type="text"
                  value={tgPhone}
                  onChange={(e) => setTgPhone(e.target.value)}
                  placeholder="Telefone (+5511999999999)"
                  className="px-3 py-2 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-xs font-mono outline-none"
                />
                <button
                  type="button"
                  disabled={tgBusy}
                  onClick={handleTgSendCode}
                  className="sm:col-span-3 px-4 py-2.5 rounded-xl bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold disabled:opacity-60 transition-colors"
                >
                  {tgBusy ? 'Enviando código...' : 'Enviar código de verificação'}
                </button>
              </div>
            )}

            {(tgStep === 'code' || tgStep === '2fa') && (
              <div className="space-y-2">
                {tgStep === 'code' && (
                  <input
                    type="text"
                    value={tgCode}
                    onChange={(e) => setTgCode(e.target.value)}
                    placeholder="Código recebido no Telegram (ex: 12345)"
                    className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-xs font-mono outline-none"
                  />
                )}
                {tgStep === '2fa' && (
                  <input
                    type="password"
                    value={tgPassword}
                    onChange={(e) => setTgPassword(e.target.value)}
                    placeholder="Senha da verificação em duas etapas (2FA)"
                    className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-xs outline-none"
                  />
                )}
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={tgBusy}
                    onClick={handleTgVerify}
                    className="px-4 py-2 rounded-xl bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold disabled:opacity-60 transition-colors"
                  >
                    {tgBusy ? 'Verificando...' : 'Confirmar login'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setTgStep('form')}
                    className="px-3 py-2 rounded-xl bg-slate-200/70 dark:bg-white/5 text-xs font-semibold"
                  >
                    Voltar
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {tgMsg && (
          <p
            className={`text-xs font-medium ${
              tgMsg.ok ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'
            }`}
          >
            {tgMsg.text}
          </p>
        )}
      </section>

      {/* Preferences */}
      <section className="rounded-3xl p-4 sm:p-5 glass-panel space-y-4">
        <h2 className="text-sm font-bold">Preferências de Download &amp; Interface</h2>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="space-y-1.5">
            <span className="text-xs font-semibold text-slate-600 dark:text-slate-300">
              Qualidade padrão
            </span>
            <select
              value={settings.defaultQuality}
              onChange={(e) =>
                onUpdate({ defaultQuality: e.target.value as AppSettings['defaultQuality'] })
              }
              className="w-full px-3 py-2.5 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-sm outline-none"
            >
              <option value="best">Maior disponível (Recomendado)</option>
              <option value="1080">Até 1080p (Full HD)</option>
              <option value="720">Até 720p (HD / mais leve)</option>
            </select>
          </label>

          <label className="space-y-1.5">
            <span className="text-xs font-semibold text-slate-600 dark:text-slate-300">
              Downloads em lote
            </span>
            <select
              value={settings.batchPreference}
              onChange={(e) =>
                onUpdate({ batchPreference: e.target.value as AppSettings['batchPreference'] })
              }
              className="w-full px-3 py-2.5 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-sm outline-none"
            >
              <option value="ask">Mostrar ambas opções (Individuais / ZIP)</option>
              <option value="zip">Somente pacote ZIP</option>
              <option value="individual">Somente arquivos individuais</option>
            </select>
          </label>

          <label className="space-y-1.5">
            <span className="text-xs font-semibold text-slate-600 dark:text-slate-300">
              Filtro mínimo em páginas web
            </span>
            <select
              value={settings.minWebImageSize}
              onChange={(e) => onUpdate({ minWebImageSize: Number(e.target.value) })}
              className="w-full px-3 py-2.5 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10 text-sm outline-none"
            >
              <option value={0}>Mostrar todas as imagens</option>
              <option value={200}>Ignorar ícones menores que 200px</option>
              <option value={400}>Ignorar imagens menores que 400px</option>
              <option value={800}>Somente alta resolução (800px+)</option>
            </select>
          </label>

          <div className="space-y-1.5">
            <span className="text-xs font-semibold text-slate-600 dark:text-slate-300 block">
              Tema do aplicativo
            </span>
            <div className="grid grid-cols-2 gap-1.5 p-1 rounded-xl bg-slate-100 dark:bg-surface-900 border border-slate-200 dark:border-white/10">
              <button
                type="button"
                onClick={() => onUpdate({ theme: 'dark' })}
                className={`py-1.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all ${
                  settings.theme === 'dark'
                    ? 'bg-indigo-600 text-white shadow'
                    : 'text-slate-500'
                }`}
              >
                <Moon className="w-3.5 h-3.5" />
                Escuro
              </button>
              <button
                type="button"
                onClick={() => onUpdate({ theme: 'light' })}
                className={`py-1.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all ${
                  settings.theme === 'light'
                    ? 'bg-white text-slate-900 shadow'
                    : 'text-slate-500'
                }`}
              >
                <Sun className="w-3.5 h-3.5" />
                Claro
              </button>
            </div>
          </div>
        </div>

        <label className="flex items-center justify-between gap-3 pt-2 border-t border-slate-200/70 dark:border-white/10 cursor-pointer">
          <div>
            <p className="text-xs font-semibold">Detectar links na área de transferência</p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Sugere colagem rápida ao abrir ou voltar para o app.
            </p>
          </div>
          <input
            type="checkbox"
            checked={settings.autoCheckClipboard}
            onChange={(e) => onUpdate({ autoCheckClipboard: e.target.checked })}
            className="w-4 h-4 accent-indigo-600 rounded"
          />
        </label>
      </section>

      {/* Supported platforms */}
      {platforms.length > 0 && (
        <section className="rounded-3xl p-4 sm:p-5 glass-panel space-y-4">
          <h2 className="text-sm font-bold">Plataformas Suportadas</h2>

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

          <div className="space-y-2">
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

          <div className="space-y-2">
            <p className="text-[11px] uppercase tracking-wider font-semibold text-slate-500 dark:text-slate-400">
              Planejadas (Fotografia &amp; Arte)
            </p>
            <div className="flex flex-wrap gap-2 opacity-75">
              {futurePlatforms.map((p) => (
                <PlatformBadge
                  key={p.id}
                  id={p.id}
                  name={`${p.name} (em breve)`}
                  color={p.color}
                  domain={p.domain}
                  faviconUrl={p.favicon_url}
                  compact
                />
              ))}
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
