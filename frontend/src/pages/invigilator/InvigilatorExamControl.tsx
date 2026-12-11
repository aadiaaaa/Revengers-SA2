import { useCallback, useEffect, useState } from 'react';
import { Pause, Play, RefreshCw, Square } from 'lucide-react';
import {
  invigilatorApi,
  type InvigilatorSubmissionSummary,
  type InvigilatorTimelineEvent,
} from '../../api/authClient';
import { ConfirmActionDialog } from '../../components/ConfirmActionDialog';
import { Button } from '@/components/ui/button';
import { StatusBadge, mapStatusVariant } from '@/components/ui/status-badge';

type ControlAction = 'start' | 'pause' | 'resume' | 'end';

interface Props {
  sessions: any[];
  students: any[];
  onChanged: () => Promise<void>;
}

const ACTIONS: Record<ControlAction, { label: string; from: string[]; destructive?: boolean; desc: string }> = {
  start: { label: 'Start Examination', from: ['scheduled'], desc: 'Candidates will be able to begin the paper.' },
  pause: { label: 'Pause', from: ['live'], desc: 'Candidates cannot save or submit answers until resumed.' },
  resume: { label: 'Resume', from: ['paused'], desc: 'Candidates can continue answering.' },
  end: {
    label: 'End Examination',
    from: ['live', 'paused'],
    destructive: true,
    desc: 'The session closes for all candidates. Unsubmitted answers remain as last autosaved. This cannot be undone.',
  },
};

function formatAction(a: string) {
  return a.replace(/^invigilator_/, '').replace(/_/g, ' ');
}

