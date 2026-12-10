import { useCallback, useEffect, useState } from 'react';
import { BookOpenCheck, FilePlus2, History, LayoutDashboard, UserCheck } from 'lucide-react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { setterApi } from '../../api/authClient';
import { AccountProfileView } from '../../components/AccountProfileView';
import { PortalShell } from '../../components/PortalShell';
import { StatusBadge } from '../../components/StatusBadge';
import type { DatabaseHealthState } from '../../types/api';
import type { AuthenticatedUser, SetterOverview, SetterQuestionItem } from '../../types/rbac';

interface SetterPortalAppProps {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  onLogout: () => void;
  onRefreshUser: () => Promise<void>;
}

const SETTER_NAV = [
  { to: '/setter/overview', label: 'Overview', icon: LayoutDashboard },
  { to: '/setter/submit', label: 'Submit Question', icon: FilePlus2 },
  { to: '/setter/questions', label: 'My Questions', icon: BookOpenCheck },
  { to: '/setter/history', label: 'Submission History', icon: History },
  { to: '/setter/profile', label: 'Profile & Security', icon: UserCheck },
];

export function SetterPortalApp({ user, dbState, onLogout, onRefreshUser }: SetterPortalAppProps) {
  const [overview, setOverview] = useState<SetterOverview | null>(null);
  const [topics, setTopics] = useState<Array<{ id: number; code: string; name: string }>>([]);
  const [questions, setQuestions] = useState<SetterQuestionItem[]>([]);
  const [message, setMessage] = useState<{ tone: 'pass' | 'fail'; text: string } | null>(null);

  // New question form
  const [topicId, setTopicId] = useState('');
  const [stem, setStem] = useState('');
  const [optA, setOptA] = useState('');
  const [optB, setOptB] = useState('');
  const [optC, setOptC] = useState('');
  const [optD, setOptD] = useState('');
  const [correct, setCorrect] = useState<'A' | 'B' | 'C' | 'D'>('A');
  const [difficulty, setDifficulty] = useState<'easy' | 'medium' | 'hard'>('medium');
  const [statusChoice, setStatusChoice] = useState<'active' | 'draft'>('active');

  const loadData = useCallback(async () => {
    const [ov, top, qs] = await Promise.all([
      setterApi.getOverview(),
      setterApi.listTopics(),
      setterApi.listQuestions(),
    ]);
    setOverview(ov);
    setTopics(top);
    setQuestions(qs.items);
    if (!topicId && top.length > 0) {
      setTopicId(String(ov.setter.primary_topic_id ?? top[0].id));
    }
  }, [topicId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleSubmitQuestion(e: React.FormEvent) {
    e.preventDefault();
    setMessage(null);
    try {
      const created = await setterApi.createQuestion({
        topic_id: Number(topicId),
        stem,
        option_a: optA,
        option_b: optB,
        option_c: optC,
        option_d: optD,
        correct_option: correct,
        difficulty,
        status: statusChoice,
      });
      setStem('');
      setOptA('');
      setOptB('');
      setOptC('');
      setOptD('');
      setMessage({ tone: 'pass', text: `Submitted ${created.code} directly to bank (${created.status}).` });
      await loadData();
    } catch (err) {
      setMessage({ tone: 'fail', text: err instanceof Error ? err.message : 'Submission failed.' });
    }
  }

  return (
    <PortalShell
      portalTitle="Setter Workspace"
      roleLabel="ROLE: SETTER"
      scopeBadge={overview?.setter.code ?? user.setter_code ?? 'OWNED BANK'}
      navItems={SETTER_NAV}
      user={user}
      dbState={dbState}
      notificationsCount={overview?.notifications.length ?? 0}
      onLogout={onLogout}
    >
      <Routes>
        <Route index element={<Navigate to="/setter/overview" replace />} />
        <Route
          path="overview"
          element={
            <div className="space-y-6">
              <div>
                <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
                  Personal Setter Contribution Dashboard
                </h1>
                <p className="mt-1 text-sm text-slate-600">
                  Isolated view of your own submitted questions. Direct submission goes straight to the question bank without an academic approval queue.
                </p>
              </div>

              {overview && (
                <>
                  <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                    <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                      <div className="text-xs text-slate-500">My Submitted Questions</div>
                      <div className="mt-1 font-mono text-2xl font-semibold text-slate-900">
                        {overview.totals.total} / {overview.totals.target_quota}
                      </div>
                    </div>
                    <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                      <div className="text-xs text-slate-500">Active / Draft</div>
                      <div className="mt-1 font-mono text-2xl font-semibold text-emerald-700">
                        {overview.totals.active} / {overview.totals.draft}
                      </div>
                    </div>
                    <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                      <div className="text-xs text-slate-500">Difficulty (E / M / H)</div>
                      <div className="mt-1 font-mono text-lg font-semibold text-slate-900">
                        {overview.totals.easy} / {overview.totals.medium} / {overview.totals.hard}
                      </div>
                    </div>
                    <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                      <div className="text-xs text-slate-500">Paper Usage Count</div>
                      <div className="mt-1 font-mono text-2xl font-semibold text-slate-900">
                        {overview.totals.total_usage}
                      </div>
                    </div>
                  </div>

                  <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-2">
                    <h2 className="text-sm font-semibold text-slate-900">Topic Contribution Breakdown</h2>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                      {overview.topic_breakdown.map((tb) => (
                        <div
                          key={tb.topic_id}
                          className="flex items-center justify-between rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
                        >
                          <span className="truncate font-medium text-slate-800">
                            {tb.topic_code} · {tb.topic_name}
                          </span>
                          <span className="font-mono font-semibold text-slate-900">{tb.count}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </>
              )}
            </div>
          }
        />
        <Route
          path="submit"
          element={
            <form
              onSubmit={(e) => void handleSubmitQuestion(e)}
              className="rounded-lg border border-[#E2E8F0] bg-white p-6 space-y-4"
            >
              <div>
                <h1 className="text-xl font-semibold text-slate-900">Direct Question Submission</h1>
                <p className="text-xs text-slate-600">
                  Ownership is bound server-side to {overview?.setter.code ?? user.username}.
                </p>
              </div>
              {message && (
                <div
                  className={`rounded border px-3 py-2 text-xs ${
                    message.tone === 'pass'
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                      : 'border-red-200 bg-red-50 text-red-800'
                  }`}
                >
                  {message.text}
                </div>
              )}
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Topic</label>
                  <select
                    value={topicId}
                    onChange={(e) => setTopicId(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 bg-white px-3 py-2 text-xs"
                  >
                    {topics.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.code} · {t.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Difficulty</label>
                  <select
                    value={difficulty}
                    onChange={(e) => setDifficulty(e.target.value as 'easy' | 'medium' | 'hard')}
                    className="mt-1 w-full rounded border border-slate-300 bg-white px-3 py-2 text-xs"
                  >
                    <option value="easy">Easy</option>
                    <option value="medium">Medium</option>
                    <option value="hard">Hard</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Initial Status</label>
                  <select
                    value={statusChoice}
                    onChange={(e) => setStatusChoice(e.target.value as 'active' | 'draft')}
                    className="mt-1 w-full rounded border border-slate-300 bg-white px-3 py-2 text-xs"
                  >
                    <option value="active">Active (Bank Eligible)</option>
                    <option value="draft">Draft</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Question Stem</label>
                <textarea
                  rows={3}
                  required
                  value={stem}
                  onChange={(e) => setStem(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <input
                  required
                  value={optA}
                  onChange={(e) => setOptA(e.target.value)}
                  placeholder="Option A"
                  className="rounded border border-slate-300 px-3 py-2 text-xs"
                />
                <input
                  required
                  value={optB}
                  onChange={(e) => setOptB(e.target.value)}
                  placeholder="Option B"
                  className="rounded border border-slate-300 px-3 py-2 text-xs"
                />
                <input
                  required
                  value={optC}
                  onChange={(e) => setOptC(e.target.value)}
                  placeholder="Option C"
                  className="rounded border border-slate-300 px-3 py-2 text-xs"
                />
                <input
                  required
                  value={optD}
                  onChange={(e) => setOptD(e.target.value)}
                  placeholder="Option D"
                  className="rounded border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div className="flex items-center gap-3">
                <label className="text-xs font-medium text-slate-700">Correct Option</label>
                <select
                  value={correct}
                  onChange={(e) => setCorrect(e.target.value as 'A' | 'B' | 'C' | 'D')}
                  className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-mono"
                >
                  <option value="A">A</option>
                  <option value="B">B</option>
                  <option value="C">C</option>
                  <option value="D">D</option>
                </select>
                <button
                  type="submit"
                  className="ml-auto rounded-md bg-[#0D1B2A] px-5 py-2 text-xs font-semibold text-white hover:bg-[#192E47] cursor-pointer"
                >
                  Submit Question to Bank
                </button>
              </div>
            </form>
          }
        />
        <Route
          path="questions"
          element={
            <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-hidden">
              <div className="border-b border-slate-200 bg-slate-50 px-4 py-3 text-sm font-semibold text-slate-900">
                My Submitted Questions ({questions.length})
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-2.5">Code</th>
                      <th className="px-4 py-2.5">Topic</th>
                      <th className="px-4 py-2.5">Stem</th>
                      <th className="px-4 py-2.5">Difficulty</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5">Toggle</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {questions.map((q) => (
                      <tr key={q.id}>
                        <td className="px-4 py-2 font-mono font-semibold text-slate-900">{q.code}</td>
                        <td className="px-4 py-2 font-mono text-slate-600">{q.topic_code}</td>
                        <td className="px-4 py-2 max-w-md truncate text-slate-800">{q.stem}</td>
                        <td className="px-4 py-2 capitalize">{q.difficulty}</td>
                        <td className="px-4 py-2">
                          <StatusBadge
                            label={q.status.toUpperCase()}
                            tone={q.status === 'active' ? 'pass' : 'warn'}
                          />
                        </td>
                        <td className="px-4 py-2">
                          <button
                            type="button"
                            onClick={() =>
                              void setterApi
                                .updateQuestion(q.id, {
                                  status: q.status === 'active' ? 'retired' : 'active',
                                })
                                .then(loadData)
                            }
                            className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] hover:bg-slate-50 cursor-pointer"
                          >
                            {q.status === 'active' ? 'Retire' : 'Activate'}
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
          path="history"
          element={
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3">
              <h1 className="text-lg font-semibold text-slate-900">Submission & Audit History</h1>
              <div className="space-y-2 text-xs">
                {overview?.recent_activity.map((act) => (
                  <div
                    key={act.id}
                    className="flex items-center justify-between rounded border border-slate-200 bg-slate-50 px-3 py-2"
                  >
                    <span className="font-mono text-slate-800">{act.action}</span>
                    <span className="font-mono text-slate-500">
                      {new Date(act.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          }
        />
        <Route
          path="profile"
          element={<AccountProfileView user={user} onUserUpdated={onRefreshUser} />}
        />
      </Routes>
    </PortalShell>
  );
}
