// JSON values in the app's SQLite key-value store, which survives updates of the app.
import Storage from 'expo-sqlite/kv-store';

export function loadJson<T>(key: string, fallback: T): T {
  try {
    const raw = Storage.getItemSync(key);
    return raw === null ? fallback : (JSON.parse(raw) as T);
  } catch {
    return fallback;
  }
}

export function saveJson(key: string, value: unknown): void {
  Storage.setItemSync(key, JSON.stringify(value));
}
