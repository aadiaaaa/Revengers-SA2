import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Building2,
  CalendarClock,
  ClipboardCheck,
  GraduationCap,
  Lock,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  Users,
} from 'lucide-react';
import { CentreReadinessView } from './CentreReadinessView';
import { Navigate, Route, Routes } from 'react-router-dom';
import { centreApi } from '../../api/authClient';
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
import type {
  CentreSentinelStatusResponse,
  DatabaseHealthState,
  RegenerationJobItem,
  SmsReleaseCapsuleItem,
} from '../../types/api';
import type { AuthenticatedUser, CentreOverview, CentrePaperFeedItem } from '../../types/rbac';

interface CentrePortalAppProps {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  onLogout: () => void;
  onRefreshUser: () => Promise<void>;
}

const CENTRE_NAV = [
  { to: '/centre/overview', label: 'Centre Overview', icon: Building2 },
  { to: '/centre/readiness', label: 'Readiness & History', icon: ClipboardCheck },
  { to: '/centre/invigilators', label: 'Invigilators', icon: Users },
  { to: '/centre/students', label: 'Candidates & Students', icon: GraduationCap },
  { to: '/centre/sessions', label: 'Sessions & Rosters', icon: CalendarClock },
  { to: '/centre/packages', label: 'Encrypted Packages', icon: Lock },
  { to: '/centre/devices', label: 'Devices & Sync', icon: Server },
  { to: '/centre/sentinel', label: 'VAYRON Sentinel', icon: ShieldAlert },
  { to: '/centre/incidents', label: 'Incidents & Audit', icon: AlertTriangle },
  { to: '/centre/profile', label: 'Profile & Security', icon: UserCheck },
];

