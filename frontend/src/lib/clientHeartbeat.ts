// Reports which machine a signed-in client runs on to the central Operations Monitor.
// Sends only a random per-install client id, hostname (desktop), app kind and current route.
import { useEffect } from 'react';
import { API_ROOT, IS_DESKTOP } from './apiBase';
import { getStoredAccessToken } from '../api/authClient';

const CLIENT_ID_KEY = 'vayron.clientId';

function clientId(): string {
  try {
    let id = localStorage.getItem(CLIENT_ID_KEY);
    if (!id) {
      id = (crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`).replace(/[^a-zA-Z0-9-]/g, '').slice(0, 36);
      localStorage.setItem(CLIENT_ID_KEY, id);
    }
    return id;
  } catch {
    return 'ephemeral-client';
  }
}

let hostnamePromise: Promise<string | null> | null = null;
function hostname(): Promise<string | null> {
  if (!IS_DESKTOP) return Promise.resolve(null);
  hostnamePromise ??= import('@tauri-apps/api/core')
    .then(({ invoke }) => invoke<string>('client_hostname'))
    .catch(() => null);
  return hostnamePromise;
}

export function useClientHeartbeat(active: boolean) {
  useEffect(() => {
    if (!active) return;
    let stopped = false;
    const beat = async () => {
      const token = getStoredAccessToken();
      if (!token || stopped) return;
      try {
        await fetch(`${API_ROOT}/auth/heartbeat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
          body: JSON.stringify({
            client_id: clientId(),
            hostname: await hostname(),
            app: IS_DESKTOP ? 'desktop' : 'web',
            app_version: '2.0.0',
            route: window.location.pathname.slice(0, 120),
          }),
        });
      } catch {
        // offline: monitor will show this client as LAST KNOWN
      }
    };
    void beat();
    const id = window.setInterval(() => void beat(), 20000);
    return () => {
      stopped = true;
      window.clearInterval(id);
    };
  }, [active]);
}
