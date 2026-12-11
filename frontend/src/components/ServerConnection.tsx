import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Server, Wifi, WifiOff } from 'lucide-react';
import {
  API_ROOT,
  IS_DESKTOP,
  NEEDS_SERVER_SETUP,
  normalizeServerInput,
  probeServer,
  saveServerOverride,
  type ServerProbe,
} from '../lib/apiBase';
import { Button } from '@/components/ui/button';

const PRESETS = [
  { label: 'This computer is the central server', value: '127.0.0.1:8000' },
  { label: 'Central server on LAN (port 8000)', value: '', port: 8000 },
  { label: 'Online centre relay (port 8100)', value: '', port: 8100 },
  { label: 'Offline centre node (port 8200)', value: '', port: 8200 },
];

export function ServerSetupPanel({ onClose, firstRun = false }: { onClose?: () => void; firstRun?: boolean }) {
  const [input, setInput] = useState(firstRun ? '' : API_ROOT);
  const [port, setPort] = useState(8000);
  const [probe, setProbe] = useState<ServerProbe | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function test(): Promise<string | null> {
    setError(null);
    setProbe(null);
    let url: string;
    try {
      url = normalizeServerInput(input, port);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Invalid address.');
      return null;
    }
    setBusy(true);
    const p = await probeServer(url);
    setBusy(false);
    setProbe(p);
    if (!p.ok) {
      setError(`Cannot reach ${url} (${p.detail}). Check the address, that the server is running, and the firewall.`);
      return null;
    }
    return url;
  }

  async function save() {
    const url = await test();
    if (!url) return;
    saveServerOverride(url);
    window.location.reload();
  }

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-background/90 p-4 backdrop-blur-sm">
      <div className="gp-card w-full max-w-lg space-y-4 p-6">
        <div className="flex items-center gap-2">
          <Server className="h-5 w-5" />
          <h2 className="text-lg font-semibold text-foreground">VAYRON server connection</h2>
        </div>
        <p className="text-xs text-muted-foreground">
          {firstRun
            ? 'Choose which VAYRON server this computer uses. Nothing connects until you confirm.'
            : `Currently: ${API_ROOT}`}
        </p>
        <div className="grid gap-1.5">
          {PRESETS.map((p) => (
            <button
              key={p.label}
              type="button"
              className="rounded-md border border-border px-3 py-2 text-left text-xs hover:bg-muted"
              onClick={() => {
                if (p.value) setInput(p.value);
                setPort(p.port ?? 8000);
                if (!p.value && p.port) {
                  const host = input.replace(/^https?:\/\//, '').split(/[:/]/)[0];
                  setInput(host && host !== '127.0.0.1' ? `${host}:${p.port}` : `:${p.port}`);
                }
              }}
            >
              {p.label}
            </button>
          ))}
        </div>
        <input
          className="h-10 w-full rounded-md border border-border bg-background px-3 font-mono text-sm"
          placeholder="e.g. 192.168.1.100:8000"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && void save()}
          autoFocus
        />
        {probe?.ok && (
          <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300">
            Reachable: {probe.label}
            {probe.detail ? ` — ${probe.detail}` : ''}
          </div>
        )}
        {error && <div className="text-xs text-red-600 dark:text-red-400">{error}</div>}
        <div className="flex justify-end gap-2">
          {!firstRun && onClose && (
            <Button variant="ghost" size="sm" onClick={onClose} disabled={busy}>
              Cancel
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={() => void test()} disabled={busy}>
            {busy ? 'Testing…' : 'Test'}
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={busy}>
            Save & connect
          </Button>
        </div>
      </div>
    </div>
  );
}

/** Desktop-only status pill: which server/centre this computer is connected to, with retry. */
export function ServerConnectionBadge() {
  const [probe, setProbe] = useState<ServerProbe | null>(null);
  const [open, setOpen] = useState(false);
  const [checking, setChecking] = useState(false);

  const check = useCallback(async () => {
    setChecking(true);
    setProbe(await probeServer(API_ROOT));
    setChecking(false);
  }, []);

  useEffect(() => {
    if (!IS_DESKTOP || NEEDS_SERVER_SETUP) return;
    void check();
    const id = window.setInterval(() => void check(), 15000);
    return () => window.clearInterval(id);
  }, [check]);

  if (!IS_DESKTOP) return null;
  if (NEEDS_SERVER_SETUP) return <ServerSetupPanel firstRun />;

  const locked = typeof document !== 'undefined' && document.documentElement.classList.contains('gp-exam-locked');
  const host = API_ROOT.replace(/^https?:\/\//, '').replace(/\/api$/, '');

  return (
    <>
      <div
        className={`fixed bottom-2 right-2 z-[60] flex items-center gap-2 rounded-md border px-2 py-1 text-[11px] shadow-sm ${
          probe && !probe.ok
            ? 'border-red-500/40 bg-red-500/10 text-red-700 dark:text-red-300'
            : 'border-border bg-background/95 text-muted-foreground'
        }`}
      >
        {probe && !probe.ok ? <WifiOff className="h-3.5 w-3.5" /> : <Wifi className="h-3.5 w-3.5" />}
        <span>
          {probe ? (probe.ok ? probe.label : 'Server unreachable') : 'Connecting…'} · {host}
          {probe?.detail ? ` · ${probe.detail}` : ''}
        </span>
        <button type="button" title="Retry" onClick={() => void check()} className="rounded p-0.5 hover:bg-muted">
          <RefreshCw className={`h-3 w-3 ${checking ? 'animate-spin' : ''}`} />
        </button>
        {!locked && (
          <button type="button" onClick={() => setOpen(true)} className="rounded px-1 hover:bg-muted">
            Change
          </button>
        )}
      </div>
      {open && <ServerSetupPanel onClose={() => setOpen(false)} />}
    </>
  );
}