export function InvigilatorExamControl({ sessions, students, onChanged }: Props) {
  const [sessionId, setSessionId] = useState<number | null>(sessions[0]?.id ?? null);
  const [summary, setSummary] = useState<InvigilatorSubmissionSummary | null>(null);
  const [timeline, setTimeline] = useState<InvigilatorTimelineEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<ControlAction | null>(null);
  const [reason, setReason] = useState('');

  useEffect(() => {
    if (sessionId == null && sessions.length) setSessionId(sessions[0].id);
  }, [sessions, sessionId]);

  const session = sessions.find((s) => s.id === sessionId) ?? null;
  const roster = students.filter((s) => s.session_id === sessionId);

  const load = useCallback(async () => {
    if (sessionId == null) return;
    setLoading(true);
    setError(null);
    try {
      const [sum, tl] = await Promise.all([
        invigilatorApi.getSubmissions(sessionId),
        invigilatorApi.getTimeline(sessionId),
      ]);
      setSummary(sum);
      setTimeline(tl);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load session data.');
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  useEffect(() => {
    void load();
    const t = window.setInterval(() => void load(), 15000);
    return () => window.clearInterval(t);
  }, [load]);

  async function runAction() {
    if (!pending || sessionId == null) return;
    setError(null);
    try {
      await invigilatorApi.controlSession(sessionId, pending, reason.trim() || undefined);
      setReason('');
      await onChanged();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Action failed.');
    }
  }

  if (!sessions.length) {
    return (
      <div className="gp-card p-8 text-center text-sm text-muted-foreground">
        No examination sessions are assigned to your centre yet.
      </div>
    );
  }

  const status: string = summary?.session_status ?? session?.status ?? 'scheduled';
  const by = summary?.by_submission_status ?? {};

  return (
    <div className="space-y-4">
      <div className="gp-card flex flex-wrap items-center gap-3 p-4">
        <label className="text-xs font-medium text-muted-foreground" htmlFor="exam-control-session">
          Session
        </label>
        <select
          id="exam-control-session"
          className="h-9 rounded-md border border-border bg-background px-2 text-sm"
          value={sessionId ?? ''}
          onChange={(e) => setSessionId(Number(e.target.value))}
        >
          {sessions.map((s) => (
            <option key={s.id} value={s.id}>
              {s.session_code} · {s.title} · Room {s.room_code}
            </option>
          ))}
        </select>
        <StatusBadge size="sm" status={mapStatusVariant(status)} label={status.toUpperCase()} />
        <Button size="sm" variant="ghost" onClick={() => void load()} disabled={loading} className="ml-auto">
          <RefreshCw className={`mr-1 h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
        </Button>
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/30 bg-red-500/10 px-4 py-2.5 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="gp-card space-y-3 p-4">
          <div className="text-sm font-semibold text-foreground">Examination Controls</div>
          <div className="text-xs text-muted-foreground">
            Paper {session?.paper_code ?? 'pending'} · {session?.paper_lifecycle_status ?? 'UNASSIGNED'} ·{' '}
            {session?.duration_minutes} min
          </div>
          <input
            className="h-9 w-full rounded-md border border-border bg-background px-2 text-xs"
            placeholder="Reason (optional, recorded in audit log)"
            value={reason}
            maxLength={300}
            onChange={(e) => setReason(e.target.value)}
          />
          <div className="grid grid-cols-2 gap-2">
            {(Object.keys(ACTIONS) as ControlAction[]).map((a) => {
              const Icon = a === 'pause' ? Pause : a === 'end' ? Square : Play;
              return (
                <Button
                  key={a}
                  size="sm"
                  variant={ACTIONS[a].destructive ? 'destructive' : 'outline'}
                  disabled={!ACTIONS[a].from.includes(status)}
                  onClick={() => setPending(a)}
                >
                  <Icon className="mr-1 h-3.5 w-3.5" /> {ACTIONS[a].label}
                </Button>
              );
            })}
          </div>
        </div>

        <div className="gp-card p-4 lg:col-span-2">
          <div className="mb-3 text-sm font-semibold text-foreground">Attendance & Submissions</div>
          <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
            {[
              ['Candidates', summary?.total_candidates ?? roster.length],
              ['Present', summary?.present ?? roster.filter((r) => r.attendance_status === 'present').length],
              ['In progress', by.in_progress ?? by.started ?? 0],
              ['Submitted', by.submitted ?? 0],
            ].map(([k, v]) => (
              <div key={k as string} className="rounded-lg border border-border p-3">
                <div className="text-muted-foreground">{k}</div>
                <div className="mt-1 font-mono text-lg font-semibold text-foreground">{v}</div>
              </div>
            ))}
          </div>
          <div className="mt-3 max-h-56 overflow-y-auto">
            <table className="w-full text-xs">
              <thead className="text-left text-muted-foreground">
                <tr>
                  <th className="py-1">Seat</th>
                  <th>Candidate</th>
                  <th>Attendance</th>
                  <th>Submission</th>
                  <th className="text-right">Answered</th>
                </tr>
              </thead>
              <tbody>
                {roster.map((r) => (
                  <tr key={r.assignment_id} className="border-t border-border">
                    <td className="py-1 font-mono">{r.seat_number}</td>
                    <td>{r.full_name}</td>
                    <td>{r.attendance_status}</td>
                    <td>{r.submission_status}</td>
                    <td className="text-right font-mono">{r.answered_count}</td>
                  </tr>
                ))}
                {!roster.length && (
                  <tr>
                    <td colSpan={5} className="py-3 text-center text-muted-foreground">
                      No candidates assigned to this session.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div className="gp-card p-4">
        <div className="mb-3 text-sm font-semibold text-foreground">Activity Timeline</div>
        {timeline.length === 0 ? (
          <div className="text-xs text-muted-foreground">{loading ? 'Loading…' : 'No activity recorded yet.'}</div>
        ) : (
          <ol className="max-h-80 space-y-2 overflow-y-auto">
            {timeline.map((ev, i) => (
              <li key={i} className="flex gap-3 text-xs">
                <span className="w-40 shrink-0 font-mono text-muted-foreground">
                  {ev.at ? new Date(ev.at).toLocaleString() : '—'}
                </span>
                <span className={ev.kind === 'incident' ? 'text-red-600 dark:text-red-400' : 'text-foreground'}>
                  {formatAction(ev.action)}
                  {typeof ev.details?.title === 'string' ? ` — ${ev.details.title}` : ''}
                  {typeof ev.details?.reason === 'string' && ev.details.reason ? ` — ${ev.details.reason}` : ''}
                </span>
                <span className="ml-auto text-muted-foreground">{ev.actor ?? ev.actor_role}</span>
              </li>
            ))}
          </ol>
        )}
      </div>

      <ConfirmActionDialog
        open={pending !== null}
        onOpenChange={(o) => !o && setPending(null)}
        title={pending ? `${ACTIONS[pending].label}?` : ''}
        description={pending ? `${session?.session_code}: ${ACTIONS[pending].desc}` : ''}
        confirmLabel={pending ? ACTIONS[pending].label : 'Confirm'}
        tone={pending && ACTIONS[pending].destructive ? 'destructive' : 'default'}
        onConfirm={async () => {
          await runAction();
          setPending(null);
        }}
      />
    </div>
  );
}
