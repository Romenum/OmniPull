import { Download, Moon, Sun, Wifi, WifiOff } from 'lucide-react';
import { ThemeMode } from '../types';

interface HeaderProps {
  theme: ThemeMode;
  onToggleTheme: () => void;
  serverOnline: boolean | null;
  onOpenSettings: () => void;
}

export function Header({
  theme,
  onToggleTheme,
  serverOnline,
  onOpenSettings,
}: HeaderProps) {
  return (
    <header className="sticky top-0 z-30 safe-top glass-panel border-b border-x-0 border-t-0">
      <div className="max-w-4xl mx-auto px-4 h-16 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 via-violet-500 to-fuchsia-500 flex items-center justify-center shadow-lg shadow-indigo-500/25">
            <Download className="w-5 h-5 text-white" strokeWidth={2.4} />
          </div>
          <div>
            <h1 className="text-base font-bold tracking-tight leading-none">
              Omni<span className="text-indigo-500 dark:text-indigo-400">Pull</span>
            </h1>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 leading-none">
              Downloader Universal
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onOpenSettings}
            title="Status do servidor de extração"
            className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-full text-xs font-medium transition-colors border ${
              serverOnline === true
                ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/25'
                : serverOnline === false
                  ? 'bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/25'
                  : 'bg-slate-200/70 dark:bg-white/5 text-slate-500 dark:text-slate-400 border-transparent'
            }`}
          >
            {serverOnline === false ? (
              <WifiOff className="w-3.5 h-3.5" />
            ) : (
              <Wifi className="w-3.5 h-3.5" />
            )}
            <span className="hidden sm:inline">
              {serverOnline === true
                ? 'Online'
                : serverOnline === false
                  ? 'Offline'
                  : 'Verificando'}
            </span>
          </button>

          <button
            type="button"
            onClick={onToggleTheme}
            aria-label={theme === 'dark' ? 'Ativar tema claro' : 'Ativar tema escuro'}
            className="w-9 h-9 rounded-xl flex items-center justify-center bg-slate-200/70 hover:bg-slate-300/70 dark:bg-white/5 dark:hover:bg-white/10 text-slate-700 dark:text-slate-200 transition-colors"
          >
            {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
        </div>
      </div>
    </header>
  );
}
