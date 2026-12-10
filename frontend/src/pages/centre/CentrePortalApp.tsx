import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Building2,
  CalendarClock,
  GraduationCap,
  Lock,
  RefreshCw,
  Server,
  UserCheck,
  Users,
} from 'lucide-react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { centreApi } from '../../api/authClient';
import { AccountProfileView } from '../../components/AccountProfileView';
import { PortalShell } from '../../components/PortalShell';
import { StatusBadge } from '../../components/StatusBadge';
import type { DatabaseHealthState } from '../../types/api';
import type { AuthenticatedUser, CentreOverview } from '../../types/rbac';

interface CentrePortalAppProps {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  onLogout: () => void;
  onRefreshUser: () => Promise<void>;
}

const CENTRE_NAV = [
  { to: '/centre/overview', label: 'Centre Overview', icon: Building2 },
  { to: '/centre/invigilators', label: 'Invigilators', icon: Users },
  { to: '/centre/students', label: 'Candidates & Students', icon: GraduationCap },
  { to: '/centre/sessions', label: 'Sessions & Rosters', icon: CalendarClock },
  { to: '/centre/packages', label: 'Encrypted Packages', icon: Lock },
  { to: '/centre/devices', label: 'Devices & Sync', icon: Server },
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
  const [incidents, setIncidents] = useState<any[]>([]);
  const [audit, setAudit] = useState<any[]>([]);
  const [msg, setMsg] = useState<{ tone: 'pass' | 'fail'; text: string } | null>(null);

  // Quick forms
  const [invForm, setInvForm] = useState({ username: '', email: '', full_name: '', password: '', assigned_room: 'HALL-A' });
  const [stuForm, setStuForm] = useState({ username: '', email: '', full_name: '', password: '' });
  const [sessForm, setSessForm] = useState({ exam_id: '', title: '', room_code: 'HALL-A', duration_minutes: 120 });
  const [assignForm, setAssignForm] = useState({ session_id: '', student_id: '', seat_number: 'S-010' });
  const [devForm, setDevForm] = useState({ device_code: '', device_type: 'proctor_terminal', hostname: '', ip_address: '10.10.1.50' });

  const loadAll = useCallback(async () => {
    const [ov, inv, st, ex, se, dv, pk, inc, au] = await Promise.all([
      centreApi.getOverview(),
      centreApi.listInvigilators(),
      centreApi.listStudents(),
      centreApi.listExams(),
      centreApi.listSessions(),
      centreApi.listDevices(),
      centreApi.listPackages(),
      centreApi.listIncidents(),
      centreApi.listAudit(),
    ]);
    setOverview(ov);
    setInvigilators(inv);
    setStudents(st);
    setExams(ex);
    setSessions(se);
    setDevices(dv);
    setPackages(pk);
    setIncidents(inc);
    setAudit(au);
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

  return (
    <PortalShell
      portalTitle="Centre Operations"
      roleLabel="ROLE: CENTRE_ADMIN"
      scopeBadge={overview?.centre.code ?? user.centre_code ?? 'CENTRE'}
      navItems={CENTRE_NAV}
      user={user}
      dbState={dbState}
      notificationsCount={overview?.metrics.open_incidents ?? 0}
      onLogout={onLogout}
    >
      {msg && (
        <div
          className={`mb-4 rounded border px-4 py-2.5 text-xs font-medium ${
            msg.tone === 'pass'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
              : 'border-red-200 bg-red-50 text-red-800'
          }`}
        >
          {msg.text}
        </div>
      )}

      <Routes>
        <Route index element={<Navigate to="/centre/overview" replace />} />
        <Route
          path="overview"
          element={
            overview && (
              <div className="space-y-6">
                <div>
                  <h1 className="text-2xl font-semibold text-slate-900">
                    {overview.centre.code} · {overview.centre.name}
                  </h1>
                  <p className="text-sm text-slate-600">
                    {overview.centre.city}, {overview.centre.region} · Mode:{' '}
                    <span className="font-mono font-semibold uppercase">
                      {overview.centre.connectivity_mode}
                    </span>{' '}
                    · Capacity {overview.centre.capacity}
                  </p>
                </div>

                <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
                  {[
                    ['Invigilators', overview.metrics.invigilators],
                    ['Students', overview.metrics.students],
                    ['Exam Sessions', overview.metrics.sessions],
                    ['Devices', overview.metrics.devices],
                    ['Packages Ready', `${overview.metrics.packages_verified}/${overview.metrics.packages}`],
                    ['Open Incidents', overview.metrics.open_incidents],
                  ].map(([k, v]) => (
                    <div key={String(k)} className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                      <div className="text-xs text-slate-500">{k}</div>
                      <div className="mt-1 font-mono text-xl font-semibold text-slate-900">{v}</div>
                    </div>
                  ))}
                </div>

                <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 text-xs space-y-2">
                  <div className="font-semibold text-slate-900">Release & Package Status</div>
                  <div className="font-mono text-slate-700">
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
                className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3"
              >
                <h2 className="text-sm font-semibold text-slate-900">Provision Centre Invigilator</h2>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-5">
                  <input required placeholder="Username" value={invForm.username} onChange={(e) => setInvForm({ ...invForm, username: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <input required type="email" placeholder="Email" value={invForm.email} onChange={(e) => setInvForm({ ...invForm, email: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <input required placeholder="Full Name" value={invForm.full_name} onChange={(e) => setInvForm({ ...invForm, full_name: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <input required type="password" placeholder="Password (8+)" value={invForm.password} onChange={(e) => setInvForm({ ...invForm, password: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <input placeholder="Room (e.g. HALL-A)" value={invForm.assigned_room} onChange={(e) => setInvForm({ ...invForm, assigned_room: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                </div>
                <button type="submit" className="rounded bg-[#0D1B2A] px-4 py-1.5 text-xs font-semibold text-white cursor-pointer">
                  Add Invigilator
                </button>
              </form>

              <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-hidden">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-2.5">Code</th>
                      <th className="px-4 py-2.5">Name / Username</th>
                      <th className="px-4 py-2.5">Room</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {invigilators.map((i) => (
                      <tr key={i.id}>
                        <td className="px-4 py-2 font-mono">{i.code}</td>
                        <td className="px-4 py-2">{i.full_name} (@{i.username})</td>
                        <td className="px-4 py-2 font-mono">{i.assigned_room}</td>
                        <td className="px-4 py-2">
                          <StatusBadge label={i.user_status.toUpperCase()} tone={i.is_active ? 'pass' : 'fail'} />
                        </td>
                        <td className="px-4 py-2">
                          <button
                            type="button"
                            onClick={() =>
                              void centreApi
                                .toggleInvigilator(i.id, i.is_active ? 'suspend' : 'activate')
                                .then(loadAll)
                            }
                            className="rounded border border-slate-300 px-2 py-1 text-[11px] cursor-pointer"
                          >
                            {i.is_active ? 'Suspend' : 'Activate'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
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
                className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3"
              >
                <h2 className="text-sm font-semibold text-slate-900">Register Centre Candidate / Student</h2>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                  <input required placeholder="Username" value={stuForm.username} onChange={(e) => setStuForm({ ...stuForm, username: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <input required type="email" placeholder="Email" value={stuForm.email} onChange={(e) => setStuForm({ ...stuForm, email: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <input required placeholder="Full Name" value={stuForm.full_name} onChange={(e) => setStuForm({ ...stuForm, full_name: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <input required type="password" placeholder="Password (8+)" value={stuForm.password} onChange={(e) => setStuForm({ ...stuForm, password: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                </div>
                <button type="submit" className="rounded bg-[#0D1B2A] px-4 py-1.5 text-xs font-semibold text-white cursor-pointer">
                  Register Candidate
                </button>
              </form>

              <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-hidden">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-2.5">Candidate Code</th>
                      <th className="px-4 py-2.5">Roll No</th>
                      <th className="px-4 py-2.5">Full Name</th>
                      <th className="px-4 py-2.5">Username</th>
                      <th className="px-4 py-2.5">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {students.map((st) => (
                      <tr key={st.id}>
                        <td className="px-4 py-2 font-mono">{st.candidate_code}</td>
                        <td className="px-4 py-2 font-mono">{st.roll_number}</td>
                        <td className="px-4 py-2">{st.full_name}</td>
                        <td className="px-4 py-2 font-mono">@{st.username}</td>
                        <td className="px-4 py-2">
                          <StatusBadge label={st.user_status.toUpperCase()} tone={st.is_active ? 'pass' : 'fail'} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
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
                  className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3"
                >
                  <h2 className="text-sm font-semibold text-slate-900">Create Examination Session</h2>
                  <select value={sessForm.exam_id} onChange={(e) => setSessForm({ ...sessForm, exam_id: e.target.value })} className="w-full rounded border border-slate-300 bg-white px-3 py-1.5 text-xs">
                    {exams.map((ex) => (
                      <option key={ex.id} value={ex.id}>{ex.code} · {ex.title}</option>
                    ))}
                  </select>
                  <input required placeholder="Session Title" value={sessForm.title} onChange={(e) => setSessForm({ ...sessForm, title: e.target.value })} className="w-full rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <input required placeholder="Room Code" value={sessForm.room_code} onChange={(e) => setSessForm({ ...sessForm, room_code: e.target.value })} className="w-full rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <button type="submit" className="rounded bg-[#0D1B2A] px-4 py-1.5 text-xs font-semibold text-white cursor-pointer">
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
                  className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3"
                >
                  <h2 className="text-sm font-semibold text-slate-900">Assign Candidate to Session</h2>
                  <select value={assignForm.session_id} onChange={(e) => setAssignForm({ ...assignForm, session_id: e.target.value })} className="w-full rounded border border-slate-300 bg-white px-3 py-1.5 text-xs">
                    {sessions.map((s) => (
                      <option key={s.id} value={s.id}>{s.session_code} · {s.room_code}</option>
                    ))}
                  </select>
                  <select value={assignForm.student_id} onChange={(e) => setAssignForm({ ...assignForm, student_id: e.target.value })} className="w-full rounded border border-slate-300 bg-white px-3 py-1.5 text-xs">
                    {students.map((st) => (
                      <option key={st.id} value={st.id}>{st.candidate_code} · {st.full_name}</option>
                    ))}
                  </select>
                  <input required placeholder="Seat Number" value={assignForm.seat_number} onChange={(e) => setAssignForm({ ...assignForm, seat_number: e.target.value })} className="w-full rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <button type="submit" className="rounded bg-emerald-700 px-4 py-1.5 text-xs font-semibold text-white cursor-pointer">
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
            <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-hidden">
              <div className="border-b border-slate-200 bg-slate-50 px-4 py-3 text-sm font-semibold text-slate-900">
                Centre Encrypted Packages ({packages.length})
              </div>
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-2.5">Package Code</th>
                    <th className="px-4 py-2.5">Encryption</th>
                    <th className="px-4 py-2.5">Signature</th>
                    <th className="px-4 py-2.5">Integrity</th>
                    <th className="px-4 py-2.5">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {packages.map((p) => (
                    <tr key={p.id}>
                      <td className="px-4 py-2 font-mono">{p.package_code}</td>
                      <td className="px-4 py-2 font-mono">{p.encryption_status}</td>
                      <td className="px-4 py-2"><StatusBadge label={p.signature_status} tone={p.signature_status === 'verified' ? 'pass' : 'fail'} /></td>
                      <td className="px-4 py-2"><StatusBadge label={p.integrity_status} tone={p.integrity_status === 'verified' ? 'pass' : 'fail'} /></td>
                      <td className="px-4 py-2">
                        <button type="button" onClick={() => void handleVerifyPkg(p.id)} className="rounded bg-[#0D1B2A] px-2.5 py-1 text-[11px] font-medium text-white cursor-pointer">
                          Verify Hash & Sig
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          }
        />

        <Route
          path="devices"
          element={
            <div className="space-y-5">
              <div className="flex items-center justify-between rounded-lg border border-[#E2E8F0] bg-white p-4">
                <div className="text-xs text-slate-700">
                  Offline Sync & Heartbeat Verification for {overview?.centre.code}
                </div>
                <button
                  type="button"
                  onClick={() => void centreApi.triggerSync().then(loadAll)}
                  className="inline-flex items-center gap-1.5 rounded bg-[#0D1B2A] px-3 py-1.5 text-xs font-medium text-white cursor-pointer"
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
                className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3"
              >
                <div className="text-sm font-semibold text-slate-900">Register Local Server / Workstation</div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                  <input required placeholder="Device Code" value={devForm.device_code} onChange={(e) => setDevForm({ ...devForm, device_code: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <select value={devForm.device_type} onChange={(e) => setDevForm({ ...devForm, device_type: e.target.value })} className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs">
                    <option value="local_server">local_server</option>
                    <option value="proctor_terminal">proctor_terminal</option>
                    <option value="student_workstation">student_workstation</option>
                  </select>
                  <input required placeholder="Hostname" value={devForm.hostname} onChange={(e) => setDevForm({ ...devForm, hostname: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <input required placeholder="LAN IP" value={devForm.ip_address} onChange={(e) => setDevForm({ ...devForm, ip_address: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                </div>
                <button type="submit" className="rounded bg-[#0D1B2A] px-4 py-1.5 text-xs font-semibold text-white cursor-pointer">
                  Register Device
                </button>
              </form>
              <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-hidden">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-2.5">Code</th>
                      <th className="px-4 py-2.5">Type</th>
                      <th className="px-4 py-2.5">Hostname / IP</th>
                      <th className="px-4 py-2.5">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {devices.map((d) => (
                      <tr key={d.id}>
                        <td className="px-4 py-2 font-mono">{d.device_code}</td>
                        <td className="px-4 py-2 font-mono">{d.device_type}</td>
                        <td className="px-4 py-2 font-mono">{d.hostname} ({d.ip_address})</td>
                        <td className="px-4 py-2"><StatusBadge label={d.status.toUpperCase()} tone={d.status === 'online' ? 'pass' : 'warn'} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          }
        />

        <Route
          path="incidents"
          element={
            <div className="space-y-5">
              <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3">
                <h2 className="text-sm font-semibold text-slate-900">Centre Incidents ({incidents.length})</h2>
                {incidents.map((inc) => (
                  <div key={inc.id} className="flex items-center justify-between rounded border border-slate-200 bg-slate-50 p-3 text-xs">
                    <div>
                      <div className="font-mono font-semibold text-slate-900">{inc.incident_code} · {inc.title}</div>
                      <div className="text-slate-600">{inc.description}</div>
                    </div>
                    {inc.status !== 'resolved' && (
                      <button type="button" onClick={() => void centreApi.updateIncident(inc.id, 'resolved').then(loadAll)} className="rounded bg-emerald-700 px-2.5 py-1 text-white cursor-pointer">
                        Resolve
                      </button>
                    )}
                  </div>
                ))}
              </div>
              <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-2 text-xs">
                <h2 className="text-sm font-semibold text-slate-900">Centre Audit Log</h2>
                {audit.map((a) => (
                  <div key={a.id} className="flex justify-between border-b border-slate-100 py-1.5 font-mono">
                    <span>@{a.actor_username} · {a.action}</span>
                    <span className="text-slate-500">{new Date(a.created_at).toLocaleString()}</span>
                  </div>
                ))}
              </div>
            </div>
          }
        />
        <Route path="profile" element={<AccountProfileView user={user} onUserUpdated={onRefreshUser} />} />
      </Routes>
    </PortalShell>
  );
}
