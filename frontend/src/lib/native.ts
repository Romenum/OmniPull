import { Capacitor } from '@capacitor/core';
import { Clipboard } from '@capacitor/clipboard';
import { Directory, Filesystem } from '@capacitor/filesystem';
import { extractFirstUrl } from './api';

export function isNativeAndroid(): boolean {
  return Capacitor.isNativePlatform() && Capacitor.getPlatform() === 'android';
}

export async function readClipboardUrl(): Promise<string | null> {
  try {
    if (Capacitor.isNativePlatform()) {
      const { value } = await Clipboard.read();
      return extractFirstUrl(value || '');
    }
    if (navigator.clipboard && typeof navigator.clipboard.readText === 'function') {
      const text = await navigator.clipboard.readText();
      return extractFirstUrl(text || '');
    }
  } catch {
    // Permission denied or document not focused
  }
  return null;
}

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => {
      const result = String(reader.result || '');
      const base64 = result.includes(',') ? result.split(',')[1] : result;
      resolve(base64);
    };
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

export async function saveBlobFile(blob: Blob, filename: string): Promise<string> {
  const safeName = filename.replace(/[<>:"/\\|?*]+/g, '_');

  if (Capacitor.isNativePlatform()) {
    try {
      const base64Data = await blobToBase64(blob);
      // Save inside Documents/OmniPull (reliable across Android 10–15 scoped storage)
      const path = `OmniPull/${safeName}`;
      await Filesystem.writeFile({
        path,
        data: base64Data,
        directory: Directory.Documents,
        recursive: true,
      });
      return `Documentos/OmniPull/${safeName}`;
    } catch (err) {
      // Fallback to browser trigger if native write fails
      console.warn('Filesystem write failed, using fallback:', err);
    }
  }

  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = safeName;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
  return `Downloads/${safeName}`;
}
