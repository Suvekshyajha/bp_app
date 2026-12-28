export function safeGet(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function safeSet(key: string, value: string): boolean {
  try {
    window.localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

export function safeRemove(key: string): boolean {
  try {
    window.localStorage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}

// What this browser keeps for one user: every key that ends in their id
export function removeKeysOf(userId: string): void {
  try {
    for (const key of Object.keys(window.localStorage)) {
      if (key.endsWith("." + userId)) window.localStorage.removeItem(key);
    }
  } catch {
    // no storage in this browser: nothing is kept
  }
}

export function safeGetJson<T>(key: string): T | null {
  const value = safeGet(key);
  if (value === null) return null;
  try {
    return JSON.parse(value) as T;
  } catch {
    return null;
  }
}

export function safeSetJson(key: string, value: unknown): boolean {
  try {
    return safeSet(key, JSON.stringify(value));
  } catch {
    return false;
  }
}