export function CentrePortalApp({
  user,
  dbState,
  onLogout,
  onRefreshUser,
}: CentrePortalAppProps) {
  const [overview, setOverview] = useState<CentreOverview | null>(null);
  const [invigilators, setInvigilators] = useState<any[]>([]);
  const [students, setStudents] = useState<any[]>([]);
  const [exams, setExams] = useState<Array<{ id: number; code: string; title: string }>>([]);
  const [sessions, setSessions] = useState<any[]>([]);
  const [devices, setDevices] = useState<any[]>([]);
  const [packages, setPackages] = useState<any[]>([]);
  const [assignedPapers, setAssignedPapers] = useState<CentrePaperFeedItem[]>([]);
  const [incidents, setIncidents] = useState<any[]>([]);
  const [audit, setAudit] = useState<any[]>([]);
  const [sentinelStatus, setSentinelStatus] = useState<CentreSentinelStatusResponse | null>(null);
  const [regenJobs, setRegenJobs] = useState<RegenerationJobItem[]>([]);
  const [smsCapsules, setSmsCapsules] = useState<SmsReleaseCapsuleItem[]>([]);
  const [cosignSessions, setCosignSessions] = useState<any[]>([]);
  const [duressPinInput, setDuressPinInput] = useState('');
  const [cosignForm, setCosignForm] = useState({ exam_id: '', paper_id: '', paper_version: '1', pin_or_password: '' });
  const [ackJob, setAckJob] = useState<RegenerationJobItem | null>(null);
  const [ackForm, setAckForm] = useState({
    device_uid: '',
    observed_package_hash: '',
    nonce: '',
    ack_signature_b64: '',
  });
  const [ackBusy, setAckBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: 'pass' | 'fail'; text: string } | null>(null);
  const [confirmAction, setConfirmAction] = useState<
    | { kind: 'toggle_invigilator'; id: number; code: string; fullName: string; isActive: boolean }
    | { kind: 'resolve_incident'; id: number; incidentCode: string; title: string }
    | null
  >(null);

  // Quick forms
  const [invForm, setInvForm] = useState({ username: '', email: '', full_name: '', password: '', assigned_room: 'HALL-A' });
  const [stuForm, setStuForm] = useState({ username: '', email: '', full_name: '', password: '' });
  const [sessForm, setSessForm] = useState({ exam_id: '', title: '', room_code: 'HALL-A', duration_minutes: 120 });
  const [assignForm, setAssignForm] = useState({ session_id: '', student_id: '', seat_number: 'S-010' });
  const [devForm, setDevForm] = useState({ device_code: '', device_type: 'proctor_terminal', hostname: '', ip_address: '10.10.1.50' });

  const loadAll = useCallback(async () => {
    const [ov, inv, st, ex, se, dv, pk, cp, inc, au, snt, rgn, capRes, csRows] = await Promise.all([
      centreApi.getOverview(),
      centreApi.listInvigilators(),
      centreApi.listStudents(),
      centreApi.listExams(),
      centreApi.listSessions(),
      centreApi.listDevices(),
      centreApi.listPackages(),
      centreApi.listPapers(),
      centreApi.listIncidents(),
      centreApi.listAudit(),
      centreApi.getSentinelStatus().catch(() => null),
      centreApi.listRegenerationJobs().catch(() => []),
      centreApi.listCapsules().catch(() => ({ centre_id: 0, centre_code: '', capsules: [] })),
      centreApi.listCosignSessions().catch(() => []),
    ]);
    setOverview(ov);
    setInvigilators(inv);
    setStudents(st);
    setExams(ex);
    setSessions(se);
    setDevices(dv);
    setPackages(pk);
    setAssignedPapers(cp);
    setIncidents(inc);
    setAudit(au);
    setSentinelStatus(snt);
    setRegenJobs(rgn);
    setSmsCapsules(capRes.capsules);
    setCosignSessions(csRows);
    if (!cosignForm.paper_id && cp.length > 0) {
      setCosignForm((p) => ({
        ...p,
        exam_id: String(cp[0].exam_id),
        paper_id: String(cp[0].paper_id),
        paper_version: '1',
      }));
    }
    if (!sessForm.exam_id && ex.length > 0) setSessForm((p) => ({ ...p, exam_id: String(ex[0].id) }));
    if (!assignForm.session_id && se.length > 0) setAssignForm((p) => ({ ...p, session_id: String(se[0].id) }));
    if (!assignForm.student_id && st.length > 0) setAssignForm((p) => ({ ...p, student_id: String(st[0].id) }));
  }, [sessForm.exam_id, assignForm.session_id, assignForm.student_id]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleVerifyPkg(pkgId: number) {
    setMsg(null);
    try {
      const res = await centreApi.verifyPackage(pkgId);
      setMsg({
        tone: res.is_valid ? 'pass' : 'fail',
        text: `Package ${res.package_code} verification: ${res.is_valid ? 'PASSED' : 'FAILED'}`,
      });
      await loadAll();
    } catch (err) {
      setMsg({ tone: 'fail', text: err instanceof Error ? err.message : 'Verification failed.' });
    }
  }

  const centreNotifications = useMemo<NotificationMenuItem[]>(
    () =>
      incidents.map((inc) => ({
        id: inc.id,
        category: 'incident' as const,
        user: {
          name: inc.incident_code,
          fallback: 'IN',
        },
        action: inc.title,
        target: inc.status?.toUpperCase(),
        content: inc.description,
        timestamp: inc.created_at
          ? new Date(inc.created_at).toLocaleString()
          : 'Recent',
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
      portalTitle="Centre Operations"
      roleLabel="ROLE: CENTRE_ADMIN"
      scopeBadge={overview?.centre.code ?? user.centre_code ?? 'CENTRE'}
      navItems={CENTRE_NAV}
      user={user}
      dbState={dbState}
      notificationsCount={overview?.metrics.open_incidents ?? 0}
      notifications={centreNotifications}
      onLogout={onLogout}
    >
      {msg && (
        <div
          className={`mb-4 rounded-lg border px-4 py-2.5 text-xs font-medium ${
            msg.tone === 'pass'
              ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
              : 'border-destructive/30 bg-destructive/10 text-destructive'
          }`}
        >
          {msg.text}
        </div>
      )}

      <Routes>
        <Route index element={<Navigate to="/centre/overview" replace />} />
        <Route path="readiness" element={<CentreReadinessView />} />
        <Route
          path="overview"
          element={
            overview && (
              <div className="space-y-6">
                <CorbelPageHeader
                  eyebrow="Examination Centre Custody"
                  title={`${overview.centre.code} · ${overview.centre.name}`}
                  description={
                    <>
                      {overview.centre.city}, {overview.centre.region} · Mode:{' '}
                      <span className="font-mono font-semibold uppercase text-foreground">
                        {overview.centre.connectivity_mode}
                      </span>{' '}
                      · Capacity {overview.centre.capacity}
                    </>
                  }
                />

                <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
                  {[
                    ['Invigilators', overview.metrics.invigilators],
                    ['Students', overview.metrics.students],
                    ['Exam Sessions', overview.metrics.sessions],
                    ['Devices', overview.metrics.devices],
                    ['Packages Ready', `${overview.metrics.packages_verified}/${overview.metrics.packages}`],
                    ['Open Incidents', overview.metrics.open_incidents],
                  ].map(([k, v], idx) => (
                    <CorbelMetricCard
                      key={String(k)}
                      surface={idx === 4 ? 'accent' : 'default'}
                      label={String(k)}
                      value={v}
                    />
                  ))}
                </div>

                <div className="gp-card p-5 text-xs space-y-2">
                  <div className="font-semibold text-foreground">Assigned Paper &amp; Release Custody Status</div>
                  <div className="font-mono text-muted-foreground">
                    Latest Paper: {overview.latest_paper?.paper_code ?? 'None'} · Lifecycle:{' '}
                    <strong className="text-foreground">{overview.latest_paper?.lifecycle_status ?? 'UNASSIGNED'}</strong> · Bank:{' '}
                    {overview.latest_paper?.bank_version ?? '—'}
                    {overview.latest_paper?.merkle_leaf_hash
                      ? ` · Merkle Leaf ${overview.latest_paper.merkle_leaf_hash.slice(0, 12)}…`
                      : ''}
                  </div>
                  <div className="font-mono text-muted-foreground">
                    Latest Request: {overview.release_status.latest_request_code ?? 'None'} (
                    {overview.release_status.latest_request_status}) · Offline Pre-Staged:{' '}
                    {overview.release_status.offline_prestaged ? 'YES' : 'NO'} · Unlocked:{' '}
                    {overview.release_status.offline_unlocked ? 'YES' : 'NO'}
                  </div>
                </div>
              </div>
            )
          }
        />

        <Route
          path="invigilators"
          element={
            <div className="space-y-5">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void centreApi
                    .createInvigilator(invForm)
                    .then(() => {
                      setInvForm({ username: '', email: '', full_name: '', password: '', assigned_room: 'HALL-A' });
                      setMsg({ tone: 'pass', text: 'Invigilator created for your centre.' });
                      return loadAll();
                    })
                    .catch((err) => setMsg({ tone: 'fail', text: err.message }));
                }}
                className="gp-card p-5 space-y-3"
              >
                <h2 className="text-sm font-semibold text-foreground">Provision Centre Invigilator</h2>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-5">
                  <input required placeholder="Username" value={invForm.username} onChange={(e) => setInvForm({ ...invForm, username: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <input required type="email" placeholder="Email" value={invForm.email} onChange={(e) => setInvForm({ ...invForm, email: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <input required placeholder="Full Name" value={invForm.full_name} onChange={(e) => setInvForm({ ...invForm, full_name: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <input required type="password" placeholder="Password (8+)" value={invForm.password} onChange={(e) => setInvForm({ ...invForm, password: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <input placeholder="Room (e.g. HALL-A)" value={invForm.assigned_room} onChange={(e) => setInvForm({ ...invForm, assigned_room: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                </div>
                <button type="submit" className="gp-btn-primary px-4 py-1.5 text-xs cursor-pointer">
                  Add Invigilator
                </button>
              </form>

              <div className="gp-card overflow-hidden">
                <Table containerClassName="max-h-[480px] overflow-y-auto" className="text-xs">
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Code</TableHead>
                      <TableHead>Name / Username</TableHead>
                      <TableHead>Room</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">Action</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {invigilators.map((i) => (
                      <TableRow key={i.id}>
                        <TableCell className="font-mono text-foreground">{i.code}</TableCell>
                        <TableCell className="text-foreground">{i.full_name} (@{i.username})</TableCell>
                        <TableCell className="font-mono text-muted-foreground">{i.assigned_room}</TableCell>
                        <TableCell>
                          <StatusBadge
                            size="sm"
                            status={i.is_active ? 'success' : 'failed'}
                            label={i.user_status.toUpperCase()}
                          />
                        </TableCell>
                        <TableCell className="text-right">
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() =>
                              setConfirmAction({
                                kind: 'toggle_invigilator',
                                id: i.id,
                                code: i.code,
                                fullName: i.full_name,
                                isActive: i.is_active,
                              })
                            }
                          >
                            {i.is_active ? 'Suspend' : 'Activate'}
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </div>
          }
        />

        <Route
          path="students"
          element={
            <div className="space-y-5">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void centreApi
                    .createStudent(stuForm)
                    .then(() => {
                      setStuForm({ username: '', email: '', full_name: '', password: '' });
                      setMsg({ tone: 'pass', text: 'Candidate registered in your centre.' });
                      return loadAll();
                    })
                    .catch((err) => setMsg({ tone: 'fail', text: err.message }));
                }}
                className="gp-card p-5 space-y-3"
              >
                <h2 className="text-sm font-semibold text-foreground">Register Centre Candidate / Student</h2>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                  <input required placeholder="Username" value={stuForm.username} onChange={(e) => setStuForm({ ...stuForm, username: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <input required type="email" placeholder="Email" value={stuForm.email} onChange={(e) => setStuForm({ ...stuForm, email: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <input required placeholder="Full Name" value={stuForm.full_name} onChange={(e) => setStuForm({ ...stuForm, full_name: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <input required type="password" placeholder="Password (8+)" value={stuForm.password} onChange={(e) => setStuForm({ ...stuForm, password: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                </div>
                <button type="submit" className="gp-btn-primary px-4 py-1.5 text-xs cursor-pointer">
                  Register Candidate
                </button>
              </form>

              <div className="gp-card overflow-hidden">
                <Table containerClassName="max-h-[480px] overflow-y-auto" className="text-xs">
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Candidate Code</TableHead>
                      <TableHead>Roll No</TableHead>
                      <TableHead>Full Name</TableHead>
                      <TableHead>Username</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">Details</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {students.map((st) => (
                      <TableRow key={st.id}>
                        <TableCell className="font-mono text-foreground">{st.candidate_code}</TableCell>
                        <TableCell className="font-mono text-muted-foreground">{st.roll_number}</TableCell>
                        <TableCell className="text-foreground">{st.full_name}</TableCell>
                        <TableCell className="font-mono text-muted-foreground">@{st.username}</TableCell>
                        <TableCell>
                          <StatusBadge
                            size="sm"
                            status={st.is_active ? 'success' : 'failed'}
                            label={st.user_status.toUpperCase()}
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
                                <DialogTitle>{st.full_name}</DialogTitle>
                                <DialogDescription>
                                  Candidate {st.candidate_code} · Roll {st.roll_number}
                                </DialogDescription>
                              </DialogHeader>
                              <div className="grid grid-cols-2 gap-3 text-xs">
                                <div className="rounded-lg border border-border p-3">
                                  <div className="text-muted-foreground">Username</div>
                                  <div className="mt-1 font-mono text-foreground">@{st.username}</div>
                                </div>
                                <div className="rounded-lg border border-border p-3">
                                  <div className="text-muted-foreground">Account Status</div>
                                  <div className="mt-1">
                                    <StatusBadge
                                      size="sm"
                                      status={st.is_active ? 'success' : 'failed'}
                                      label={st.user_status.toUpperCase()}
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
            </div>
          }
        />

        <Route
          path="sessions"
          element={
            <div className="space-y-5">
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void centreApi
                      .createSession({
                        exam_id: Number(sessForm.exam_id),
                        title: sessForm.title,
                        room_code: sessForm.room_code,
                        duration_minutes: Number(sessForm.duration_minutes),
                      })
                      .then(() => {
                        setSessForm((p) => ({ ...p, title: '' }));
                        return loadAll();
                      });
                  }}
                  className="gp-card p-5 space-y-3"
                >
                  <h2 className="text-sm font-semibold text-foreground">Create Examination Session</h2>
                  <select value={sessForm.exam_id} onChange={(e) => setSessForm({ ...sessForm, exam_id: e.target.value })} className="gp-input w-full px-3 py-1.5 text-xs">
                    {exams.map((ex) => (
                      <option key={ex.id} value={ex.id}>{ex.code} · {ex.title}</option>
                    ))}
                  </select>
                  <input required placeholder="Session Title" value={sessForm.title} onChange={(e) => setSessForm({ ...sessForm, title: e.target.value })} className="gp-input w-full px-3 py-1.5 text-xs" />
                  <input required placeholder="Room Code" value={sessForm.room_code} onChange={(e) => setSessForm({ ...sessForm, room_code: e.target.value })} className="gp-input w-full px-3 py-1.5 text-xs" />
                  <button type="submit" className="gp-btn-primary px-4 py-1.5 text-xs cursor-pointer">
                    Create Session
                  </button>
                </form>

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void centreApi
                      .assignStudent(Number(assignForm.session_id), Number(assignForm.student_id), assignForm.seat_number)
                      .then(() => {
                        setMsg({ tone: 'pass', text: 'Candidate assigned to session.' });
                        return loadAll();
                      })
                      .catch((err) => setMsg({ tone: 'fail', text: err.message }));
                  }}
                  className="gp-card p-5 space-y-3"
                >
                  <h2 className="text-sm font-semibold text-foreground">Assign Candidate to Session</h2>
                  <select value={assignForm.session_id} onChange={(e) => setAssignForm({ ...assignForm, session_id: e.target.value })} className="gp-input w-full px-3 py-1.5 text-xs">
                    {sessions.map((s) => (
                      <option key={s.id} value={s.id}>{s.session_code} · {s.room_code}</option>
                    ))}
                  </select>
                  <select value={assignForm.student_id} onChange={(e) => setAssignForm({ ...assignForm, student_id: e.target.value })} className="gp-input w-full px-3 py-1.5 text-xs">
                    {students.map((st) => (
                      <option key={st.id} value={st.id}>{st.candidate_code} · {st.full_name}</option>
                    ))}
                  </select>
                  <input required placeholder="Seat Number" value={assignForm.seat_number} onChange={(e) => setAssignForm({ ...assignForm, seat_number: e.target.value })} className="gp-input w-full px-3 py-1.5 text-xs" />
                  <button type="submit" className="rounded-lg bg-emerald-700 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 cursor-pointer">
                    Assign Seat
                  </button>
                </form>
              </div>
            </div>
          }
        />

        <Route
          path="packages"
          element={
            <div className="space-y-5">
              <div className="gp-card overflow-hidden">
                <div className="border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
                  Assigned Papers for {overview?.centre.code} ({assignedPapers.length})
                </div>
                <Table containerClassName="max-h-96 overflow-y-auto" className="text-xs">
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Paper Code</TableHead>
                      <TableHead>Exam / Bank</TableHead>
                      <TableHead>Lifecycle Status</TableHead>
                      <TableHead>Merkle Leaf</TableHead>
                      <TableHead>Release Status</TableHead>
                      <TableHead className="text-right">Details</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {assignedPapers.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                          No papers assigned to this centre yet.
                        </TableCell>
                      </TableRow>
                    ) : (
                      assignedPapers.map((cp) => (
                        <TableRow key={cp.paper_id}>
                          <TableCell className="font-mono font-semibold text-foreground">{cp.paper_code}</TableCell>
                          <TableCell className="font-mono text-muted-foreground">{cp.exam_code} · {cp.bank_version}</TableCell>
                          <TableCell>
                            <StatusBadge
                              size="sm"
                              status={mapStatusVariant(cp.lifecycle_status)}
                              label={cp.lifecycle_status}
                            />
                          </TableCell>
                          <TableCell className="font-mono text-muted-foreground">
                            {cp.merkle_leaf_hash ? `${cp.merkle_leaf_hash.slice(0, 12)}…` : 'Unregistered'}
                          </TableCell>
                          <TableCell>
                            <StatusBadge
                              size="sm"
                              status={mapStatusVariant(cp.release_status ?? 'pending')}
                              label={(cp.release_status ?? 'pending').toUpperCase()}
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
                                  <DialogTitle>Assigned Paper {cp.paper_code}</DialogTitle>
                                  <DialogDescription>
                                    Centre {overview?.centre.code} · Exam {cp.exam_code}
                                  </DialogDescription>
                                </DialogHeader>
                                <div className="space-y-3 text-xs">
                                  <div className="grid grid-cols-2 gap-3">
                                    <div className="rounded-lg border border-border p-3">
                                      <div className="text-muted-foreground">Bank Version</div>
                                      <div className="mt-1 font-mono font-semibold text-foreground">{cp.bank_version}</div>
                                    </div>
                                    <div className="rounded-lg border border-border p-3">
                                      <div className="text-muted-foreground">Release Custody</div>
                                      <div className="mt-1 font-mono font-semibold text-foreground">{cp.release_status ?? 'pending'}</div>
                                    </div>
                                  </div>
                                  <div className="rounded-lg border border-border bg-muted/60 p-3 font-mono text-[11px]">
                                    <div className="text-muted-foreground">Merkle Leaf Hash</div>
                                    <div className="mt-1 break-all text-foreground">{cp.merkle_leaf_hash ?? 'Unregistered'}</div>
                                  </div>
                                </div>
                              </DialogContent>
                            </Dialog>
                          </TableCell>
                        </TableRow>
                      ))
                    )}
                  </TableBody>
                </Table>
              </div>

              <div className="gp-card overflow-hidden">
                <div className="border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
                  Centre Encrypted Packages ({packages.length})
                </div>
                <Table containerClassName="max-h-96 overflow-y-auto" className="text-xs">
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Package Code</TableHead>
                      <TableHead>Encryption</TableHead>
                      <TableHead>Signature</TableHead>
                      <TableHead>Integrity</TableHead>
                      <TableHead className="text-right">Action</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {packages.map((p) => (
                      <TableRow key={p.id}>
                        <TableCell className="font-mono text-foreground">{p.package_code}</TableCell>
                        <TableCell>
                          <StatusBadge
                            size="sm"
                            status={mapStatusVariant(p.encryption_status)}
                            label={p.encryption_status}
                          />
                        </TableCell>
                        <TableCell>
                          <StatusBadge
                            size="sm"
                            status={p.signature_status === 'verified' ? 'success' : 'failed'}
                            label={p.signature_status}
                          />
                        </TableCell>
                        <TableCell>
                          <StatusBadge
                            size="sm"
                            status={p.integrity_status === 'verified' ? 'success' : 'failed'}
                            label={p.integrity_status}
                          />
                        </TableCell>
                        <TableCell className="text-right">
                          <Button size="sm" onClick={() => void handleVerifyPkg(p.id)}>
                            Verify Hash &amp; Sig
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>

              <div className="gp-card overflow-hidden">
                <div className="border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
                  Offline SMS &amp; QR Release Capsules ({smsCapsules.length})
                </div>
                <Table containerClassName="max-h-72 overflow-y-auto" className="text-xs">
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Capsule</TableHead>
                      <TableHead>Paper / Epoch</TableHead>
                      <TableHead>Size / Status</TableHead>
                      <TableHead className="text-right">Action</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {smsCapsules.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={4} className="px-4 py-5 text-center text-muted-foreground">
                          No offline SMS release capsules issued to this centre yet.
                        </TableCell>
                      </TableRow>
                    ) : (
                      smsCapsules.map((cap) => (
                        <TableRow key={cap.id}>
                          <TableCell className="font-mono font-semibold text-foreground">
                            {cap.capsule_code}
                          </TableCell>
                          <TableCell className="font-mono text-muted-foreground">
                            Paper #{cap.paper_id} v{cap.paper_version} · Epoch #{cap.epoch}
                          </TableCell>
                          <TableCell>
                            <StatusBadge
                              size="sm"
                              status={
                                cap.delivery_status === 'revoked'
                                  ? 'failed'
                                  : cap.centre_acknowledged
                                    ? 'success'
                                    : 'pending'
                              }
                              label={
                                cap.centre_acknowledged
                                  ? `Ack (${cap.capsule_byte_length} B)`
                                  : `${cap.delivery_status} (${cap.capsule_byte_length} B)`
                              }
                            />
                          </TableCell>
                          <TableCell className="text-right">
                            {!cap.centre_acknowledged && cap.delivery_status !== 'revoked' ? (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={async () => {
                                  await centreApi.acknowledgeCapsule(cap.id, `${overview?.centre.code ?? 'CTR'}-AGENT`);
                                  setMsg({ tone: 'pass', text: `Acknowledged SMS capsule ${cap.capsule_code}.` });
                                  await loadAll();
                                }}
                              >
                                Acknowledge Delivery
                              </Button>
                            ) : (
                              <span className="font-mono text-[11px] text-muted-foreground">
                                {cap.delivery_status === 'revoked' ? 'Revoked' : 'Acknowledged'}
                              </span>
                            )}
                          </TableCell>
                        </TableRow>
                      ))
                    )}
                  </TableBody>
                </Table>
              </div>

              {/* Stage 7: Two-Person Unlock Co-Signing & Silent Duress PIN */}
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    setMsg(null);
                    try {
                      const res = await centreApi.initiateCosignUnlock({
                        exam_id: Number(cosignForm.exam_id),
                        paper_id: Number(cosignForm.paper_id),
                        paper_version: Number(cosignForm.paper_version || 1),
                        pin_or_password: cosignForm.pin_or_password,
                      });
                      setCosignForm((p) => ({ ...p, pin_or_password: '' }));
                      setMsg({
                        tone: 'pass',
                        text: `Unlock co-sign session ${res.session_code} initiated. Awaiting assigned Invigilator approval.`,
                      });
                      await loadAll();
                    } catch (err) {
                      setMsg({ tone: 'fail', text: err instanceof Error ? err.message : 'Unable to initiate co-sign session.' });
                    }
                  }}
                  className="gp-card p-5 space-y-3"
                >
                  <div className="text-sm font-semibold text-foreground">
                    Initiate Two-Person Unlock Co-Sign ({cosignSessions.length})
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Requires both CENTRE_ADMIN authentication and assigned INVIGILATOR co-sign before offline or local capsule unlock.
                  </p>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                    <input
                      required
                      placeholder="Exam ID"
                      value={cosignForm.exam_id}
                      onChange={(e) => setCosignForm({ ...cosignForm, exam_id: e.target.value })}
                      className="gp-input px-3 py-1.5 text-xs"
                    />
                    <input
                      required
                      placeholder="Paper ID"
                      value={cosignForm.paper_id}
                      onChange={(e) => setCosignForm({ ...cosignForm, paper_id: e.target.value })}
                      className="gp-input px-3 py-1.5 text-xs"
                    />
                    <input
                      required
                      type="password"
                      placeholder="Admin Password / PIN"
                      value={cosignForm.pin_or_password}
                      onChange={(e) => setCosignForm({ ...cosignForm, pin_or_password: e.target.value })}
                      className="gp-input px-3 py-1.5 text-xs"
                    />
                  </div>
                  <button type="submit" className="gp-btn-primary px-3 py-1.5 text-xs cursor-pointer">
                    Initiate Unlock Session
                  </button>
                  {cosignSessions.slice(0, 4).map((cs) => (
                    <div key={cs.session_code} className="flex items-center justify-between rounded-md border border-border px-3 py-2 text-xs">
                      <span className="font-mono font-semibold text-foreground">{cs.session_code}</span>
                      <div className="flex items-center gap-2">
                        <StatusBadge size="sm" status={mapStatusVariant(cs.status)} label={cs.status.toUpperCase()} />
                        {cs.cosign_bundle && (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              void navigator.clipboard.writeText(JSON.stringify(cs.cosign_bundle));
                              setMsg({ tone: 'pass', text: `Copied offline co-sign bundle for ${cs.session_code}.` });
                            }}
                          >
                            Copy Bundle
                          </Button>
                        )}
                      </div>
                    </div>
                  ))}
                </form>

                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    setMsg(null);
                    try {
                      await centreApi.setDuressPin(duressPinInput);
                      setDuressPinInput('');
                      setMsg({ tone: 'pass', text: 'Duress PIN stored cleanly using scrypt.' });
                    } catch (err) {
                      setMsg({ tone: 'fail', text: err instanceof Error ? err.message : 'Unable to save duress PIN.' });
                    }
                  }}
                  className="gp-card p-5 space-y-3"
                >
                  <div className="text-sm font-semibold text-foreground">Emergency Duress PIN Configuration</div>
                  <p className="text-xs text-muted-foreground">
                    Configure an alternate emergency PIN (at least 6 characters, distinct from your login password) stored strictly as a salted scrypt hash.
                  </p>
                  <input
                    required
                    minLength={6}
                    type="password"
                    placeholder="New Duress PIN (min 6 chars)"
                    value={duressPinInput}
                    onChange={(e) => setDuressPinInput(e.target.value)}
                    className="gp-input w-full px-3 py-1.5 text-xs"
                  />
                  <button type="submit" className="gp-btn-primary px-3 py-1.5 text-xs cursor-pointer">
                    Save Duress PIN
                  </button>
                </form>
              </div>
            </div>
          }
        />

        <Route
          path="devices"
          element={
            <div className="space-y-5">
              <div className="gp-card flex items-center justify-between p-4">
                <div className="text-xs text-foreground/90">
                  Offline Sync & Heartbeat Verification for {overview?.centre.code}
                </div>
                <button
                  type="button"
                  onClick={() => void centreApi.triggerSync().then(loadAll)}
                  className="gp-btn-primary px-3 py-1.5 text-xs cursor-pointer"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Sync Heartbeat Now
                </button>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void centreApi.createDevice(devForm).then(() => {
                    setDevForm({ device_code: '', device_type: 'proctor_terminal', hostname: '', ip_address: '10.10.1.50' });
                    return loadAll();
                  });
                }}
                className="gp-card p-5 space-y-3"
              >
                <div className="text-sm font-semibold text-foreground">Register Local Server / Workstation</div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                  <input required placeholder="Device Code" value={devForm.device_code} onChange={(e) => setDevForm({ ...devForm, device_code: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <select value={devForm.device_type} onChange={(e) => setDevForm({ ...devForm, device_type: e.target.value })} className="gp-input px-3 py-1.5 text-xs">
                    <option value="local_server">local_server</option>
                    <option value="proctor_terminal">proctor_terminal</option>
                    <option value="student_workstation">student_workstation</option>
                  </select>
                  <input required placeholder="Hostname" value={devForm.hostname} onChange={(e) => setDevForm({ ...devForm, hostname: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                  <input required placeholder="LAN IP" value={devForm.ip_address} onChange={(e) => setDevForm({ ...devForm, ip_address: e.target.value })} className="gp-input px-3 py-1.5 text-xs" />
                </div>
                <button type="submit" className="gp-btn-primary px-4 py-1.5 text-xs cursor-pointer">
                  Register Device
                </button>
              </form>
              <div className="gp-card overflow-hidden">
                <Table containerClassName="max-h-96 overflow-y-auto" className="text-xs">
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Code</TableHead>
                      <TableHead>Type</TableHead>
                      <TableHead>Hostname / IP</TableHead>
                      <TableHead>Status</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {devices.map((d) => (
                      <TableRow key={d.id}>
                        <TableCell className="font-mono text-foreground">{d.device_code}</TableCell>
                        <TableCell className="font-mono text-muted-foreground">{d.device_type}</TableCell>
                        <TableCell className="font-mono text-muted-foreground">{d.hostname} ({d.ip_address})</TableCell>
                        <TableCell>
                          <StatusBadge
                            size="sm"
                            status={
                              d.status === 'online'
                                ? 'success'
                                : d.status === 'offline'
                                  ? 'expired'
                                  : 'pending'
                            }
                            label={d.status.toUpperCase()}
                          />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </div>
          }
        />

        <Route
          path="sentinel"
          element={
            <div className="space-y-6">
              <CorbelPageHeader
                eyebrow="Centre Storage Security Telemetry (Read-Only)"
                title={`VAYRON Sentinel · ${overview?.centre.code ?? user.centre_code ?? 'Centre'}`}
                description="Endpoint storage integrity, agent heartbeat, offline synchronization health, warnings, and active security escalations scoped strictly to your centre."
                badge={
                  sentinelStatus ? (
                    <StatusBadge
                      status={
                        sentinelStatus.agent_status === 'healthy'
                          ? 'success'
                          : sentinelStatus.agent_status === 'flagged'
                            ? 'failed'
                            : sentinelStatus.agent_status === 'offline'
                              ? 'expired'
                              : 'pending'
                      }
                      label={`Agent: ${sentinelStatus.agent_status.toUpperCase()}`}
                    />
                  ) : undefined
                }
                actions={
                  <Button type="button" variant="outline" size="sm" onClick={() => void loadAll()}>
                    <RefreshCw className="h-3.5 w-3.5" />
                    Refresh Telemetry
                  </Button>
                }
              />

              {sentinelStatus ? (
                <>
                  <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
                    <CorbelMetricCard label="Monitoring Agents" value={sentinelStatus.registered_agents} />
                    <CorbelMetricCard
                      label="Last Heartbeat"
                      value={
                        sentinelStatus.last_heartbeat_at
                          ? new Date(sentinelStatus.last_heartbeat_at).toLocaleTimeString()
                          : 'Never'
                      }
                    />
                    <CorbelMetricCard
                      label="Last Sync"
                      value={
                        sentinelStatus.last_sync_at
                          ? new Date(sentinelStatus.last_sync_at).toLocaleTimeString()
                          : 'Pending'
                      }
                    />
                    <CorbelMetricCard label="Security Warnings" value={sentinelStatus.warnings_count} />
                    <CorbelMetricCard
                      surface={sentinelStatus.critical_alerts_count > 0 ? 'accent' : 'default'}
                      label="Critical Alerts"
                      value={sentinelStatus.critical_alerts_count}
                    />
                  </div>

                  {(sentinelStatus.centre_quarantined ||
                    (sentinelStatus.lockdown_notifications?.length ?? 0) > 0) && (
                    <div className="gp-card border-destructive/30 bg-destructive/5 p-5 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 text-sm font-semibold text-destructive">
                          <AlertTriangle className="h-4 w-4" />
                          <span>VAYRON Lockdown — Containment &amp; Operational Instructions</span>
                        </div>
                        {sentinelStatus.centre_quarantined && (
                          <StatusBadge status="failed" label="Centre Quarantined" size="sm" />
                        )}
                      </div>
                      {sentinelStatus.centre_quarantined && sentinelStatus.centre_quarantine_reason && (
                        <p className="text-xs text-destructive">
                          Quarantine Active: {sentinelStatus.centre_quarantine_reason}
                        </p>
                      )}
                      <div className="space-y-2">
                        {sentinelStatus.lockdown_notifications?.map((ln) => (
                          <div
                            key={ln.request_code}
                            className="rounded-lg border border-destructive/20 bg-background p-3 text-xs space-y-1"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-mono font-semibold text-foreground">
                                Paper #{ln.affected_paper_id} ({ln.paper_code ?? '—'}) v
                                {ln.paper_version} · {ln.incident_code ?? ln.request_code}
                              </span>
                              <StatusBadge
                                size="sm"
                                status={ln.version_status === 'revoked' ? 'failed' : 'pending'}
                                label={`${ln.version_status.toUpperCase()} · ${ln.containment_status}`}
                              />
                            </div>
                            <p className="text-foreground">{ln.operational_instructions}</p>
                            <p className="font-mono text-[11px] text-muted-foreground">
                              Replacement Status: {ln.replacement_status}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {regenJobs.length > 0 && (
                    <div className="gp-card overflow-hidden">
                      <div className="flex items-center justify-between border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
                        <span>Replacement Papers &amp; Recovery ({regenJobs.length})</span>
                        <span className="font-mono text-[11px] font-normal text-muted-foreground">
                          Single-centre recovery status (cryptographic secrets remain isolated)
                        </span>
                      </div>
                      <Table className="text-xs">
                        <TableHeader>
                          <TableRow className="hover:bg-transparent">
                            <TableHead>Job / Paper</TableHead>
                            <TableHead>Versions</TableHead>
                            <TableHead>Trustees</TableHead>
                            <TableHead>Delivery &amp; Verification</TableHead>
                            <TableHead>Status</TableHead>
                            <TableHead className="text-right">Centre Action</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {regenJobs.map((rj) => (
                            <TableRow key={rj.id}>
                              <TableCell>
                                <div className="font-mono font-semibold text-foreground">{rj.job_code}</div>
                                <div className="font-mono text-[11px] text-muted-foreground">
                                  {rj.paper_code ?? `Paper #${rj.original_paper_id}`}
                                </div>
                              </TableCell>
                              <TableCell className="font-mono text-[11px] text-muted-foreground">
                                v{rj.original_version_number} ({rj.original_version_status ?? 'revoked'}) →{' '}
                                {rj.replacement_version_number ? `v${rj.replacement_version_number}` : '—'}
                              </TableCell>
                              <TableCell className="font-mono text-[11px] text-foreground">
                                {rj.trustee_approvals_count}/{rj.trustee_quorum_required} ({rj.approval_status})
                              </TableCell>
                              <TableCell className="font-mono text-[11px] text-muted-foreground">
                                <div>Del: {rj.delivery_status}</div>
                                <div>Ack: {rj.verification_status}</div>
                                {rj.is_offline_centre && rj.offline_contingency_note && (
                                  <div className="text-[10px] text-amber-700 dark:text-amber-400">
                                    Offline: out-of-band sync required
                                  </div>
                                )}
                              </TableCell>
                              <TableCell>
                                <StatusBadge
                                  size="sm"
                                  status={
                                    rj.overall_status === 'active' || rj.overall_status === 'ready_for_activation'
                                      ? 'success'
                                      : rj.overall_status === 'failed'
                                        ? 'failed'
                                        : 'pending'
                                  }
                                  label={rj.overall_status.replace(/_/g, ' ')}
                                />
                              </TableCell>
                              <TableCell className="text-right space-x-2">
                                {rj.approval_status === 'approved' && rj.delivery_status === 'pending' && (
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    disabled={ackBusy}
                                    onClick={async () => {
                                      setAckBusy(true);
                                      setMsg(null);
                                      try {
                                        await centreApi.deliverRegenerationJob(rj.id);
                                        setMsg({
                                          tone: 'pass',
                                          text: rj.is_offline_centre
                                            ? `Offline contingency recorded for ${rj.job_code}. Reconnect centre before acknowledgement.`
                                            : `Replacement package for ${rj.job_code} delivered.`,
                                        });
                                        await loadAll();
                                      } catch (e) {
                                        setMsg({ tone: 'fail', text: (e as Error).message });
                                      } finally {
                                        setAckBusy(false);
                                      }
                                    }}
                                  >
                                    {rj.is_offline_centre ? 'Export Offline' : 'Receive Package'}
                                  </Button>
                                )}
                                {rj.delivery_status === 'delivered' && rj.verification_status !== 'verified' && (
                                  <Button
                                    type="button"
                                    size="sm"
                                    onClick={() => {
                                      setAckJob(rj);
                                      setAckForm({
                                        device_uid: '',
                                        observed_package_hash: rj.replacement_package_hash ?? '',
                                        nonce: `ack-${Date.now()}`,
                                        ack_signature_b64: '',
                                      });
                                    }}
                                  >
                                    Submit Signed Ack
                                  </Button>
                                )}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  )}

                  <div className="gp-card overflow-hidden">
                    <div className="flex items-center justify-between border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
                      <span>Centre Security Incidents ({sentinelStatus.incidents.length})</span>
                      <span className="font-mono text-[11px] font-normal text-muted-foreground">
                        Managed by Central Super Admin Security Operations
                      </span>
                    </div>
                    {sentinelStatus.incidents.length === 0 ? (
                      <div className="p-6 text-center text-xs text-muted-foreground">
                        <ShieldCheck className="mx-auto mb-2 h-6 w-6 text-emerald-600 dark:text-emerald-400" />
                        No active or historical VAYRON Sentinel incidents reported for this centre.
                      </div>
                    ) : (
                      <Table className="text-xs">
                        <TableHeader>
                          <TableRow className="hover:bg-transparent">
                            <TableHead>Incident</TableHead>
                            <TableHead>Affected Paper / Version</TableHead>
                            <TableHead>Escalation</TableHead>
                            <TableHead>Severity</TableHead>
                            <TableHead>Status</TableHead>
                            <TableHead>Last Seen</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {sentinelStatus.incidents.map((inc) => (
                            <TableRow key={inc.id}>
                              <TableCell>
                                <div className="font-mono font-semibold text-foreground">{inc.incident_code}</div>
                                <div className="text-[11px] text-muted-foreground">{inc.title}</div>
                              </TableCell>
                              <TableCell className="font-mono text-muted-foreground">
                                {inc.paper_code ? `${inc.paper_code} (v${inc.paper_version ?? 1})` : 'Centre Vault'}
                              </TableCell>
                              <TableCell className="font-mono text-[11px] text-foreground">
                                {inc.escalation_label.replace(/_/g, ' ')} ({inc.event_count} events)
                              </TableCell>
                              <TableCell>
                                <StatusBadge
                                  size="sm"
                                  status={inc.severity === 'critical' ? 'failed' : inc.severity === 'high' ? 'pending' : 'in_review'}
                                  label={inc.severity}
                                />
                              </TableCell>
                              <TableCell>
                                <StatusBadge
                                  size="sm"
                                  status={inc.status === 'resolved' ? 'success' : inc.status === 'open' ? 'failed' : 'in_review'}
                                  label={inc.status}
                                />
                              </TableCell>
                              <TableCell className="font-mono text-[11px] text-muted-foreground">
                                {new Date(inc.last_seen_at).toLocaleString()}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </div>

                  <div className="gp-card overflow-hidden">
                    <div className="border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
                      Recent Centre Security Events ({sentinelStatus.recent_events.length})
                    </div>
                    {sentinelStatus.recent_events.length === 0 ? (
                      <div className="p-6 text-center text-xs text-muted-foreground">
                        No security events recorded for this centre yet.
                      </div>
                    ) : (
                      <Table containerClassName="max-h-80 overflow-y-auto" className="text-xs">
                        <TableHeader>
                          <TableRow className="hover:bg-transparent">
                            <TableHead>Event ID</TableHead>
                            <TableHead>Type</TableHead>
                            <TableHead>Paper / Ver</TableHead>
                            <TableHead>Severity</TableHead>
                            <TableHead>Sync Status</TableHead>
                            <TableHead>Timestamp</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {sentinelStatus.recent_events.map((ev) => (
                            <TableRow key={ev.event_id}>
                              <TableCell className="font-mono text-foreground">{ev.event_id.slice(0, 8)}… #{ev.sequence_number}</TableCell>
                              <TableCell>
                                <div className="font-medium text-foreground">{ev.event_type.replace(/_/g, ' ')}</div>
                                <div className="text-[11px] text-muted-foreground">{ev.description}</div>
                              </TableCell>
                              <TableCell className="font-mono text-muted-foreground">
                                {ev.paper_code ? `${ev.paper_code} v${ev.paper_version ?? 1}` : '—'}
                              </TableCell>
                              <TableCell>
                                <StatusBadge
                                  size="sm"
                                  status={ev.severity === 'critical' ? 'failed' : ev.severity === 'high' ? 'pending' : ev.severity === 'info' ? 'expired' : 'in_review'}
                                  label={ev.severity}
                                />
                              </TableCell>
                              <TableCell className="font-mono text-[11px] text-muted-foreground">
                                {ev.synchronization_status}
                              </TableCell>
                              <TableCell className="font-mono text-[11px] text-muted-foreground">
                                {new Date(ev.timestamp).toLocaleString()}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </div>
                </>
              ) : (
                <div className="gp-card p-8 text-center text-xs text-muted-foreground">
                  Loading VAYRON Sentinel telemetry…
                </div>
              )}
            </div>
          }
        />

        <Route
          path="incidents"
          element={
            <div className="space-y-5">
              <div className="gp-card p-5 space-y-3">
                <h2 className="text-sm font-semibold text-foreground">Centre Incidents ({incidents.length})</h2>
                {incidents.map((inc) => (
                  <div key={inc.id} className="flex items-center justify-between rounded-lg border border-border bg-muted/60 p-3 text-xs">
                    <div>
                      <div className="font-mono font-semibold text-foreground">{inc.incident_code} · {inc.title}</div>
                      <div className="text-muted-foreground">{inc.description}</div>
                    </div>
                    {inc.status !== 'resolved' && (
                      <button
                        type="button"
                        onClick={() =>
                          setConfirmAction({
                            kind: 'resolve_incident',
                            id: inc.id,
                            incidentCode: inc.incident_code,
                            title: inc.title,
                          })
                        }
                        className="rounded-lg bg-emerald-700 px-2.5 py-1 text-white hover:bg-emerald-800 cursor-pointer"
                      >
                        Resolve
                      </button>
                    )}
                  </div>
                ))}
              </div>
              <div className="gp-card p-5 space-y-2 text-xs">
                <h2 className="text-sm font-semibold text-foreground">Centre Audit Log</h2>
                {audit.map((a) => (
                  <div key={a.id} className="flex justify-between border-b border-border/70 py-1.5 font-mono text-foreground/90">
                    <span>@{a.actor_username} · {a.action}</span>
                    <span className="text-muted-foreground">{new Date(a.created_at).toLocaleString()}</span>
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
          confirmAction?.kind === 'toggle_invigilator'
            ? confirmAction.isActive
              ? `Suspend invigilator ${confirmAction.code}?`
              : `Activate invigilator ${confirmAction.code}?`
            : confirmAction?.kind === 'resolve_incident'
              ? `Mark incident ${confirmAction.incidentCode} as resolved?`
              : ''
        }
        description={
          confirmAction?.kind === 'toggle_invigilator'
            ? confirmAction.isActive
              ? `Suspending ${confirmAction.fullName} revokes room proctoring access for this centre.`
              : `Activating ${confirmAction.fullName} restores proctor portal access.`
            : confirmAction?.kind === 'resolve_incident'
              ? `Incident "${confirmAction.title}" will be recorded as resolved in the centre audit log.`
              : ''
        }
        confirmLabel={
          confirmAction?.kind === 'toggle_invigilator'
            ? confirmAction.isActive
              ? 'Suspend Invigilator'
              : 'Activate Invigilator'
            : 'Mark Resolved'
        }
        tone={
          confirmAction?.kind === 'toggle_invigilator' && confirmAction.isActive
            ? 'destructive'
            : 'default'
        }
        onConfirm={async () => {
          if (!confirmAction) return;
          if (confirmAction.kind === 'toggle_invigilator') {
            await centreApi.toggleInvigilator(
              confirmAction.id,
              confirmAction.isActive ? 'suspend' : 'activate',
            );
            await loadAll();
          } else if (confirmAction.kind === 'resolve_incident') {
            await centreApi.updateIncident(confirmAction.id, 'resolved');
            await loadAll();
          }
        }}
      />

      <Dialog open={Boolean(ackJob)} onOpenChange={(open) => !open && setAckJob(null)}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle className="font-mono text-sm">
              Signed Receipt Acknowledgement — {ackJob?.job_code}
            </DialogTitle>
            <DialogDescription>
              Submit an Ed25519 centre-agent receipt acknowledgement bound to the replacement
              package hash, Merkle root, and fresh nonce.
            </DialogDescription>
          </DialogHeader>
          <form
            className="space-y-3 text-xs"
            onSubmit={async (e) => {
              e.preventDefault();
              if (!ackJob) return;
              setAckBusy(true);
              setMsg(null);
              try {
                await centreApi.acknowledgeRegenerationJob(ackJob.id, ackForm);
                setAckJob(null);
                setMsg({
                  tone: 'pass',
                  text: `Verified signed centre acknowledgement for ${ackJob.job_code}. Ready for Super Admin activation.`,
                });
                await loadAll();
              } catch (err) {
                setMsg({ tone: 'fail', text: (err as Error).message });
              } finally {
                setAckBusy(false);
              }
            }}
          >
            <div className="space-y-1">
              <label className="font-medium text-foreground">Enrolled Sentinel Device UID</label>
              <input
                type="text"
                required
                value={ackForm.device_uid}
                onChange={(e) => setAckForm((f) => ({ ...f, device_uid: e.target.value }))}
                placeholder="e.g. SENTINEL-DEV-001"
                className="gp-input w-full font-mono"
              />
            </div>
            <div className="space-y-1">
              <label className="font-medium text-foreground">Observed Package SHA-256</label>
              <input
                type="text"
                required
                value={ackForm.observed_package_hash}
                onChange={(e) =>
                  setAckForm((f) => ({ ...f, observed_package_hash: e.target.value }))
                }
                className="gp-input w-full font-mono"
              />
            </div>
            <div className="space-y-1">
              <label className="font-medium text-foreground">Replay-Protected Nonce</label>
              <input
                type="text"
                required
                value={ackForm.nonce}
                onChange={(e) => setAckForm((f) => ({ ...f, nonce: e.target.value }))}
                className="gp-input w-full font-mono"
              />
            </div>
            <div className="space-y-1">
              <label className="font-medium text-foreground">Ed25519 Signature (Base64)</label>
              <textarea
                rows={3}
                required
                value={ackForm.ack_signature_b64}
                onChange={(e) => setAckForm((f) => ({ ...f, ack_signature_b64: e.target.value }))}
                placeholder="Base64 Ed25519 signature over GHOST-REGEN-ACK-V1"
                className="gp-input w-full font-mono"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setAckJob(null)}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={ackBusy}>
                {ackBusy ? 'Verifying…' : 'Verify & Acknowledge'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </PortalShell>
  );
}
