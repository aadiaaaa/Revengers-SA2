import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, OctagonX, RefreshCw, XCircle } from 'lucide-react';
import { centreApi, type CentreReadiness, type CentreReadinessSession } from '../../api/authClient';
import { ConfirmActionDialog } from '../../components/ConfirmActionDialog';
import { Button } from '@/components/ui/button';
import { StatusBadge, mapStatusVariant } from '@/components/ui/status-badge';

const CHECK_LABELS: Record<string, string> = {
  invigilator_assigned: 'Invigilator assigned',
  candidates_assigned: 'Candidates assigned',
  paper_assigned: 'Paper assigned',
  paper_authorized: 'Paper authorized / released',
  centre_not_quarantined: 'Centre not quarantined',
  devices_registered: 'Workstations registered',
};

export function CentreReadinessView() {
  const [data, setData] = useState<CentreReadiness | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [lockTarget, setLockTarget] = useState<CentreReadinessSession | null>(null);
  const [lockReason, setLockReason] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await centreApi.getReadiness());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load readiness.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-foreground">Examination Readiness</h2>
          <p className="text-xs text-muted-foreground">
            {data ? `${data.registered_devices} registered workstation(s)` : 'Checking centre readiness…'}
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
          <RefreshCw className={`mr-1 h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
        </Button>
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/30 bg-red-500/10 px-4 py-2.5 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {data && data.active_sessions.length === 0 && (
        <div className="gp-card p-6 text-center text-sm text-muted-foreground">No upcoming or live sessions.</div>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        {data?.active_sessions.map((s) => (
          <div key={s.id} className="gp-card space-y-3 p-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-sm font-semibold text-foreground">{s.title}</div>
                <div className="font-mono text-[11px] text-muted-foreground">
                  {s.session_code} · Room {s.room_code} · {new Date(s.scheduled_start).toLocaleString()}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <StatusBadge size="sm" status={mapStatusVariant(s.status)} label={s.status.toUpperCase()} />
                <StatusBadge
                  size="sm"
                  status={s.ready ? 'success' : 'pending'}
                  label={s.ready ? 'READY' : 'NOT READY'}
                />
              </div>
            </div>
            <ul className="grid grid-cols-2 gap-1 text-xs">
              {Object.entries(s.checks).map(([k, ok]) => (
                <li key={k} className="flex items-center gap-1.5">
                  {ok ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                  ) : (
                    <XCircle className="h-3.5 w-3.5 text-red-500" />
                  )}
                  <span className={ok ? 'text-foreground' : 'text-muted-foreground'}>{CHECK_LABELS[k] ?? k}</span>
                </li>
              ))}
            </ul>
            <div className="grid grid-cols-4 gap-2 text-xs">
              {[
                ['Paper', s.paper_code ?? '—'],
                ['Candidates', s.candidates],
                ['Present', s.present],
                ['Submitted', s.submissions.submitted ?? 0],
              ].map(([k, v]) => (
                <div key={k as string} className="rounded-md border border-border p-2">
                  <div className="text-muted-foreground">{k}</div>
                  <div className="font-mono font-semibold text-foreground">{v}</div>
                </div>
              ))}
            </div>
            <div className="flex items-center justify-between text-xs">
              <span className={s.open_incidents ? 'text-red-600 dark:text-red-400' : 'text-muted-foreground'}>
                {s.open_incidents} open incident(s)
              </span>
              <Button size="sm" variant="destructive" onClick={() => setLockTarget(s)}>
                <OctagonX className="mr-1 h-3.5 w-3.5" /> Emergency Lock
              </Button>
            </div>
          </div>
        ))}
      </div>

      <div className="gp-card overflow-hidden">
        <div className="border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
          Examination History ({data?.history.length ?? 0})
        </div>
        <table className="w-full text-xs">
          <thead className="text-left text-muted-foreground">
            <tr>
              <th className="px-4 py-2">Session</th>
              <th>Title</th>
              <th>Date</th>
              <th>Status</th>
              <th>Candidates</th>
              <th>Submitted</th>
              <th>Incidents</th>
            </tr>
          </thead>
          <tbody>
            {data?.history.map((h) => (
              <tr key={h.id} className="border-t border-border">
                <td className="px-4 py-2 font-mono">{h.session_code}</td>
                <td>{h.title}</td>
                <td>{new Date(h.scheduled_start).toLocaleDateString()}</td>
                <td>{h.status}</td>
                <td className="font-mono">{h.candidates}</td>
                <td className="font-mono">{h.submissions.submitted ?? 0}</td>
                <td className="font-mono">{h.open_incidents}</td>
              </tr>
            ))}
            {data && data.history.length === 0 && (
              <tr>
                <td colSpan={7} className="px-4 py-4 text-center text-muted-foreground">
                  No completed examinations yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <ConfirmActionDialog
        open={lockTarget !== null}
        onOpenChange={(o) => {
          if (!o) {
            setLockTarget(null);
            setLockReason('');
          }
        }}
        title={`Emergency lock ${lockTarget?.session_code ?? ''}?`}
        description={
          <div className="space-y-2">
            <p>All candidates in this session will be unable to save or submit. This cannot be undone from the portal.</p>
            <input
              className="h-9 w-full rounded-md border border-border bg-background px-2 text-xs"
              placeholder="Reason (min 8 characters, recorded in audit log)"
              value={lockReason}
              onChange={(e) => setLockReason(e.target.value)}
            />
          </div>
        }
        confirmLabel="Lock Session"
        tone="destructive"
        onConfirm={async () => {
          if (!lockTarget) return;
          if (lockReason.trim().length < 8) {
            setError('Emergency lock requires a reason of at least 8 characters.');
            return;
          }
          try {
            await centreApi.emergencyLockSession(lockTarget.id, lockReason.trim());
            await load();
          } catch (e) {
            setError(e instanceof Error ? e.message : 'Emergency lock failed.');
          }
          setLockTarget(null);
          setLockReason('');
        }}
      />
    </div>
  );
}
