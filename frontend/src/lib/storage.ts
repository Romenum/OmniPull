import { AppSettings, HistoryEntry } from '../types';
import { Capacitor } from '@capacitor/core';

const SETTINGS_KEY = 'omnipull_settings_v1';
const HISTORY_KEY = 'omnipull_history_v1';

export const DEFAULT_SETTINGS: AppSettings = {
  apiBaseUrl: Capacitor.isNativePlatform() ? 'http://192.168.1.100:8000' : '',
  theme: 'dark',
  defaultQuality: 'best',
  batchPreference: 'ask',
  minWebImageSize: 200,
  autoCheckClipboard: true,
};

export function loadSettings(): AppSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return { ...DEFAULT_SETTINGS };
    const parsed = JSON.parse(raw);
    return { ...DEFAULT_SETTINGS, ...parsed };
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

export function saveSettings(settings: AppSettings): void {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch {
    // ignore storage quota errors
  }
}

export function loadHistory(): HistoryEntry[] {
  try {
    const raw = localStorage.getItem(HISTORY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function saveHistory(entries: HistoryEntry[]): void {
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(entries.slice(0, 100)));
  } catch {
    // ignore storage quota errors
  }
}
