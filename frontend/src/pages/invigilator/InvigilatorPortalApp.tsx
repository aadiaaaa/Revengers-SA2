import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ClipboardList, LayoutDashboard, PlayCircle, ShieldAlert, UserCheck } from 'lucide-react';
import { InvigilatorExamControl } from './InvigilatorExamControl';
import { Navigate, Route, Routes } from 'react-router-dom';
import { invigilatorApi } from '../../api/authClient';
import { AccountProfileView } from '../../components/AccountProfileView';
import { ConfirmActionDialog } from '../../components/ConfirmActionDialog';
import { PortalShell } from '../../components/PortalShell';
import type { NotificationMenuItem } from '@/components/ui/notifications-menu';
import { StatusBadge, mapStatusVariant } from '@/components/ui/status-badge';
import { CorbelMetricCard, CorbelPageHeader } from '@/components/ui/corbel-kit';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { DatabaseHealthState } from '../../types/api';
import type { AuthenticatedUser, InvigilatorOverview, InvigilatorSentinelAlert } from '../../types/rbac';

interface InvigilatorPortalAppProps {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  onLogout: () => void;
  onRefreshUser: () => Promise<void>;
}

const INVIG_NAV = [
  { to: '/invigilator/overview', label: 'Proctor Overview', icon: LayoutDashboard },
  { to: '/invigilator/control', label: 'Exam Control', icon: PlayCircle },
  { to: '/invigilator/sessions', label: 'Assigned Sessions', icon: ClipboardList },
  { to: '/invigilator/attendance', label: 'Candidate Roster', icon: ClipboardList },
  { to: '/invigilator/incidents', label: 'Incidents & Alerts', icon: AlertTriangle },
  { to: '/invigilator/profile', label: 'Profile & Security', icon: UserCheck },
];

