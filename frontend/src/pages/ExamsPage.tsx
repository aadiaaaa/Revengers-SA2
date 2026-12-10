import { useEffect, useState } from 'react';
import { CheckCircle2, Plus, ShieldAlert, ShieldCheck, X } from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { BankValidationReport, Exam } from '../types/api';

export function ExamsPage({ onExamChanged }: { onExamChanged: () => Promise<void> }) {
  const [exams, setExams] = useState<Exam[]>([]);
  const [selectedExam, setSelectedExam] = useState<Exam | null>(null);
  const [validation, setValidation] = useState<BankValidationReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [validating, setValidating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  // Form state for selected exam
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [totalQuestions, setTotalQuestions] = useState(90);
  const [questionsPerTopic, setQuestionsPerTopic] = useState(9);
  const [maxPerSetter, setMaxPerSetter] = useState(6);
  const [marksPerQuestion, setMarksPerQuestion] = useState(1);
  const [targetCentres, setTargetCentres] = useState(500);
  const [targetEasy, setTargetEasy] = useState(27);
  const [targetMedium, setTargetMedium] = useState(45);
  const [targetHard, setTargetHard] = useState(18);
  const [diffTolerance, setDiffTolerance] = useState(0);

  // Create modal
  const [createOpen, setCreateOpen] = useState(false);
  const [newCode, setNewCode] = useState('');
  const [newTitle, setNewTitle] = useState('');

  const syncForm = (exam: Exam) => {
    setSelectedExam(exam);
    setTitle(exam.title);
    setDescription(exam.description ?? '');
    setTotalQuestions(exam.total_questions);
    setQuestionsPerTopic(exam.questions_per_topic);
    setMaxPerSetter(exam.max_per_setter);
    setMarksPerQuestion(exam.marks_per_question);
    setTargetCentres(exam.target_centres);
    setTargetEasy(exam.target_easy);
    setTargetMedium(exam.target_medium);
    setTargetHard(exam.target_hard);
    setDiffTolerance(exam.difficulty_tolerance);
  };

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listExams();
      setExams(list);
      if (list.length > 0) {
        const current = selectedExam ? list.find((e) => e.id === selectedExam.id) ?? list[0] : list[0];
        syncForm(current);
        const valReport = await api.validateExam(current.id);
        setValidation(valReport);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load exams.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const diffSum = targetEasy + targetMedium + targetHard;
  const computedTotalMarks = totalQuestions * marksPerQuestion;
  const formMathValid = diffSum === totalQuestions;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedExam || !formMathValid) return;
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const updated = await api.updateExam(selectedExam.id, {
        title,
        description: description || null,
        total_questions: totalQuestions,
        questions_per_topic: questionsPerTopic,
        max_per_setter: maxPerSetter,
        marks_per_question: marksPerQuestion,
        total_marks: computedTotalMarks,
        target_centres: targetCentres,
        target_easy: targetEasy,
        target_medium: targetMedium,
        target_hard: targetHard,
        difficulty_tolerance: diffTolerance,
      });
      syncForm(updated);
      setExams((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      const valReport = await api.validateExam(updated.id);
      setValidation(valReport);
      setSavedMsg(`Configuration for ${updated.code} saved and re-validated.`);
      await onExamChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save exam configuration.');
    } finally {
      setSaving(false);
    }
  };

  const handleValidate = async () => {
    if (!selectedExam) return;
    setValidating(true);
    setError(null);
    try {
      const report = await api.validateExam(selectedExam.id);
      setValidation(report);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Validation failed.');
    } finally {
      setValidating(false);
    }
  };

  const handleCreateExam = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const created = await api.createExam({
        code: newCode,
        title: newTitle,
        total_questions: 90,
        questions_per_topic: 9,
        max_per_setter: 6,
        marks_per_question: 1,
        total_marks: 90,
        target_centres: 500,
        target_easy: 27,
        target_medium: 45,
        target_hard: 18,
        difficulty_tolerance: 0,
      });
      setCreateOpen(false);
      setNewCode('');
      setNewTitle('');
      setExams((prev) => [...prev, created]);
      syncForm(created);
      setValidation(await api.validateExam(created.id));
      await onExamChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create exam.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Examination Configuration
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Define structural blueprints, setter caps, centre counts, and difficulty distribution targets.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#192D45] cursor-pointer"
        >
          <Plus className="h-4 w-4" />
          New Exam Blueprint
        </button>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}
      {savedMsg && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {savedMsg}
        </div>
      )}

      {loading ? (
        <div className="h-64 animate-pulse rounded-lg border border-slate-200 bg-white" />
      ) : exams.length === 0 ? (
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          No examination configurations found. Create a new blueprint or load the benchmark bank from Overview.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Exam List & Form */}
          <div className="space-y-4 lg:col-span-7">
            <div className="flex flex-wrap gap-2">
              {exams.map((ex) => (
                <button
                  key={ex.id}
                  type="button"
                  onClick={async () => {
                    syncForm(ex);
                    setSavedMsg(null);
                    setValidation(await api.validateExam(ex.id));
                  }}
                  className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                    selectedExam?.id === ex.id
                      ? 'border-[#0D1B2A] bg-[#0D1B2A] text-white'
                      : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <span className="font-mono">{ex.code}</span> · {ex.title}
                </button>
              ))}
            </div>

            {selectedExam && (
              <form
                onSubmit={(e) => void handleSave(e)}
                className="space-y-4 rounded-lg border border-[#E2E8F0] bg-white p-5"
              >
                <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                  <div>
                    <div className="font-mono text-xs text-slate-500">{selectedExam.code}</div>
                    <h2 className="text-base font-semibold text-slate-900">Blueprint Parameters</h2>
                  </div>
                  <StatusBadge
                    label={selectedExam.status}
                    tone={
                      selectedExam.status === 'completed'
                        ? 'pass'
                        : selectedExam.status === 'failed'
                          ? 'fail'
                          : 'neutral'
                    }
                  />
                </div>

                <div>
                  <label htmlFor="ex-title" className="block text-xs font-medium text-slate-700">
                    Examination Title
                  </label>
                  <input
                    id="ex-title"
                    required
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label htmlFor="ex-desc" className="block text-xs font-medium text-slate-700">
                    Description
                  </label>
                  <textarea
                    id="ex-desc"
                    rows={2}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                  <div>
                    <label htmlFor="ex-tot-q" className="block text-xs font-medium text-slate-700">
                      Questions / Paper
                    </label>
                    <input
                      id="ex-tot-q"
                      type="number"
                      min={1}
                      value={totalQuestions}
                      onChange={(e) => setTotalQuestions(Number(e.target.value))}
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="ex-qpt" className="block text-xs font-medium text-slate-700">
                      Questions / Topic
                    </label>
                    <input
                      id="ex-qpt"
                      type="number"
                      min={1}
                      value={questionsPerTopic}
                      onChange={(e) => setQuestionsPerTopic(Number(e.target.value))}
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="ex-mps" className="block text-xs font-medium text-slate-700">
                      Max / Setter
                    </label>
                    <input
                      id="ex-mps"
                      type="number"
                      min={1}
                      value={maxPerSetter}
                      onChange={(e) => setMaxPerSetter(Number(e.target.value))}
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="ex-mpq" className="block text-xs font-medium text-slate-700">
                      Marks / Question
                    </label>
                    <input
                      id="ex-mpq"
                      type="number"
                      min={1}
                      value={marksPerQuestion}
                      onChange={(e) => setMarksPerQuestion(Number(e.target.value))}
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700">Total Marks</label>
                    <div className="mt-1 rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5 font-mono text-sm font-semibold text-slate-800 tabular-nums">
                      {computedTotalMarks}
                    </div>
                  </div>
                  <div>
                    <label htmlFor="ex-centres" className="block text-xs font-medium text-slate-700">
                      Target Centres
                    </label>
                    <input
                      id="ex-centres"
                      type="number"
                      min={1}
                      value={targetCentres}
                      onChange={(e) => setTargetCentres(Number(e.target.value))}
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-sm"
                    />
                  </div>
                </div>

                <div className="rounded-md border border-slate-200 bg-slate-50/70 p-3.5">
                  <div className="mb-2 flex items-center justify-between text-xs font-semibold text-slate-700">
                    <span>Difficulty Distribution Targets</span>
                    <span
                      className={`font-mono tabular-nums ${
                        formMathValid ? 'text-emerald-700' : 'text-red-700'
                      }`}
                    >
                      Sum: {diffSum} / {totalQuestions}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div>
                      <label htmlFor="ex-easy" className="block text-[11px] text-slate-600">
                        Easy
                      </label>
                      <input
                        id="ex-easy"
                        type="number"
                        min={0}
                        value={targetEasy}
                        onChange={(e) => setTargetEasy(Number(e.target.value))}
                        className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-sm"
                      />
                    </div>
                    <div>
                      <label htmlFor="ex-med" className="block text-[11px] text-slate-600">
                        Medium
                      </label>
                      <input
                        id="ex-med"
                        type="number"
                        min={0}
                        value={targetMedium}
                        onChange={(e) => setTargetMedium(Number(e.target.value))}
                        className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-sm"
                      />
                    </div>
                    <div>
                      <label htmlFor="ex-hard" className="block text-[11px] text-slate-600">
                        Hard
                      </label>
                      <input
                        id="ex-hard"
                        type="number"
                        min={0}
                        value={targetHard}
                        onChange={(e) => setTargetHard(Number(e.target.value))}
                        className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-sm"
                      />
                    </div>
                    <div>
                      <label htmlFor="ex-tol" className="block text-[11px] text-slate-600">
                        Tolerance (±)
                      </label>
                      <input
                        id="ex-tol"
                        type="number"
                        min={0}
                        value={diffTolerance}
                        onChange={(e) => setDiffTolerance(Number(e.target.value))}
                        className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-sm"
                      />
                    </div>
                  </div>
                  {!formMathValid && (
                    <p className="mt-2 text-xs text-red-700">
                      Easy + Medium + Hard must equal Questions / Paper ({totalQuestions}).
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
                  <button
                    type="button"
                    disabled={validating}
                    onClick={() => void handleValidate()}
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
                  >
                    <ShieldCheck className="h-4 w-4" />
                    {validating ? 'Validating...' : 'Validate Against Bank'}
                  </button>
                  <button
                    type="submit"
                    disabled={saving || !formMathValid}
                    className="rounded-md bg-[#0D1B2A] px-4 py-2 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-50 cursor-pointer"
                  >
                    {saving ? 'Saving...' : 'Save Configuration'}
                  </button>
                </div>
              </form>
            )}
          </div>

          {/* Live Validation Panel */}
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">Blueprint Validation Report</h2>
              {validation && (
                <StatusBadge
                  label={validation.is_valid ? 'Feasible' : 'Invalid'}
                  tone={validation.is_valid ? 'pass' : 'fail'}
                />
              )}
            </div>

            {validation ? (
              <div className="space-y-4">
                {validation.issues.length === 0 ? (
                  <div className="flex items-start gap-2.5 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
                    <div>
                      <div className="font-semibold">All constraint checks passed</div>
                      <p className="mt-0.5 text-emerald-800">
                        Ready to generate {validation.summary.requested_papers} unique centre papers.
                      </p>
                    </div>
                  </div>
                ) : (
                  <ul className="space-y-2">
                    {validation.issues.map((issue, idx) => (
                      <li
                        key={idx}
                        className={`flex items-start gap-2 rounded-md border p-3 text-xs ${
                          issue.severity === 'error'
                            ? 'border-red-200 bg-red-50 text-red-900'
                            : 'border-amber-200 bg-amber-50 text-amber-900'
                        }`}
                      >
                        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                        <div>
                          <div className="font-mono text-[11px] font-semibold">{issue.code}</div>
                          <div className="mt-0.5">{issue.message}</div>
                          {issue.remediation && (
                            <div className="mt-1 text-[11px] opacity-85">{issue.remediation}</div>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}

                <div>
                  <h3 className="mb-2 text-xs font-semibold text-slate-700">Per-Topic Feasibility</h3>
                  <div className="max-h-72 overflow-y-auto rounded border border-slate-200">
                    <table className="min-w-full divide-y divide-slate-200 text-xs">
                      <thead className="bg-slate-50 text-slate-600">
                        <tr>
                          <th className="px-3 py-2 text-left">Topic</th>
                          <th className="px-3 py-2 text-right">Eligible</th>
                          <th className="px-3 py-2 text-right">E / M / H</th>
                          <th className="px-3 py-2 text-right">Setters</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                        {validation.summary.topics.map((t) => (
                          <tr key={t.topic_id}>
                            <td className="px-3 py-1.5 font-semibold text-slate-800">{t.code}</td>
                            <td className="px-3 py-1.5 text-right">{t.eligible_count}</td>
                            <td className="px-3 py-1.5 text-right text-slate-600">
                              {t.easy}/{t.medium}/{t.hard}
                            </td>
                            <td className="px-3 py-1.5 text-right">{t.distinct_setters}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-sm text-slate-500">Select an exam to view validation results.</p>
            )}
          </div>
        </div>
      )}

      {createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">Create Exam Blueprint</h2>
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 cursor-pointer"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleCreateExam(e)} className="mt-4 space-y-4">
              <div>
                <label htmlFor="new-ex-code" className="block text-xs font-medium text-slate-700">
                  Exam Code
                </label>
                <input
                  id="new-ex-code"
                  required
                  placeholder="GP-2026-S2"
                  value={newCode}
                  onChange={(e) => setNewCode(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
                />
              </div>
              <div>
                <label htmlFor="new-ex-title" className="block text-xs font-medium text-slate-700">
                  Title
                </label>
                <input
                  id="new-ex-title"
                  required
                  placeholder="Session II Security Examination"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setCreateOpen(false)}
                  className="rounded-md border border-slate-300 px-3.5 py-2 text-xs font-medium text-slate-700 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="rounded-md bg-[#0D1B2A] px-4 py-2 text-xs font-medium text-white hover:bg-[#192D45] cursor-pointer"
                >
                  Create Blueprint
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
