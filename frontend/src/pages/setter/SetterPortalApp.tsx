import { useCallback, useEffect, useMemo, useState } from 'react';
import { BookOpenCheck, FilePlus2, History, LayoutDashboard, UserCheck } from 'lucide-react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { setterApi } from '../../api/authClient';
import { AccountProfileView } from '../../components/AccountProfileView';
import { ConfirmActionDialog } from '../../components/ConfirmActionDialog';
import { PortalShell } from '../../components/PortalShell';
import type { NotificationMenuItem } from '@/components/ui/notifications-menu';
import { StatusBadge } from '@/components/ui/status-badge';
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
  const [pendingToggleQ, setPendingToggleQ] = useState<SetterQuestionItem | null>(null);
  const [confirmDiscardOpen, setConfirmDiscardOpen] = useState(false);

  const hasDraftInput = Boolean(stem || optA || optB || optC || optD);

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

  const setterNotifications = useMemo<NotificationMenuItem[]>(
    () =>
      (overview?.notifications ?? []).map((n) => ({
        id: n.id,
        category: 'notice' as const,
        user: {
          name: overview?.setter.code ?? user.setter_code ?? 'BANK',
          fallback: 'BK',
        },
        action: n.title,
        content: n.detail,
        timestamp: 'Current Status',
        isRead: false,
      })),
    [overview?.notifications, overview?.setter.code, user.setter_code],
  );

  return (
    <PortalShell
      portalTitle="Setter Workspace"
      roleLabel="ROLE: SETTER"
      scopeBadge={overview?.setter.code ?? user.setter_code ?? 'OWNED BANK'}
      navItems={SETTER_NAV}
      user={user}
      dbState={dbState}
      notificationsCount={overview?.notifications.length ?? 0}
      notifications={setterNotifications}
      onLogout={onLogout}
    >
      <Routes>
        <Route index element={<Navigate to="/setter/overview" replace />} />
        <Route
          path="overview"
          element={
            <div className="space-y-6">
              <CorbelPageHeader
                eyebrow="Setter Contribution Workspace"
                title="Personal Setter Contribution Dashboard"
                description="Isolated view of your own submitted questions. Direct submission goes straight to the question bank without an academic approval queue."
              />

              {overview && (
                <>
                  <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                    <CorbelMetricCard
                      label="My Submitted Questions"
                      value={`${overview.totals.total} / ${overview.totals.target_quota}`}
                    />
                    <CorbelMetricCard
                      label="Active / Draft"
                      value={
                        <span className="text-emerald-700 dark:text-emerald-400">
                          {overview.totals.active} / {overview.totals.draft}
                        </span>
                      }
                    />
                    <CorbelMetricCard
                      label="Difficulty (E / M / H)"
                      value={`${overview.totals.easy} / ${overview.totals.medium} / ${overview.totals.hard}`}
                    />
                    <CorbelMetricCard
                      surface="accent"
                      label="Paper Usage Count"
                      value={<span className="text-[var(--chart-2)]">{overview.totals.total_usage}</span>}
                      footer={
                        overview.totals.papers_referenced !== undefined ? (
                          <span className="font-mono text-[11px] text-muted-foreground">
                            {overview.totals.papers_referenced} generated papers
                          </span>
                        ) : undefined
                      }
                    />
                  </div>

                  {overview.exam_contributions && overview.exam_contributions.length > 0 && (
                    <div className="gp-card p-5 space-y-2.5">
                      <h2 className="text-sm font-semibold text-foreground">
                        Generated Examination Usage Summary
                      </h2>
                      <div className="flex flex-wrap gap-2">
                        {overview.exam_contributions.map((ec) => (
                          <div
                            key={ec.exam_id}
                            className="rounded-lg border border-border bg-muted/60 px-3 py-1.5 font-mono text-xs text-foreground/90"
                          >
                            {ec.exam_code}: {ec.papers_referencing_questions} paper(s)
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="gp-card p-5 space-y-3">
                    <h2 className="text-sm font-semibold text-foreground">Topic Contribution Breakdown</h2>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                      {overview.topic_breakdown.map((tb) => (
                        <div
                          key={tb.topic_id}
                          className="flex items-center justify-between rounded-lg border border-border bg-muted/60 px-3 py-2 text-xs"
                        >
                          <span className="truncate font-medium text-foreground/90">
                            {tb.topic_code} · {tb.topic_name}
                          </span>
                          <span className="font-mono font-semibold text-foreground tabular-nums">{tb.count}</span>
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
              className="gp-card p-6 space-y-4"
            >
              <div>
                <h1 className="text-xl font-semibold tracking-tight text-foreground">Direct Question Submission</h1>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  Ownership is bound server-side to {overview?.setter.code ?? user.username}.
                </p>
              </div>
              {message && (
                <div
                  className={`rounded-lg border px-3 py-2 text-xs ${
                    message.tone === 'pass'
                      ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                      : 'border-destructive/30 bg-destructive/10 text-destructive'
                  }`}
                >
                  {message.text}
                </div>
              )}
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <div>
                  <label className="block text-xs font-medium text-foreground/90">Topic</label>
                  <select
                    value={topicId}
                    onChange={(e) => setTopicId(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-2 text-xs"
                  >
                    {topics.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.code} · {t.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-foreground/90">Difficulty</label>
                  <select
                    value={difficulty}
                    onChange={(e) => setDifficulty(e.target.value as 'easy' | 'medium' | 'hard')}
                    className="gp-input mt-1 w-full px-3 py-2 text-xs"
                  >
                    <option value="easy">Easy</option>
                    <option value="medium">Medium</option>
                    <option value="hard">Hard</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-foreground/90">Initial Status</label>
                  <select
                    value={statusChoice}
                    onChange={(e) => setStatusChoice(e.target.value as 'active' | 'draft')}
                    className="gp-input mt-1 w-full px-3 py-2 text-xs"
                  >
                    <option value="active">Active (Bank Eligible)</option>
                    <option value="draft">Draft</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-xs font-medium text-foreground/90">Question Stem</label>
                <textarea
                  rows={3}
                  required
                  value={stem}
                  onChange={(e) => setStem(e.target.value)}
                  className="gp-input mt-1 w-full px-3 py-2 text-xs"
                />
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <input
                  required
                  value={optA}
                  onChange={(e) => setOptA(e.target.value)}
                  placeholder="Option A"
                  className="gp-input px-3 py-2 text-xs"
                />
                <input
                  required
                  value={optB}
                  onChange={(e) => setOptB(e.target.value)}
                  placeholder="Option B"
                  className="gp-input px-3 py-2 text-xs"
                />
                <input
                  required
                  value={optC}
                  onChange={(e) => setOptC(e.target.value)}
                  placeholder="Option C"
                  className="gp-input px-3 py-2 text-xs"
                />
                <input
                  required
                  value={optD}
                  onChange={(e) => setOptD(e.target.value)}
                  placeholder="Option D"
                  className="gp-input px-3 py-2 text-xs"
                />
              </div>
              <div className="flex items-center gap-3">
                <label className="text-xs font-medium text-foreground/90">Correct Option</label>
                <select
                  value={correct}
                  onChange={(e) => setCorrect(e.target.value as 'A' | 'B' | 'C' | 'D')}
                  className="gp-input px-3 py-1.5 text-xs font-mono"
                >
                  <option value="A">A</option>
                  <option value="B">B</option>
                  <option value="C">C</option>
                  <option value="D">D</option>
                </select>
                <div className="ml-auto flex items-center gap-2">
                  {hasDraftInput && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setConfirmDiscardOpen(true)}
                    >
                      Discard Draft
                    </Button>
                  )}
                  <button
                    type="submit"
                    className="gp-btn-primary px-5 py-2 text-xs cursor-pointer"
                  >
                    Submit Question to Bank
                  </button>
                </div>
              </div>
            </form>
          }
        />
        <Route
          path="questions"
          element={
            <div className="gp-card overflow-hidden">
              <div className="border-b border-border bg-muted/60 px-4 py-3 text-sm font-semibold text-foreground">
                My Submitted Questions ({questions.length})
              </div>
              <Table containerClassName="max-h-[560px] overflow-y-auto" className="text-xs">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Code</TableHead>
                    <TableHead>Topic</TableHead>
                    <TableHead>Stem</TableHead>
                    <TableHead>Difficulty</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {questions.map((q) => (
                    <TableRow key={q.id}>
                      <TableCell className="font-mono font-semibold text-foreground">{q.code}</TableCell>
                      <TableCell className="font-mono text-muted-foreground">{q.topic_code}</TableCell>
                      <TableCell className="max-w-md truncate text-foreground">{q.stem}</TableCell>
                      <TableCell className="capitalize text-muted-foreground">{q.difficulty}</TableCell>
                      <TableCell>
                        <StatusBadge
                          size="sm"
                          status={
                            q.status === 'active'
                              ? 'success'
                              : q.status === 'draft'
                                ? 'pending'
                                : 'expired'
                          }
                          label={q.status.toUpperCase()}
                        />
                      </TableCell>
                      <TableCell className="text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-2">
                          <Dialog>
                            <DialogTrigger asChild>
                              <Button size="sm" variant="outline">
                                View Details
                              </Button>
                            </DialogTrigger>
                            <DialogContent className="max-w-2xl">
                              <DialogHeader>
                                <DialogTitle>Question {q.code}</DialogTitle>
                                <DialogDescription>
                                  {q.topic_name} ({q.topic_code}) · {q.difficulty} · {q.marks} mark(s)
                                </DialogDescription>
                              </DialogHeader>
                              <div className="space-y-4 text-xs">
                                <div className="rounded-lg border border-border bg-muted/60 p-3.5 text-sm font-medium text-foreground">
                                  {q.stem}
                                </div>
                                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                                  {(['A', 'B', 'C', 'D'] as const).map((opt) => {
                                    const text =
                                      opt === 'A'
                                        ? q.option_a
                                        : opt === 'B'
                                          ? q.option_b
                                          : opt === 'C'
                                            ? q.option_c
                                            : q.option_d;
                                    const isKey = q.correct_option === opt;
                                    return (
                                      <div
                                        key={opt}
                                        className={`rounded-lg border px-3 py-2 ${
                                          isKey
                                            ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                                            : 'border-border bg-card text-foreground/90'
                                        }`}
                                      >
                                        <span className="font-mono font-semibold">{opt}.</span> {text}{' '}
                                        {isKey && (
                                          <span className="ml-1 font-mono text-[10px] font-semibold text-emerald-700 dark:text-emerald-400">
                                            [KEY]
                                          </span>
                                        )}
                                      </div>
                                    );
                                  })}
                                </div>
                                <div className="flex flex-wrap items-center gap-4 border-t border-border pt-3 font-mono text-[11px] text-muted-foreground">
                                  <span>Status: {q.status}</span>
                                  <span>Bank Usage: {q.usage_count}</span>
                                </div>
                              </div>
                            </DialogContent>
                          </Dialog>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => setPendingToggleQ(q)}
                          >
                            {q.status === 'active' ? 'Retire' : 'Activate'}
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          }
        />
        <Route
          path="history"
          element={
            <div className="gp-card p-5 space-y-3">
              <h1 className="text-lg font-semibold tracking-tight text-foreground">
                Submission & Audit History
              </h1>
              <div className="space-y-2 text-xs">
                {overview?.recent_activity.map((act) => (
                  <div
                    key={act.id}
                    className="flex items-center justify-between rounded-lg border border-border bg-muted/60 px-3 py-2"
                  >
                    <span className="font-mono text-foreground">{act.action}</span>
                    <span className="font-mono text-muted-foreground">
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

      <ConfirmActionDialog
        open={confirmDiscardOpen}
        onOpenChange={setConfirmDiscardOpen}
        title="Discard unsaved question draft?"
        description="This will clear the current question stem and all four answer options from the form."
        confirmLabel="Discard Draft"
        tone="destructive"
        onConfirm={() => {
          setStem('');
          setOptA('');
          setOptB('');
          setOptC('');
          setOptD('');
        }}
      />

      <ConfirmActionDialog
        open={Boolean(pendingToggleQ)}
        onOpenChange={(open) => !open && setPendingToggleQ(null)}
        title={
          pendingToggleQ?.status === 'active'
            ? `Retire question ${pendingToggleQ.code}?`
            : `Activate question ${pendingToggleQ?.code ?? ''}?`
        }
        description={
          pendingToggleQ?.status === 'active'
            ? `Retiring ${pendingToggleQ.code} removes it from eligible paper generation pools while keeping historical audit records.`
            : `Activating ${pendingToggleQ?.code ?? ''} restores it to active question-bank pools.`
        }
        confirmLabel={pendingToggleQ?.status === 'active' ? 'Retire Question' : 'Activate Question'}
        tone={pendingToggleQ?.status === 'active' ? 'destructive' : 'default'}
        onConfirm={async () => {
          if (!pendingToggleQ) return;
          await setterApi.updateQuestion(pendingToggleQ.id, {
            status: pendingToggleQ.status === 'active' ? 'retired' : 'active',
          });
          await loadData();
        }}
      />
    </PortalShell>
  );
}