export function InvigilatorPortalApp({
  user,
  dbState,
  onLogout,
  onRefreshUser,
}: InvigilatorPortalAppProps) {
  const [overview, setOverview] = useState<InvigilatorOverview | null>(null);
  const [sessions, setSessions] = useState<any[]>([]);
  const [students, setStudents] = useState<any[]>([]);
  const [incidents, setIncidents] = useState<any[]>([]);
  const [sentinelAlerts, setSentinelAlerts] = useState<InvigilatorSentinelAlert[]>([]);
  const [cosignSessions, setCosignSessions] = useState<any[]>([]);
  const [cosignPwd, setCosignPwd] = useState('');
  const [msg, setMsg] = useState<string | null>(null);

  const [incForm, setIncForm] = useState({
    severity: 'high' as 'low' | 'medium' | 'high' | 'critical',
    category: 'malpractice_suspicion',
    title: '',
    description: '',
    student_id: '',
  });
  const [confirmAction, setConfirmAction] = useState<
    | { kind: 'attendance'; assignmentId: number; candidateName: string; status: 'absent' | 'flagged' }
    | { kind: 'incident' }
    | null
  >(null);

  const loadAll = useCallback(async () => {
    const [ov, se, st, inc, sntAlerts, csList] = await Promise.all([
      invigilatorApi.getOverview(),
      invigilatorApi.listSessions(),
      invigilatorApi.listStudents(),
      invigilatorApi.listIncidents(),
      invigilatorApi.listSentinelAlerts().catch(() => []),
      invigilatorApi.listCosignSessions().catch(() => []),
    ]);
    setOverview(ov);
    setSessions(se);
    setStudents(st);
    setIncidents(inc);
    setSentinelAlerts(sntAlerts);
    setCosignSessions(csList);
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  function handleFileIncident(e: React.FormEvent) {
    e.preventDefault();
    setConfirmAction({ kind: 'incident' });
  }

  async function executeFileIncident() {
    await invigilatorApi.createIncident({
      severity: incForm.severity,
      category: incForm.category,
      title: incForm.title,
      description: incForm.description,
      student_id: incForm.student_id ? Number(incForm.student_id) : undefined,
    });
    setIncForm({ severity: 'high', category: 'malpractice_suspicion', title: '', description: '', student_id: '' });
    setMsg('Incident filed cleanly to Centre & Platform Security.');
    await loadAll();
  }

  const invigilatorNotifications = useMemo<NotificationMenuItem[]>(
    () =>
      incidents.map((inc) => ({
        id: inc.id,
        category: 'incident' as const,
        user: {
          name: inc.incident_code,
          fallback: 'RM',
        },
        action: inc.title,
        target: inc.status?.toUpperCase(),
        content: inc.description,
        timestamp: inc.created_at
          ? new Date(inc.created_at).toLocaleString()
          : 'Room Session',
        isRead: inc.status === 'resolved',
        severity:
          inc.severity === 'critical' ||
          inc.severity === 'high' ||
          inc.severity === 'medium' ||
          inc.severity === 'low'
            ? inc.severity
            : 'info',
      })),
    [incidents],
  );

  return (
    <PortalShell
      portalTitle="Invigilator Room Monitor"
      roleLabel="ROLE: INVIGILATOR"
      scopeBadge={overview?.invigilator.centre_code ?? user.centre_code ?? 'ROOM'}
      navItems={INVIG_NAV}
      user={user}
      dbState={dbState}
      notificationsCount={overview?.metrics.open_incidents ?? 0}
      notifications={invigilatorNotifications}
      onLogout={onLogout}
    >
      {msg && (
        <div className="mb-4 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">
          {msg}
        </div>
      )}

      <Routes>
        <Route index element={<Navigate to="/invigilator/overview" replace />} />
        <Route
          path="overview"
          element={
            overview && (
              <div className="space-y-6">
                <CorbelPageHeader
                  eyebrow="Examination Room Control"
                  title={`Room Proctor Dashboard · ${overview.invigilator.assigned_room}`}
                  description={
                    <>
                      {overview.invigilator.centre_code} · {overview.invigilator.centre_name}
                      {overview.assigned_paper
                        ? ` · Paper ${overview.assigned_paper.paper_code} (${overview.assigned_paper.lifecycle_status})`
                        : ' (No assigned paper yet)'}{' '}
                      · Answer keys &amp; paper factory remain blocked.
                    </>
                  }
                />

                <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
                  {[
                    ['Sessions', overview.metrics.sessions],
                    ['Candidates', overview.metrics.candidates],
                    ['Present', overview.metrics.present],
                    ['Submitted', overview.metrics.submitted],
                    ['Flagged', overview.metrics.flagged],
                    ['Open Alerts', overview.metrics.open_incidents],
                  ].map(([k, v], idx) => (
                    <CorbelMetricCard
                      key={String(k)}
                      surface={idx === 2 ? 'accent' : 'default'}
                      label={String(k)}
                      value={v}
                    />
                  ))}
                </div>

                {sentinelAlerts.length > 0 && (
                  <div className="gp-card border-destructive/30 bg-destructive/5 p-5 space-y-3">
                    <div className="flex items-center gap-2 text-sm font-semibold text-destructive">
                      <ShieldAlert className="h-4 w-4" />
                      <span>Examination-Critical Security Alerts ({sentinelAlerts.length})</span>
                    </div>
                    <div className="space-y-2">
                      {sentinelAlerts.map((al) => (
                        <div
                          key={al.incident_code}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-destructive/20 bg-background px-3.5 py-2.5 text-xs"
                        >
                          <div>
                            <div className="font-mono font-semibold text-foreground">
                              {al.incident_code}
                              {al.paper_code
                                ? ` · Paper #${al.affected_paper_id ?? ''} ${al.paper_code} (v${al.paper_version ?? 1})`
                                : ''}
                              {al.version_status ? ` · [${al.version_status.toUpperCase()}]` : ''}
                            </div>
                            <div className="text-muted-foreground">{al.alert_message}</div>
                            {al.operational_instructions && (
                              <div className="mt-1 font-medium text-destructive">
                                Instruction: {al.operational_instructions}
                              </div>
                            )}
                            {al.replacement_status && (
                              <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                                Replacement: {al.replacement_status}
                              </div>
                            )}
                          </div>
                          <StatusBadge
                            size="sm"
                            status={al.severity === 'critical' ? 'failed' : 'pending'}
                            label={al.severity.toUpperCase()}
                          />
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {cosignSessions.length > 0 && (
                  <div className="gp-card p-5 space-y-3">
                    <div className="text-sm font-semibold text-foreground">
                      Two-Person Unlock Co-Sign Requests ({cosignSessions.length})
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="password"
                        placeholder="Confirm Invigilator Password to Co-Sign"
                        value={cosignPwd}
                        onChange={(e) => setCosignPwd(e.target.value)}
                        className="gp-input w-72 px-3 py-1.5 text-xs"
                      />
                    </div>
                    <div className="space-y-2">
                      {cosignSessions.slice(0, 5).map((cs) => (
                        <div key={cs.session_code} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3.5 py-2.5 text-xs">
                          <div className="font-mono">
                            <span className="font-semibold text-foreground">{cs.session_code}</span>
                            <span className="ml-2 text-muted-foreground">Paper #{cs.paper_id} v{cs.paper_version}</span>
                          </div>
                          <div className="flex items-center gap-2">
                            <StatusBadge size="sm" status={mapStatusVariant(cs.status)} label={cs.status.toUpperCase()} />
                            {cs.status === 'pending_invigilator' && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={async () => {
                                  if (!cosignPwd) {
                                    setMsg('Enter your invigilator password above first.');
                                    return;
                                  }
                                  try {
                                    await invigilatorApi.approveCosignSession(cs.session_code, cosignPwd);
                                    setCosignPwd('');
                                    setMsg(`Co-signed unlock session ${cs.session_code}.`);
                                    await loadAll();
                                  } catch (err) {
                                    setMsg(err instanceof Error ? err.message : 'Co-sign approval failed.');
                                  }
                                }}
                              >
                                Co-Sign Unlock
                              </Button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )
          }
        />

        <Route
          path="control"
          element={<InvigilatorExamControl sessions={sessions} students={students} onChanged={loadAll} />}
        />
        <Route
          path="sessions"
          element={
            <div className="gp-card overflow-hidden">
              <div className="border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
                Assigned Examination Sessions ({sessions.length})
              </div>
              <Table containerClassName="max-h-[480px] overflow-y-auto" className="text-xs">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Code</TableHead>
                    <TableHead>Title</TableHead>
                    <TableHead>Assigned Paper</TableHead>
                    <TableHead>Room</TableHead>
                    <TableHead>Duration</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Details</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sessions.map((s) => (
                    <TableRow key={s.id}>
                      <TableCell className="font-mono text-foreground">{s.session_code}</TableCell>
                      <TableCell className="text-foreground">{s.title}</TableCell>
                      <TableCell className="font-mono text-[11px] text-muted-foreground">
                        {s.paper_code ?? 'Pending'} · {s.paper_lifecycle_status ?? 'UNASSIGNED'}
                      </TableCell>
                      <TableCell className="font-mono text-muted-foreground">{s.room_code}</TableCell>
                      <TableCell className="font-mono text-muted-foreground">{s.duration_minutes} mins</TableCell>
                      <TableCell>
                        <StatusBadge
                          size="sm"
                          status={mapStatusVariant(s.status)}
                          label={s.status.toUpperCase()}
                        />
                      </TableCell>
                      <TableCell className="text-right">
                        <Dialog>
                          <DialogTrigger asChild>
                            <Button size="sm" variant="outline">
                              View Details
                            </Button>
                          </DialogTrigger>
                          <DialogContent className="max-w-md">
                            <DialogHeader>
                              <DialogTitle>{s.title}</DialogTitle>
                              <DialogDescription>
                                Session {s.session_code} · Room {s.room_code}
                              </DialogDescription>
                            </DialogHeader>
                            <div className="grid grid-cols-2 gap-3 text-xs">
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Assigned Paper</div>
                                <div className="mt-1 font-mono font-semibold text-foreground">
                                  {s.paper_code ?? 'Pending'}
                                </div>
                              </div>
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Lifecycle State</div>
                                <div className="mt-1 font-mono font-semibold text-foreground">
                                  {s.paper_lifecycle_status ?? 'UNASSIGNED'}
                                </div>
                              </div>
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Duration</div>
                                <div className="mt-1 font-mono font-semibold text-foreground">
                                  {s.duration_minutes} minutes
                                </div>
                              </div>
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Session Status</div>
                                <div className="mt-1">
                                  <StatusBadge
                                    size="sm"
                                    status={mapStatusVariant(s.status)}
                                    label={s.status.toUpperCase()}
                                  />
                                </div>
                              </div>
                            </div>
                          </DialogContent>
                        </Dialog>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          }
        />

        <Route
          path="attendance"
          element={
            <div className="gp-card overflow-hidden">
              <div className="border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
                Candidate Attendance & Live Submission Progress ({students.length})
              </div>
              <Table containerClassName="max-h-[560px] overflow-y-auto" className="text-xs">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Seat</TableHead>
                    <TableHead>Candidate</TableHead>
                    <TableHead>Answered</TableHead>
                    <TableHead>Submission</TableHead>
                    <TableHead>Attendance</TableHead>
                    <TableHead className="text-right">Details</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {students.map((st) => (
                    <TableRow key={st.assignment_id}>
                      <TableCell className="font-mono font-semibold text-foreground">{st.seat_number}</TableCell>
                      <TableCell className="text-foreground">
                        {st.full_name} <span className="font-mono text-muted-foreground">({st.candidate_code})</span>
                      </TableCell>
                      <TableCell className="font-mono text-foreground/90">{st.answered_count}</TableCell>
                      <TableCell>
                        <StatusBadge
                          size="sm"
                          status={
                            st.submission_status === 'submitted'
                              ? 'submitted'
                              : st.submission_status === 'in_progress'
                                ? 'in_progress'
                                : st.submission_status === 'expired'
                                  ? 'expired'
                                  : 'pending'
                          }
                          label={st.submission_status.toUpperCase()}
                        />
                      </TableCell>
                      <TableCell>
                        <select
                          value={st.attendance_status}
                          onChange={(e) => {
                            const next = e.target.value as 'present' | 'pending' | 'absent' | 'flagged';
                            if (next === 'absent' || next === 'flagged') {
                              setConfirmAction({
                                kind: 'attendance',
                                assignmentId: st.assignment_id,
                                candidateName: `${st.full_name} (${st.candidate_code})`,
                                status: next,
                              });
                            } else {
                              void invigilatorApi.markAttendance(st.assignment_id, next).then(loadAll);
                            }
                          }}
                          className="gp-input px-2 py-1 text-xs font-mono"
                        >
                          <option value="present">present</option>
                          <option value="pending">pending</option>
                          <option value="absent">absent</option>
                          <option value="flagged">flagged</option>
                        </select>
                      </TableCell>
                      <TableCell className="text-right">
                        <Dialog>
                          <DialogTrigger asChild>
                            <Button size="sm" variant="outline">
                              View Details
                            </Button>
                          </DialogTrigger>
                          <DialogContent className="max-w-md">
                            <DialogHeader>
                              <DialogTitle>{st.full_name}</DialogTitle>
                              <DialogDescription>
                                Candidate {st.candidate_code} · Seat {st.seat_number}
                              </DialogDescription>
                            </DialogHeader>
                            <div className="grid grid-cols-2 gap-3 text-xs">
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Attendance</div>
                                <div className="mt-1 font-mono font-semibold uppercase text-foreground">
                                  {st.attendance_status}
                                </div>
                              </div>
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Submission State</div>
                                <div className="mt-1">
                                  <StatusBadge
                                    size="sm"
                                    status={
                                      st.submission_status === 'submitted'
                                        ? 'submitted'
                                        : st.submission_status === 'in_progress'
                                          ? 'in_progress'
                                          : st.submission_status === 'expired'
                                            ? 'expired'
                                            : 'pending'
                                    }
                                    label={st.submission_status.toUpperCase()}
                                  />
                                </div>
                              </div>
                              <div className="col-span-2 rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Recorded Answers</div>
                                <div className="mt-1 font-mono font-semibold text-foreground">
                                  {st.answered_count} responses saved
                                </div>
                              </div>
                            </div>
                          </DialogContent>
                        </Dialog>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          }
        />

        <Route
          path="incidents"
          element={
            <div className="space-y-5">
              <form
                onSubmit={(e) => handleFileIncident(e)}
                className="gp-card p-5 space-y-3"
              >
                <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
                  <ShieldAlert className="h-4 w-4 text-amber-700 dark:text-amber-400" />
                  Report Suspicious Activity / Room Incident
                </h2>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <select value={incForm.severity} onChange={(e) => setIncForm({ ...incForm, severity: e.target.value as any })} className="gp-input px-3 py-1.5 text-xs">
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="critical">Critical</option>
                  </select>
                  <input required placeholder="Category" value={incForm.category} onChange={(e) => setIncForm({ ...incForm, category: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <select value={incForm.student_id} onChange={(e) => setIncForm({ ...incForm, student_id: e.target.value })} className="gp-input px-3 py-1.5 text-xs">
                    <option value="">Room-wide / No specific student</option>
                    {students.map((st) => (
                      <option key={st.student_id} value={st.student_id}>
                        {st.seat_number} · {st.full_name}
                      </option>
                    ))}
                  </select>
                </div>
                <input required placeholder="Incident summary title" value={incForm.title} onChange={(e) => setIncForm({ ...incForm, title: e.target.value })} className="gp-input w-full px-3 py-1.5 text-xs" />
                <textarea required rows={3} placeholder="Detailed observation..." value={incForm.description} onChange={(e) => setIncForm({ ...incForm, description: e.target.value })} className="gp-input w-full px-3 py-1.5 text-xs" />
                <button type="submit" className="gp-btn-primary px-4 py-2 text-xs cursor-pointer">
                  Submit Incident Report
                </button>
              </form>

              <div className="space-y-2">
                {incidents.map((inc) => (
                  <div key={inc.id} className="gp-card p-4 text-xs">
                    <div className="flex items-center justify-between font-mono font-semibold text-foreground">
                      <span>{inc.incident_code} · {inc.title}</span>
                      <StatusBadge
                        size="sm"
                        status={
                          inc.severity === 'critical' || inc.severity === 'high'
                            ? 'failed'
                            : inc.severity === 'medium'
                              ? 'in_review'
                              : 'pending'
                        }
                        label={inc.severity.toUpperCase()}
                      />
                    </div>
                    <p className="mt-1 text-muted-foreground">{inc.description}</p>
                  </div>
                ))}
              </div>
            </div>
          }
        />

        <Route path="profile" element={<AccountProfileView user={user} onUserUpdated={onRefreshUser} />} />
      </Routes>

      <ConfirmActionDialog
        open={Boolean(confirmAction)}
        onOpenChange={(open) => !open && setConfirmAction(null)}
        title={
          confirmAction?.kind === 'attendance'
            ? `Mark ${confirmAction.candidateName} as ${confirmAction.status.toUpperCase()}?`
            : 'Submit room incident report?'
        }
        description={
          confirmAction?.kind === 'attendance'
            ? confirmAction.status === 'flagged'
              ? 'Flagging a candidate records a formal proctoring anomaly visible to Centre Operations and Security Audit.'
              : 'Marking this candidate absent records non-attendance for the current session.'
            : `This will escalate the ${incForm.severity.toUpperCase()} incident "${incForm.title}" to Centre & Platform Security.`
        }
        confirmLabel={confirmAction?.kind === 'attendance' ? `Confirm ${confirmAction.status}` : 'Submit Incident'}
        tone={confirmAction?.kind === 'attendance' && confirmAction.status === 'flagged' ? 'destructive' : 'default'}
        onConfirm={async () => {
          if (!confirmAction) return;
          if (confirmAction.kind === 'attendance') {
            await invigilatorApi.markAttendance(confirmAction.assignmentId, confirmAction.status);
            await loadAll();
          } else if (confirmAction.kind === 'incident') {
            await executeFileIncident();
          }
        }}
      />
    </PortalShell>
  );
}
