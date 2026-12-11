import { useCallback, useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api } from '../api/client';
import type { LiveState, OperationsMonitor } from '../types/operations';
import { Button } from '@/components/ui/button';

const REFRESH_MS = 10000;

function ago(iso: string | null | undefined): string {
  if (!iso) return '—';
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return new Date(iso).toLocaleString();
}

function StateBadge({ state }: { state: LiveState }) {
  const map: Record<LiveState, [string, string]> = {
    LIVE: ['LIVE', 'border-foreground bg-foreground text-background'],
    LAST_KNOWN: ['LAST KNOWN', 'border-border text-muted-foreground'],
    NEVER_CONNECTED: ['NEVER CONNECTED', 'border-dashed border-border text-muted-foreground'],
  };
  const [label, cls] = map[state];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 font-mono text-[10px] tracking-wider ${cls}`}>
      {state === 'LIVE' && <span className="h-1.5 w-1.5 rounded-full bg-background" />}
      {label}
    </span>
  );
}

function Card({ title, children, right }: { title: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <section className="gp-card overflow-hidden">
      <div className="flex items-center justify-between border-b border-border px-4 py-2.5">
        <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-foreground">{title}</h3>
        {right}
      </div>
      <div className="overflow-x-auto">{children}</div>
    </section>
  );
}

const th = 'px-3 py-2 text-left font-medium text-muted-foreground';
const td = 'px-3 py-2 align-top';

function fmtCounts(c: Record<string, number>): string {
  const e = Object.entries(c);
  return e.length ? e.map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`).join(' · ') : '—';
}

