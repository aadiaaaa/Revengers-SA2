import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Clock, FileText, LayoutDashboard, Save, Send, UserCheck } from 'lucide-react';
import { Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { studentApi } from '../../api/authClient';
import { AccountProfileView } from '../../components/AccountProfileView';
import { PortalShell } from '../../components/PortalShell';
import { StatusBadge } from '../../components/StatusBadge';
import type { DatabaseHealthState } from '../../types/api';
import type { AuthenticatedUser, StudentExamPayload, StudentOverview } from '../../types/rbac';

interface StudentPortalAppProps {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  onLogout: () => void;
  onRefreshUser: () => Promise<void>;
}

const STUDENT_NAV = [
  { to: '/student/overview', label: 'Candidate Overview', icon: LayoutDashboard },
  { to: '/student/exam', label: 'Assigned Examination', icon: FileText },
  { to: '/student/profile', label: 'Profile & Security', icon: UserCheck },
];

function formatTimer(seconds: number): string {
  const s = Math.max(0, seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

export function StudentPortalApp({
  user,
  dbState,
  onLogout,
  onRefreshUser,
}: StudentPortalAppProps) {
  const navigate = useNavigate();
  const [overview, setOverview] = useState<StudentOverview | null>(null);
  const [examData, setExamData] = useState<StudentExamPayload | null>(null);
  const [answers, setAnswers] = useState<Record<string, 'A' | 'B' | 'C' | 'D'>>({});
  const [secondsLeft, setSecondsLeft] = useState<number>(0);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const loadOverview = useCallback(async () => {
    const ov = await studentApi.getOverview();
    setOverview(ov);
    if (ov.assignment) setSecondsLeft(ov.assignment.remaining_seconds);
  }, []);

  const loadExam = useCallback(async () => {
    const data = await studentApi.getExam();
    setExamData(data);
    setAnswers(data.responses || {});
    setSecondsLeft(data.remaining_seconds);
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    if (secondsLeft <= 0) return;
    const id = window.setInterval(() => {
      setSecondsLeft((prev) => Math.max(0, prev - 1));
    }, 1000);
    return () => window.clearInterval(id);
  }, [secondsLeft]);

  async function handleSave() {
    setSaving(true);
    setStatusMsg(null);
    try {
      const res = await studentApi.saveAnswers(answers);
      setStatusMsg(`Responses saved cleanly (${res.answered_count} answered).`);
      await loadOverview();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Save failed.');
    } finally {
      setSaving(false);
    }
  }

  async function handleSubmit() {
    setSaving(true);
    setStatusMsg(null);
    try {
      const res = await studentApi.submitExam(answers);
      setStatusMsg(`Examination submitted cleanly at ${new Date(res.submitted_at).toLocaleString()}.`);
      await Promise.all([loadExam(), loadOverview()]);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Submission failed.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <PortalShell
      portalTitle="Candidate Examination Portal"
      roleLabel="ROLE: STUDENT"
      scopeBadge={overview?.student.candidate_code ?? user.username}
      navItems={STUDENT_NAV}
      user={user}
      dbState={dbState}
      notificationsCount={overview?.notifications.length ?? 0}
      onLogout={onLogout}
    >
      <Routes>
        <Route index element={<Navigate to="/student/overview" replace />} />
        <Route
          path="overview"
          element={
            overview && (
              <div className="space-y-6">
                <div>
                  <h1 className="text-2xl font-semibold text-slate-900">
                    Welcome, {overview.student.full_name}
                  </h1>
                  <p className="text-sm text-slate-600">
                    Candidate {overview.student.candidate_code} · Roll {overview.student.roll_number} · Centre{' '}
                    <span className="font-mono font-semibold">{overview.student.centre_code}</span>
                  </p>
                </div>

                {overview.assignment ? (
                  <div className="rounded-lg border border-[#E2E8F0] bg-white p-6 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <div className="font-mono text-xs text-slate-500">
                          {overview.assignment.exam_code} · {overview.assignment.session_code}
                        </div>
                        <h2 className="text-lg font-semibold text-slate-900">
                          {overview.assignment.exam_title}
                        </h2>
                      </div>
                      <StatusBadge
                        label={overview.assignment.submission_status.replace('_', ' ').toUpperCase()}
                        tone={overview.assignment.submission_status === 'submitted' ? 'pass' : 'warn'}
                      />
                    </div>

                    <dl className="grid grid-cols-2 gap-4 text-xs sm:grid-cols-4">
                      <div>
                        <dt className="text-slate-500">Room & Seat</dt>
                        <dd className="font-mono font-semibold text-slate-900">
                          {overview.assignment.room_code} / {overview.assignment.seat_number}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-slate-500">Duration</dt>
                        <dd className="font-mono font-semibold text-slate-900">
                          {overview.assignment.duration_minutes} mins
                        </dd>
                      </div>
                      <div>
                        <dt className="text-slate-500">Time Remaining</dt>
                        <dd className="font-mono font-semibold text-emerald-700">
                          {formatTimer(secondsLeft)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-slate-500">Questions Answered</dt>
                        <dd className="font-mono font-semibold text-slate-900">
                          {overview.assignment.answered_count} / {overview.assignment.total_questions}
                        </dd>
                      </div>
                    </dl>

                    <button
                      type="button"
                      onClick={() => {
                        void loadExam();
                        navigate('/student/exam');
                      }}
                      className="rounded-md bg-[#0D1B2A] px-5 py-2 text-xs font-semibold text-white hover:bg-[#192E47] cursor-pointer"
                    >
                      {overview.assignment.submission_status === 'submitted'
                        ? 'View Submission Receipt'
                        : 'Open Assigned Examination'}
                    </button>
                  </div>
                ) : (
                  <div className="rounded-lg border border-[#E2E8F0] bg-white p-8 text-center text-sm text-slate-500">
                    No active examination session assigned to your candidate account yet.
                  </div>
                )}
              </div>
            )
          }
        />

        <Route
          path="exam"
          element={
            <StudentExamRunner
              examData={examData}
              answers={answers}
              secondsLeft={secondsLeft}
              statusMsg={statusMsg}
              saving={saving}
              onLoad={() => void loadExam()}
              onAnswer={(pos, opt) => setAnswers((prev) => ({ ...prev, [pos]: opt }))}
              onSave={() => void handleSave()}
              onSubmit={() => void handleSubmit()}
            />
          }
        />

        <Route path="profile" element={<AccountProfileView user={user} onUserUpdated={onRefreshUser} />} />
      </Routes>
    </PortalShell>
  );
}

function StudentExamRunner({
  examData,
  answers,
  secondsLeft,
  statusMsg,
  saving,
  onLoad,
  onAnswer,
  onSave,
  onSubmit,
}: {
  examData: StudentExamPayload | null;
  answers: Record<string, 'A' | 'B' | 'C' | 'D'>;
  secondsLeft: number;
  statusMsg: string | null;
  saving: boolean;
  onLoad: () => void;
  onAnswer: (pos: string, opt: 'A' | 'B' | 'C' | 'D') => void;
  onSave: () => void;
  onSubmit: () => void;
}) {
  useEffect(() => {
    if (!examData) onLoad();
  }, [examData, onLoad]);

  if (!examData) {
    return <div className="h-40 animate-pulse rounded-lg border border-slate-200 bg-white" />;
  }

  const submitted = examData.submission_status === 'submitted';

  return (
    <div className="space-y-6">
      <div className="sticky top-14 z-10 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 shadow-sm">
        <div>
          <div className="font-mono text-xs text-slate-500">
            {examData.exam_code} · Centre {examData.centre_code} · Seat {examData.seat_number}
          </div>
          <div className="text-sm font-semibold text-slate-900">{examData.exam_title}</div>
        </div>
        <div className="flex items-center gap-3">
          <div className="inline-flex items-center gap-1.5 rounded border border-slate-200 bg-slate-50 px-3 py-1.5 font-mono text-xs font-semibold text-slate-900">
            <Clock className="h-3.5 w-3.5 text-emerald-700" />
            {formatTimer(secondsLeft)}
          </div>
          {!submitted ? (
            <>
              <button
                type="button"
                disabled={saving}
                onClick={onSave}
                className="inline-flex items-center gap-1.5 rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50 cursor-pointer"
              >
                <Save className="h-3.5 w-3.5" />
                Save Progress ({Object.keys(answers).length})
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={onSubmit}
                className="inline-flex items-center gap-1.5 rounded bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 cursor-pointer"
              >
                <Send className="h-3.5 w-3.5" />
                Final Submit
              </button>
            </>
          ) : (
            <StatusBadge label="SUBMITTED & LOCKED" tone="pass" />
          )}
        </div>
      </div>

      {statusMsg && (
        <div className="rounded border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-900">
          {statusMsg}
        </div>
      )}

      <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950">
        <strong>Examination Instructions:</strong> {examData.instructions}
      </div>

      {submitted ? (
        <div className="rounded-lg border border-emerald-200 bg-white p-8 text-center space-y-2">
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-700" />
          <h2 className="text-lg font-semibold text-slate-900">Examination Submitted</h2>
          <p className="text-xs text-slate-600">
            Answered {Object.keys(answers).length} question(s) · Timestamp:{' '}
            {examData.submitted_at ? new Date(examData.submitted_at).toLocaleString() : 'Recorded'}
          </p>
        </div>
      ) : examData.questions.length === 0 ? (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-8 text-center text-sm text-slate-600">
          Paper questions have not been provisioned to this centre session yet. Check back after Paper Factory generation completes.
        </div>
      ) : (
        <div className="space-y-4">
          {examData.questions.map((q) => {
            const posKey = String(q.position);
            const selected = answers[posKey];
            const opts: Array<['A' | 'B' | 'C' | 'D', string]> = [
              ['A', q.option_a],
              ['B', q.option_b],
              ['C', q.option_c],
              ['D', q.option_d],
            ];
            return (
              <div key={q.position} className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="text-sm font-medium text-slate-900">
                    <span className="mr-2 font-mono text-xs font-semibold text-slate-500">
                      Q{q.position}.
                    </span>
                    {q.stem}
                  </div>
                  <span className="shrink-0 font-mono text-[11px] text-slate-500">{q.marks} mk</span>
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {opts.map(([letter, text]) => (
                    <button
                      key={letter}
                      type="button"
                      onClick={() => onAnswer(posKey, letter)}
                      className={`flex items-center gap-2 rounded-md border px-3 py-2 text-left text-xs cursor-pointer ${
                        selected === letter
                          ? 'border-[#0D1B2A] bg-[#0D1B2A] text-white'
                          : 'border-slate-200 bg-slate-50 text-slate-800 hover:bg-slate-100'
                      }`}
                    >
                      <span className="font-mono font-semibold">{letter}.</span>
                      <span>{text}</span>
                    </button>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
