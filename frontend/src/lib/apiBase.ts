/// <reference types="vite/client" />
// Resolves the API base URL for browser and Tauri desktop builds.
// Priority: runtime setting (localStorage, set from the in-app Server Connection panel)
//   -> VITE_API_BASE_URL (build time) -> default.
// Browser/dev uses '/api' via the Vite proxy. A packaged desktop build has no default:
// it asks which server to use on first launch, so a remote laptop never silently
// talks to its own localhost.
const isTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
const STORAGE_KEY = 'ghostpaper.apiBase';

function readOverride(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY)?.trim() || null;
  } catch {
    return null;
  }
}

const override = readOverride();
const fromEnv = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || null;

export const IS_DESKTOP = isTauri;
export const SERVER_SOURCE: 'runtime' | 'build' | 'default' = override ? 'runtime' : fromEnv ? 'build' : 'default';
export const NEEDS_SERVER_SETUP = isTauri && import.meta.env.PROD && !override && !fromEnv;
export const API_ROOT = (override || fromEnv || (isTauri && import.meta.env.PROD ? 'http://127.0.0.1:8000/api' : '/api')).replace(
  /\/+$/,
  '',
);

/** Accepts "192.168.1.20", "192.168.1.20:8200", "http://host:port" or a full ".../api" URL. */
export function normalizeServerInput(input: string, defaultPort = 8000): string {
  let v = input.trim();
  if (!v) throw new Error('Enter a server address.');
  if (!/^https?:\/\//i.test(v)) v = `http://${v}`;
  const url = new URL(v);
  if (!url.port && url.protocol === 'http:') url.port = String(defaultPort);
  let path = url.pathname.replace(/\/+$/, '');
  if (!path.endsWith('/api')) path = `${path}/api`;
  return `${url.protocol}//${url.host}${path}`;
}

export function saveServerOverride(apiBase: string | null) {
  try {
    if (apiBase) window.localStorage.setItem(STORAGE_KEY, apiBase);
    else window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}

export interface ServerProbe {
  ok: boolean;
  mode: 'central' | 'online-centre' | 'offline-centre';
  label: string;
  detail?: string;
}

/** Probes a server: /health must answer; /node/status (centre nodes only) identifies the mode. */
export async function probeServer(apiBase: string, timeoutMs = 5000): Promise<ServerProbe> {
  const ctl = new AbortController();
  const t = window.setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const h = await fetch(`${apiBase}/health`, { signal: ctl.signal });
    if (!h.ok && h.status !== 503) throw new Error(`Health check returned ${h.status}`);
    try {
      const n = await fetch(`${apiBase}/node/status`, { signal: ctl.signal });
      if (n.ok) {
        const s = await n.json();
        const code = s?.centre?.code ?? '?';
        if (s.mode === 'offline-centre') {
          return {
            ok: true,
            mode: 'offline-centre',
            label: `Offline centre ${code}`,
            detail: s.paper_unlocked ? `Paper unlocked · session ${s.exam_status}` : 'Paper locked (awaiting capsule)',
          };
        }
        if (s.mode === 'online-centre') {
          return {
            ok: true,
            mode: 'online-centre',
            label: `Online centre ${code}`,
            detail: s.upstream_reachable ? 'Central server reachable' : 'Central server UNREACHABLE',
          };
        }
      }
    } catch {
      // not a centre node
    }
    return { ok: true, mode: 'central', label: 'Central server' };
  } catch (e) {
    const msg = e instanceof Error ? (e.name === 'AbortError' ? 'timed out' : e.message) : 'unreachable';
    return { ok: false, mode: 'central', label: 'Unreachable', detail: msg };
  } finally {
    window.clearTimeout(t);
  }
}