export function OperationsMonitorPage() {
  const [data, setData] = useState<OperationsMonitor | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [lastOk, setLastOk] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await api.operationsMonitor());
      setError(null);
      setLastOk(new Date().toISOString());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Monitor unavailable.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const id = window.setInterval(() => void load(), REFRESH_MS);
    return () => window.clearInterval(id);
  }, [load]);

  const liveClients = data?.devices.filter((d) => d.status === 'LIVE').length ?? 0;
  const liveNodes = data?.centre_nodes.filter((n) => n.status === 'LIVE').length ?? 0;
  const activeStudents =
    data?.devices.filter((d) => d.status === 'LIVE' && d.role === 'STUDENT' && d.exam?.submission_status === 'in_progress').length ?? 0;
  const openIncidents = data?.incidents.filter((i) => i.status !== 'resolved').length ?? 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-foreground">Operations Monitor</h1>
          <p className="text-xs text-muted-foreground">
            LIVE = contact within {data?.live_window_seconds ?? 45}s (clients) / {data?.node_live_window_seconds ?? 90}s
            (centre nodes). Everything else is LAST KNOWN. Auto-refresh every {REFRESH_MS / 1000}s.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <span>Updated {ago(lastOk)}</span>
          <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
            <RefreshCw className={`mr-1 h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-border bg-muted px-4 py-2 text-xs text-foreground">
          Monitor refresh failed: {error}. Showing data from {ago(lastOk)} — not live.
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          ['Live clients', liveClients],
          ['Live centre nodes', `${liveNodes} / ${data?.centre_nodes.length ?? 0}`],
          ['Students writing now', activeStudents],
          ['Open incidents', openIncidents],
        ].map(([k, v]) => (
          <div key={k as string} className="gp-card px-4 py-3">
            <div className="text-[11px] uppercase tracking-[0.12em] text-muted-foreground">{k}</div>
            <div className="mt-1 font-mono text-2xl font-semibold text-foreground">{v}</div>
          </div>
        ))}
      </div>

      <Card title={`Connected clients (${data?.devices.length ?? 0})`}>
        <table className="w-full text-xs">
          <thead className="border-b border-border">
            <tr>
              <th className={th}>Status</th>
              <th className={th}>Device</th>
              <th className={th}>User / role</th>
              <th className={th}>Centre</th>
              <th className={th}>Exam / session</th>
              <th className={th}>Last seen</th>
            </tr>
          </thead>
          <tbody>
            {data?.devices.map((d) => (
              <tr key={`${d.device_id}-${d.user.username}`} className="border-b border-border/60 last:border-0">
                <td className={td}><StateBadge state={d.status} /></td>
                <td className={td}>
                  <div className="font-medium text-foreground">{d.hostname ?? 'unknown host'}</div>
                  <div className="font-mono text-[10px] text-muted-foreground">
                    {d.device_id.slice(0, 13)} · {d.app}{d.ip ? ` · ${d.ip}` : ''}
                  </div>
                </td>
                <td className={td}>
                  <div className="text-foreground">{d.user.username}</div>
                  <div className="font-mono text-[10px] text-muted-foreground">{d.role}</div>
                </td>
                <td className={td}>
                  {d.centre_code ?? '—'}
                  {d.via_centre_relay && (
                    <div className="text-[10px] text-muted-foreground">via online relay {d.via_centre_relay}</div>
                  )}
                </td>
                <td className={td}>
                  {d.exam ? (
                    <>
                      <div className="text-foreground">{d.exam.exam_code} · {d.exam.session_code}</div>
                      <div className="text-[10px] text-muted-foreground">
                        session {d.exam.session_status} · {d.exam.submission_status.replace(/_/g, ' ')} · seat {d.exam.seat}
                      </div>
                    </>
                  ) : (
                    <span className="text-muted-foreground">{d.route ?? '—'}</span>
                  )}
                </td>
                <td className={td}>{ago(d.last_seen_at)}</td>
              </tr>
            ))}
            {data && !data.devices.length && (
              <tr><td className={td} colSpan={6}><span className="text-muted-foreground">No signed-in clients in the last 12 hours.</span></td></tr>
            )}
          </tbody>
        </table>
      </Card>

      <Card title={`Centre nodes (${data?.centre_nodes.length ?? 0})`}>
        <table className="w-full text-xs">
          <thead className="border-b border-border">
            <tr>
              <th className={th}>Status</th>
              <th className={th}>Node</th>
              <th className={th}>Centre</th>
              <th className={th}>Last contact</th>
              <th className={th}>Last exam-record sync (last known)</th>
            </tr>
          </thead>
          <tbody>
            {data?.centre_nodes.map((n) => (
              <tr key={n.device_id} className="border-b border-border/60 last:border-0">
                <td className={td}><StateBadge state={n.status} /></td>
                <td className={td}>
                  <div className="font-medium text-foreground">{n.device_code}</div>
                  <div className="font-mono text-[10px] text-muted-foreground">
                    {n.hostname} · {n.registration_status} · {n.health_status}
                  </div>
                </td>
                <td className={td}>{n.centre_code ?? '—'}{n.centre_mode ? ` (${n.centre_mode})` : ''}</td>
                <td className={td}>
                  <div>heartbeat {ago(n.last_heartbeat_at)}</div>
                  <div className="text-[10px] text-muted-foreground">sync {ago(n.last_sync_at)}</div>
                </td>
                <td className={td}>
                  {n.last_exam_sync ? (
                    <>
                      <div className="text-foreground">
                        {n.last_exam_sync.accepted ?? 0} accepted · {n.last_exam_sync.duplicate ?? 0} duplicate ·{' '}
                        <span className={n.last_exam_sync.rejected ? 'font-semibold underline' : ''}>
                          {n.last_exam_sync.rejected ?? 0} rejected
                        </span>
                      </div>
                      <div className="text-[10px] text-muted-foreground">
                        {ago(n.last_exam_sync.at)}
                        {n.last_exam_sync.pending_before != null ? ` · ${n.last_exam_sync.pending_before} pending before sync` : ''}
                        {n.last_exam_sync.rejected_reasons && Object.keys(n.last_exam_sync.rejected_reasons).length
                          ? ` · reasons: ${fmtCounts(n.last_exam_sync.rejected_reasons)}`
                          : ''}
                      </div>
                    </>
                  ) : (
                    <span className="text-muted-foreground">No exam records synced yet</span>
                  )}
                  {n.status !== 'LIVE' && (
                    <div className="mt-1 text-[10px] text-muted-foreground">
                      Disconnected or idle: local activity since last contact is unknown until it syncs.
                    </div>
                  )}
                </td>
              </tr>
            ))}
            {data && !data.centre_nodes.length && (
              <tr><td className={td} colSpan={5}><span className="text-muted-foreground">No enrolled centre nodes.</span></td></tr>
            )}
          </tbody>
        </table>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Examinations">
          <table className="w-full text-xs">
            <thead className="border-b border-border">
              <tr><th className={th}>Exam</th><th className={th}>Release</th><th className={th}>Sessions</th><th className={th}>Candidates</th></tr>
            </thead>
            <tbody>
              {data?.exams.map((e) => (
                <tr key={e.exam_code} className="border-b border-border/60 last:border-0">
                  <td className={td}><div className="text-foreground">{e.exam_code}</div><div className="text-[10px] text-muted-foreground">{e.title}</div></td>
                  <td className={td}>{e.release_status}</td>
                  <td className={td}>{fmtCounts(e.sessions)}</td>
                  <td className={td}>{fmtCounts(e.candidates)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {data && data.live_sessions.length > 0 && (
            <div className="border-t border-border px-4 py-2 text-xs">
              <div className="mb-1 font-semibold uppercase tracking-[0.12em] text-muted-foreground">Live / paused sessions</div>
              {data.live_sessions.map((s) => (
                <div key={s.session_code} className="flex justify-between gap-2 py-0.5">
                  <span>{s.session_code} · {s.centre_code} · {s.room} · <b>{s.status}</b></span>
                  <span className="text-muted-foreground">{fmtCounts(s.candidates)}</span>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card title="Logins">
          {data && data.failed_logins.length > 0 && (
            <div className="border-b border-border px-4 py-2 text-xs">
              <div className="mb-1 font-semibold uppercase tracking-[0.12em] text-muted-foreground">Failed attempts (15 min)</div>
              {data.failed_logins.map((f) => (
                <div key={f.identifier} className={`flex justify-between ${f.flagged ? 'font-semibold text-foreground' : ''}`}>
                  <span>{f.identifier}{f.flagged ? ' — REPEATED FAILURES' : ''}</span>
                  <span>{f.attempts_15m} · {ago(f.last_at)}</span>
                </div>
              ))}
            </div>
          )}
          <div className="max-h-72 overflow-y-auto">
            <table className="w-full text-xs">
              <tbody>
                {data?.logins.map((l, i) => (
                  <tr key={i} className="border-b border-border/60 last:border-0">
                    <td className={`${td} whitespace-nowrap text-muted-foreground`}>{ago(l.at)}</td>
                    <td className={td}>{l.action.replace('user_', '').replace(/_/g, ' ')}</td>
                    <td className={td}>{l.username}</td>
                    <td className={`${td} font-mono text-[10px]`}>{l.role}</td>
                    <td className={td}>{l.centre_code ?? '—'}</td>
                    <td className={`${td} font-mono text-[10px] text-muted-foreground`}>{l.ip ?? ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Lockdown & security incidents">
          <div className="max-h-80 overflow-y-auto">
            <table className="w-full text-xs">
              <tbody>
                {data?.incidents.map((i) => (
                  <tr key={i.code} className="border-b border-border/60 last:border-0">
                    <td className={`${td} whitespace-nowrap text-muted-foreground`}>{ago(i.at)}</td>
                    <td className={`${td} font-mono text-[10px] uppercase`}>{i.severity}</td>
                    <td className={td}>
                      {i.title}
                      {i.offline_origin && <span className="ml-1 rounded border border-border px-1 text-[9px] text-muted-foreground">OFFLINE · SYNCED</span>}
                    </td>
                    <td className={td}>{i.centre_code}</td>
                    <td className={`${td} text-muted-foreground`}>{i.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card title="Event timeline">
          <ol className="max-h-80 overflow-y-auto px-4 py-2 text-xs">
            {data?.timeline.map((t, i) => (
              <li key={i} className="flex gap-3 border-b border-border/40 py-1.5 last:border-0">
                <span className="w-16 shrink-0 text-muted-foreground">{ago(t.at)}</span>
                <span className="flex-1 text-foreground">
                  {t.summary}
                  {t.source === 'offline_sync' && <span className="ml-1 text-[10px] text-muted-foreground">(offline centre, synced)</span>}
                </span>
                <span className="text-muted-foreground">{t.actor}{t.centre_code ? ` · ${t.centre_code}` : ''}</span>
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </div>
  );
}
