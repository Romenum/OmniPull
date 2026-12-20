import { Clock, Download, Settings } from 'lucide-react';

export type TabKey = 'home' | 'history' | 'settings';

interface BottomNavProps {
  active: TabKey;
  onChange: (tab: TabKey) => void;
  historyCount: number;
}

export function BottomNav({ active, onChange, historyCount }: BottomNavProps) {
  const tabs: Array<{ key: TabKey; label: string; icon: typeof Download }> = [
    { key: 'home', label: 'Baixar', icon: Download },
    { key: 'history', label: 'Histórico', icon: Clock },
    { key: 'settings', label: 'Ajustes', icon: Settings },
  ];

  return (
    <nav className="fixed bottom-0 inset-x-0 z-30 safe-bottom glass-panel border-t border-x-0 border-b-0">
      <div className="max-w-md mx-auto grid grid-cols-3 h-16 px-2">
        {tabs.map(({ key, label, icon: Icon }) => {
          const isActive = active === key;
          return (
            <button
              key={key}
              type="button"
              onClick={() => onChange(key)}
              className={`relative flex flex-col items-center justify-center gap-1 rounded-xl my-1.5 transition-all ${
                isActive
                  ? 'text-indigo-600 dark:text-indigo-400'
                  : 'text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              {isActive && (
                <span className="absolute top-0.5 w-8 h-1 rounded-full bg-indigo-500 dark:bg-indigo-400" />
              )}
              <div className="relative">
                <Icon className="w-5 h-5" strokeWidth={isActive ? 2.4 : 1.9} />
                {key === 'history' && historyCount > 0 && (
                  <span className="absolute -top-1.5 -right-2.5 min-w-[16px] h-4 px-1 rounded-full bg-indigo-500 text-white text-[10px] font-bold flex items-center justify-center">
                    {historyCount > 99 ? '99+' : historyCount}
                  </span>
                )}
              </div>
              <span className="text-[11px] font-semibold">{label}</span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
