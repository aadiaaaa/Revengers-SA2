import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, ClipboardList, LayoutDashboard, ShieldAlert, UserCheck } from 'lucide-react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { invigilatorApi } from '../../api/authClient';
import { AccountProfileView } from '../../components/AccountProfileView';
import { PortalShell } from '../../components/PortalShell';
import { StatusBadge } from '../../components/StatusBadge';
import type { DatabaseHealthState } from '../../types/api';
import type { AuthenticatedUser, InvigilatorOverview } from '../../types/rbac';

interface InvigilatorPortalAppProps {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  onLogout: () => void;
  onRefreshUser: () => Promise<void>;
}

const INVIG_NAV = [
  { to: '/invigilator/overview', label: 'Proctor Overview', icon: LayoutDashboard },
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
  const [msg, setMsg] = useState<string | null>(null);

  const [incForm, setIncForm] = useState({
    severity: 'high' as 'low' | 'medium' | 'high' | 'critical',
    category: 'malpractice_suspicion',
    title: '',
    description: '',
    student_id: '',
  });

  const loadAll = useCallback(async () => {
    const [ov, se, st, inc] = await Promise.all([
      invigilatorApi.getOverview(),
      invigilatorApi.listSessions(),
      invigilatorApi.listStudents(),
      invigilatorApi.listIncidents(),
    ]);
    setOverview(ov);
    setSessions(se);
    setStudents(st);
    setIncidents(inc);
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleFileIncident(e: React.FormEvent) {
    e.preventDefault();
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

  return (
    <PortalShell
      portalTitle="Invigilator Room Monitor"
      roleLabel="ROLE: INVIGILATOR"
      scopeBadge={overview?.invigilator.centre_code ?? user.centre_code ?? 'ROOM'}
      navItems={INVIG_NAV}
      user={user}
      dbState={dbState}
      notificationsCount={overview?.metrics.open_incidents ?? 0}
      onLogout={onLogout}
    >
      {msg && (
        <div className="mb-4 rounded border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-900">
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
                <div>
                  <h1 className="text-2xl font-semibold text-slate-900">
                    Room Proctor Dashboard · {overview.invigilator.assigned_room}
                  </h1>
                  <p className="text-sm text-slate-600">
                    {overview.invigilator.centre_code} · {overview.invigilator.centre_name} (Answer keys & paper factory remain blocked).
                  </p>
                </div>

                <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
                  {[
                    ['Sessions', overview.metrics.sessions],
                    ['Candidates', overview.metrics.candidates],
                    ['Present', overview.metrics.present],
                    ['Submitted', overview.metrics.submitted],
                    ['Flagged', overview.metrics.flagged],
                    ['Open Alerts', overview.metrics.open_incidents],
                  ].map(([k, v]) => (
                    <div key={String(k)} className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                      <div className="text-xs text-slate-500">{k}</div>
                      <div className="mt-1 font-mono text-xl font-semibold text-slate-900">{v}</div>
                    </div>
                  ))}
                </div>
              </div>
            )
          }
        />

        <Route
          path="sessions"
          element={
            <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-hidden">
              <div className="border-b border-slate-200 bg-slate-50 px-4 py-3 text-sm font-semibold text-slate-900">
                Assigned Examination Sessions ({sessions.length})
              </div>
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-2.5">Code</th>
                    <th className="px-4 py-2.5">Title</th>
                    <th className="px-4 py-2.5">Room</th>
                    <th className="px-4 py-2.5">Duration</th>
                    <th className="px-4 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {sessions.map((s) => (
                    <tr key={s.id}>
                      <td className="px-4 py-2 font-mono">{s.session_code}</td>
                      <td className="px-4 py-2">{s.title}</td>
                      <td className="px-4 py-2 font-mono">{s.room_code}</td>
                      <td className="px-4 py-2 font-mono">{s.duration_minutes} mins</td>
                      <td className="px-4 py-2"><StatusBadge label={s.status.toUpperCase()} tone="pass" /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          }
        />

        <Route
          path="attendance"
          element={
            <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-hidden">
              <div className="border-b border-slate-200 bg-slate-50 px-4 py-3 text-sm font-semibold text-slate-900">
                Candidate Attendance & Live Submission Progress ({students.length})
              </div>
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-2.5">Seat</th>
                    <th className="px-4 py-2.5">Candidate</th>
                    <th className="px-4 py-2.5">Answered</th>
                    <th className="px-4 py-2.5">Submission</th>
                    <th className="px-4 py-2.5">Attendance</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {students.map((st) => (
                    <tr key={st.assignment_id}>
                      <td className="px-4 py-2 font-mono font-semibold">{st.seat_number}</td>
                      <td className="px-4 py-2">
                        {st.full_name} <span className="font-mono text-slate-500">({st.candidate_code})</span>
                      </td>
                      <td className="px-4 py-2 font-mono">{st.answered_count}</td>
                      <td className="px-4 py-2">
                        <StatusBadge
                          label={st.submission_status.toUpperCase()}
                          tone={st.submission_status === 'submitted' ? 'pass' : 'warn'}
                        />
                      </td>
                      <td className="px-4 py-2">
                        <select
                          value={st.attendance_status}
                          onChange={(e) =>
                            void invigilatorApi
                              .markAttendance(st.assignment_id, e.target.value as any)
                              .then(loadAll)
                          }
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-xs font-mono"
                        >
                          <option value="present">present</option>
                          <option value="pending">pending</option>
                          <option value="absent">absent</option>
                          <option value="flagged">flagged</option>
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          }
        />

        <Route
          path="incidents"
          element={
            <div className="space-y-5">
              <form
                onSubmit={(e) => void handleFileIncident(e)}
                className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3"
              >
                <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <ShieldAlert className="h-4 w-4 text-amber-700" />
                  Report Suspicious Activity / Room Incident
                </h2>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <select value={incForm.severity} onChange={(e) => setIncForm({ ...incForm, severity: e.target.value as any })} className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs">
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="critical">Critical</option>
                  </select>
                  <input required placeholder="Category" value={incForm.category} onChange={(e) => setIncForm({ ...incForm, category: e.target.value })} className="rounded border border-slate-300 px-3 py-1.5 text-xs" />
                  <select value={incForm.student_id} onChange={(e) => setIncForm({ ...incForm, student_id: e.target.value })} className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs">
                    <option value="">Room-wide / No specific student</option>
                    {students.map((st) => (
                      <option key={st.student_id} value={st.student_id}>
                        {st.seat_number} · {st.full_name}
                      </option>
                    ))}
                  </select>
                </div>
                <input required placeholder="Incident summary title" value={incForm.title} onChange={(e) => setIncForm({ ...incForm, title: e.target.value })} className="w-full rounded border border-slate-300 px-3 py-1.5 text-xs" />
                <textarea required rows={3} placeholder="Detailed observation..." value={incForm.description} onChange={(e) => setIncForm({ ...incForm, description: e.target.value })} className="w-full rounded border border-slate-300 px-3 py-1.5 text-xs" />
                <button type="submit" className="rounded bg-[#0D1B2A] px-4 py-2 text-xs font-semibold text-white cursor-pointer">
                  Submit Incident Report
                </button>
              </form>

              <div className="space-y-2">
                {incidents.map((inc) => (
                  <div key={inc.id} className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-xs">
                    <div className="flex items-center justify-between font-mono font-semibold">
                      <span>{inc.incident_code} · {inc.title}</span>
                      <StatusBadge label={inc.severity.toUpperCase()} tone={inc.severity === 'critical' ? 'fail' : 'warn'} />
                    </div>
                    <p className="mt-1 text-slate-600">{inc.description}</p>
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
