import { useCallback, useEffect, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Edit3,
  Plus,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { DifficultyBadge, StatusBadge } from '@/components/ui/status-badge';
import { CorbelPageHeader } from '@/components/ui/corbel-kit';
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
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type {
  BankExposureHealth,
  BulkImportResult,
  CorrectOption,
  DifficultyLevel,
  Question,
  QuestionExposureState,
  QuestionStatus,
  Setter,
  Topic,
} from '../types/api';

export function QuestionsPage({ onBankMutated }: { onBankMutated: () => Promise<void> }) {
  const [questions, setQuestions] = useState<Question[]>([]);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [setters, setSetters] = useState<Setter[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [topicFilter, setTopicFilter] = useState('');
  const [setterFilter, setSetterFilter] = useState('');
  const [diffFilter, setDiffFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [sortBy, setSortBy] = useState('id');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');

  // Create/Edit Modal
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Question | null>(null);
  const [formCode, setFormCode] = useState('');
  const [formTopicId, setFormTopicId] = useState('');
  const [formSetterId, setFormSetterId] = useState('');
  const [formStem, setFormStem] = useState('');
  const [formOptA, setFormOptA] = useState('');
  const [formOptB, setFormOptB] = useState('');
  const [formOptC, setFormOptC] = useState('');
  const [formOptD, setFormOptD] = useState('');
  const [formCorrect, setFormCorrect] = useState<CorrectOption>('A');
  const [formDiff, setFormDiff] = useState<DifficultyLevel>('medium');
  const [formMarks, setFormMarks] = useState(1);
  const [formStatus, setFormStatus] = useState<QuestionStatus>('active');
  const [saving, setSaving] = useState(false);

  // Import Modal
  const [importOpen, setImportOpen] = useState(false);
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState<BulkImportResult | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Question | null>(null);
  const [exposureHealth, setExposureHealth] = useState<BankExposureHealth | null>(null);

  useEffect(() => {
    void Promise.all([
      api.listTopics(),
      api.listSetters(),
      api.getExposureHealth().catch(() => null),
    ]).then(([t, s, eh]) => {
      setTopics(t);
      setSetters(s);
      setExposureHealth(eh);
    });
  }, []);

  const loadQuestions = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listQuestions({
        page,
        page_size: 25,
        search,
        topic_id: topicFilter,
        setter_id: setterFilter,
        difficulty: diffFilter,
        status: statusFilter,
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      setQuestions(res.items);
      setTotal(res.total);
      setTotalPages(res.total_pages);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load questions.');
    } finally {
      setLoading(false);
    }
  }, [page, search, topicFilter, setterFilter, diffFilter, statusFilter, sortBy, sortDir]);

  useEffect(() => {
    void loadQuestions();
  }, [loadQuestions]);

  const openCreate = () => {
    setEditing(null);
    setFormCode(`Q-${String(total + 1).padStart(4, '0')}`);
    setFormTopicId(topics[0]?.id ? String(topics[0].id) : '');
    setFormSetterId(setters[0]?.id ? String(setters[0].id) : '');
    setFormStem('');
    setFormOptA('');
    setFormOptB('');
    setFormOptC('');
    setFormOptD('');
    setFormCorrect('A');
    setFormDiff('medium');
    setFormMarks(1);
    setFormStatus('active');
    setModalOpen(true);
  };

  const openEdit = (q: Question) => {
    setEditing(q);
    setFormCode(q.code);
    setFormTopicId(String(q.topic_id));
    setFormSetterId(String(q.setter_id));
    setFormStem(q.stem);
    setFormOptA(q.option_a);
    setFormOptB(q.option_b);
    setFormOptC(q.option_c);
    setFormOptD(q.option_d);
    setFormCorrect(q.correct_option);
    setFormDiff(q.difficulty);
    setFormMarks(q.marks);
    setFormStatus(q.status);
    setModalOpen(true);
  };

  const handleSaveQuestion = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const payload = {
        code: formCode,
        topic_id: Number(formTopicId),
        setter_id: Number(formSetterId),
        stem: formStem,
        option_a: formOptA,
        option_b: formOptB,
        option_c: formOptC,
        option_d: formOptD,
        correct_option: formCorrect,
        difficulty: formDiff,
        marks: formMarks,
        status: formStatus,
      };
      if (editing) {
        await api.updateQuestion(editing.id, payload);
      } else {
        await api.createQuestion(payload);
      }
      setModalOpen(false);
      await loadQuestions();
      await onBankMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save question.');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = (q: Question) => {
    setDeleteTarget(q);
  };

  const confirmDeleteQuestion = async () => {
    if (!deleteTarget) return;
    setError(null);
    try {
      await api.deleteQuestion(deleteTarget.id);
      await loadQuestions();
      await onBankMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete question.');
    }
  };

  const handleImport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!importFile) return;
    setImporting(true);
    setError(null);
    try {
      const res = await api.importQuestionsFile(importFile);
      setImportResult(res);
      await loadQuestions();
      await onBankMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Import failed.');
    } finally {
      setImporting(false);
    }
  };

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(col);
      setSortDir('asc');
    }
    setPage(1);
  };

  return (
    <div className="space-y-5">
      <CorbelPageHeader
        eyebrow="Question Inventory"
        title="Question Bank"
        description={
          <span className="tabular-nums">
            {total.toLocaleString()} item(s) matching current filters. Verified SHA-256 stem deduplication.
          </span>
        }
        actions={
          <>
            <button
              type="button"
              onClick={() => {
                setImportResult(null);
                setImportFile(null);
                setImportOpen(true);
              }}
              className="gp-btn-secondary px-3.5 py-2 text-xs cursor-pointer"
            >
              <Upload className="h-4 w-4" />
              Import CSV / JSON
            </button>
            <button
              type="button"
              onClick={openCreate}
              className="gp-btn-primary px-3.5 py-2 text-xs cursor-pointer"
            >
              <Plus className="h-4 w-4" />
              Add Question
            </button>
          </>
        }
      />

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          {error}
        </div>
      )}

      {exposureHealth && (
        <div className="gp-card flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              size="sm"
              status={exposureHealth.can_satisfy_exam_constraints ? 'success' : 'failed'}
              label={exposureHealth.can_satisfy_exam_constraints ? 'Capacity Healthy' : 'Capacity Deficit'}
            />
            <span className="font-mono text-foreground">{exposureHealth.summary_line}</span>
          </div>
          <div className="font-mono text-[11px] text-muted-foreground tabular-nums">
            ACTIVE {exposureHealth.counts_by_state.ACTIVE} · REVIEW {exposureHealth.counts_by_state.REVIEW_REQUIRED} · RESTRICTED{' '}
            {exposureHealth.counts_by_state.RESTRICTED} · RETIRED {exposureHealth.counts_by_state.RETIRED}
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="gp-card grid grid-cols-1 gap-2.5 p-3.5 md:grid-cols-12">
        <div className="relative md:col-span-4">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-muted-foreground" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by code or question stem..."
            className="gp-input w-full py-1.5 pr-3 pl-9 text-sm"
          />
        </div>
        <select
          value={topicFilter}
          onChange={(e) => {
            setTopicFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by topic"
          className="gp-input px-2.5 py-1.5 text-sm md:col-span-3"
        >
          <option value="">All Topics ({topics.length})</option>
          {topics.map((t) => (
            <option key={t.id} value={t.id}>
              {t.code} — {t.name}
            </option>
          ))}
        </select>
        <select
          value={setterFilter}
          onChange={(e) => {
            setSetterFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by setter"
          className="gp-input px-2.5 py-1.5 text-sm md:col-span-2"
        >
          <option value="">All Setters ({setters.length})</option>
          {setters.map((s) => (
            <option key={s.id} value={s.id}>
              {s.code} ({s.name})
            </option>
          ))}
        </select>
        <select
          value={diffFilter}
          onChange={(e) => {
            setDiffFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by difficulty"
          className="gp-input px-2.5 py-1.5 text-sm md:col-span-1"
        >
          <option value="">Difficulty</option>
          <option value="easy">Easy</option>
          <option value="medium">Medium</option>
          <option value="hard">Hard</option>
        </select>
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by status"
          className="gp-input px-2.5 py-1.5 text-sm md:col-span-2"
        >
          <option value="">All Statuses</option>
          <option value="active">Active</option>
          <option value="draft">Draft</option>
          <option value="retired">Retired</option>
        </select>
      </div>

      {/* Questions Table */}
      <div className="gp-card overflow-hidden">
        <Table containerClassName="max-h-[600px] overflow-y-auto">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="px-3 py-3">
                <button
                  type="button"
                  onClick={() => toggleSort('code')}
                  className="inline-flex items-center gap-1 hover:text-foreground cursor-pointer"
                >
                  Code
                </button>
              </TableHead>
              <TableHead className="px-3 py-3">Topic</TableHead>
              <TableHead className="px-3 py-3">Setter</TableHead>
              <TableHead className="px-3 py-3">Question Stem</TableHead>
              <TableHead className="px-3 py-3">
                <button
                  type="button"
                  onClick={() => toggleSort('difficulty')}
                  className="inline-flex items-center gap-1 hover:text-foreground cursor-pointer"
                >
                  Difficulty
                </button>
              </TableHead>
              <TableHead className="px-3 py-3 text-right">
                <button
                  type="button"
                  onClick={() => toggleSort('usage_count')}
                  className="inline-flex items-center gap-1 hover:text-foreground cursor-pointer"
                >
                  Usage
                </button>
              </TableHead>
              <TableHead className="px-3 py-3">Status</TableHead>
              <TableHead className="px-3 py-3 text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-10 text-center text-muted-foreground">
                  Loading question bank...
                </TableCell>
              </TableRow>
            ) : questions.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-10 text-center text-muted-foreground">
                  No questions match your current filters.
                </TableCell>
              </TableRow>
            ) : (
              questions.map((q) => (
                <TableRow key={q.id}>
                  <TableCell className="px-3 py-2.5 font-mono text-xs font-semibold text-foreground whitespace-nowrap">
                    {q.code}
                  </TableCell>
                  <TableCell className="px-3 py-2.5 font-mono text-xs text-muted-foreground whitespace-nowrap">
                    {q.topic_code}
                  </TableCell>
                  <TableCell className="px-3 py-2.5 text-xs text-muted-foreground whitespace-nowrap">
                    <span className="font-mono">{q.setter_code}</span>
                  </TableCell>
                  <TableCell className="px-3 py-2.5 max-w-md truncate text-xs text-foreground">
                    {q.stem}
                  </TableCell>
                  <TableCell className="px-3 py-2.5">
                    <DifficultyBadge difficulty={q.difficulty} />
                  </TableCell>
                  <TableCell className="px-3 py-2.5 text-right font-mono text-xs font-medium text-foreground tabular-nums">
                    {q.usage_count}
                  </TableCell>
                  <TableCell className="px-3 py-2.5">
                    <StatusBadge
                      size="sm"
                      status={
                        q.status === 'active'
                          ? 'success'
                          : q.status === 'draft'
                            ? 'pending'
                            : 'expired'
                      }
                      label={q.status}
                    />
                  </TableCell>
                  <TableCell className="px-3 py-2.5 text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-1.5">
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
                              {q.topic_name} ({q.topic_code}) · Setter: {q.setter_name} ({q.setter_code})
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
                              <span>Difficulty: {q.difficulty}</span>
                              <span>Marks: {q.marks}</span>
                              <span>Usage Count: {q.usage_count}</span>
                              <span>Exposure: {q.exposure_state ?? 'ACTIVE'}</span>
                              <span className="truncate">Hash: {q.content_hash.slice(0, 20)}...</span>
                            </div>
                            <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
                              {(['ACTIVE', 'REVIEW_REQUIRED', 'RESTRICTED', 'RETIRED'] as QuestionExposureState[]).map(
                                (st) => (
                                  <Button
                                    key={st}
                                    size="sm"
                                    variant={(q.exposure_state ?? 'ACTIVE') === st ? 'default' : 'outline'}
                                    onClick={async () => {
                                      const res = await api.transitionQuestionExposure(q.id, {
                                        new_state: st,
                                        reason: `Manual transition to ${st} from Question Bank console`,
                                      });
                                      setExposureHealth(res.bank_health);
                                      await loadQuestions();
                                      await onBankMutated();
                                    }}
                                  >
                                    {st}
                                  </Button>
                                ),
                              )}
                            </div>
                          </div>
                        </DialogContent>
                      </Dialog>
                      <button
                        type="button"
                        onClick={() => openEdit(q)}
                        className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
                        aria-label={`Edit ${q.code}`}
                      >
                        <Edit3 className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(q)}
                        className="rounded-lg p-1.5 text-muted-foreground hover:bg-destructive/10 hover:text-destructive cursor-pointer"
                        aria-label={`Delete ${q.code}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
          <TableFooter>
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={8} className="px-4 py-3 text-xs font-normal text-muted-foreground">
                <div className="flex items-center justify-between">
                  <div className="tabular-nums">
                    Page <span className="font-mono font-semibold text-foreground">{page}</span> of{' '}
                    <span className="font-mono font-semibold text-foreground">{totalPages}</span> ({total.toLocaleString()} total)
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                    >
                      <ChevronLeft className="h-3.5 w-3.5" />
                      Prev
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={page >= totalPages}
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    >
                      Next
                      <ChevronRight className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              </TableCell>
            </TableRow>
          </TableFooter>
        </Table>
      </div>

      {/* Add / Edit Question Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-border bg-card p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-foreground">
                {editing ? `Edit Question ${editing.code}` : 'Add Bank Question'}
              </h2>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleSaveQuestion(e)} className="mt-4 space-y-3.5">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label htmlFor="q-code" className="block text-xs font-medium text-foreground/90">
                    Code
                  </label>
                  <input
                    id="q-code"
                    required
                    value={formCode}
                    onChange={(e) => setFormCode(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-1.5 font-mono text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-topic" className="block text-xs font-medium text-foreground/90">
                    Topic
                  </label>
                  <select
                    id="q-topic"
                    required
                    value={formTopicId}
                    onChange={(e) => setFormTopicId(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
                  >
                    {topics.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.code} — {t.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="q-setter" className="block text-xs font-medium text-foreground/90">
                    Setter
                  </label>
                  <select
                    id="q-setter"
                    required
                    value={formSetterId}
                    onChange={(e) => setFormSetterId(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
                  >
                    {setters.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.code} — {s.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div>
                <label htmlFor="q-stem" className="block text-xs font-medium text-foreground/90">
                  Question Stem
                </label>
                <textarea
                  id="q-stem"
                  required
                  rows={3}
                  value={formStem}
                  onChange={(e) => setFormStem(e.target.value)}
                  className="gp-input mt-1 w-full px-3 py-2 text-sm"
                />
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="q-opt-a" className="block text-xs font-medium text-foreground/90">
                    Option A
                  </label>
                  <input
                    id="q-opt-a"
                    required
                    value={formOptA}
                    onChange={(e) => setFormOptA(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-opt-b" className="block text-xs font-medium text-foreground/90">
                    Option B
                  </label>
                  <input
                    id="q-opt-b"
                    required
                    value={formOptB}
                    onChange={(e) => setFormOptB(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-opt-c" className="block text-xs font-medium text-foreground/90">
                    Option C
                  </label>
                  <input
                    id="q-opt-c"
                    required
                    value={formOptC}
                    onChange={(e) => setFormOptC(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-opt-d" className="block text-xs font-medium text-foreground/90">
                    Option D
                  </label>
                  <input
                    id="q-opt-d"
                    required
                    value={formOptD}
                    onChange={(e) => setFormOptD(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div>
                  <label htmlFor="q-correct" className="block text-xs font-medium text-foreground/90">
                    Correct Key
                  </label>
                  <select
                    id="q-correct"
                    value={formCorrect}
                    onChange={(e) => setFormCorrect(e.target.value as CorrectOption)}
                    className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
                  >
                    <option value="A">A</option>
                    <option value="B">B</option>
                    <option value="C">C</option>
                    <option value="D">D</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="q-diff" className="block text-xs font-medium text-foreground/90">
                    Difficulty
                  </label>
                  <select
                    id="q-diff"
                    value={formDiff}
                    onChange={(e) => setFormDiff(e.target.value as DifficultyLevel)}
                    className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
                  >
                    <option value="easy">Easy</option>
                    <option value="medium">Medium</option>
                    <option value="hard">Hard</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="q-marks" className="block text-xs font-medium text-foreground/90">
                    Marks
                  </label>
                  <input
                    id="q-marks"
                    type="number"
                    min={1}
                    max={20}
                    value={formMarks}
                    onChange={(e) => setFormMarks(Number(e.target.value))}
                    className="gp-input mt-1 w-full px-3 py-1.5 font-mono text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-status" className="block text-xs font-medium text-foreground/90">
                    Status
                  </label>
                  <select
                    id="q-status"
                    value={formStatus}
                    onChange={(e) => setFormStatus(e.target.value as QuestionStatus)}
                    className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
                  >
                    <option value="active">Active</option>
                    <option value="draft">Draft</option>
                    <option value="retired">Retired</option>
                  </select>
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="gp-btn-secondary px-3.5 py-2 text-xs cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="gp-btn-primary px-4 py-2 text-xs cursor-pointer"
                >
                  {saving ? 'Saving...' : 'Save Question'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Bulk Import Modal */}
      {importOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-lg rounded-2xl border border-border bg-card p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-foreground">Bulk Import Questions (CSV / JSON)</h2>
              <button
                type="button"
                onClick={() => setImportOpen(false)}
                className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">
              Include columns: <code className="rounded bg-muted px-1">code</code>,{' '}
              <code className="rounded bg-muted px-1">topic_code</code>,{' '}
              <code className="rounded bg-muted px-1">setter_code</code>,{' '}
              <code className="rounded bg-muted px-1">stem</code>,{' '}
              <code className="rounded bg-muted px-1">option_a..d</code>,{' '}
              <code className="rounded bg-muted px-1">correct_option</code>,{' '}
              <code className="rounded bg-muted px-1">difficulty</code>.
            </p>
            <form onSubmit={(e) => void handleImport(e)} className="mt-4 space-y-4">
              <input
                type="file"
                accept=".csv,.json"
                required
                onChange={(e) => setImportFile(e.target.files?.[0] ?? null)}
                className="block w-full rounded-lg border border-border px-3 py-2 text-xs file:mr-3 file:rounded-md file:border-0 file:bg-muted file:px-3 file:py-1 file:text-xs file:font-medium"
              />
              {importResult && (
                <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/10 p-3 text-xs text-emerald-700 dark:text-emerald-300">
                  <div>
                    Inserted: <strong className="font-mono">{importResult.inserted}</strong> · Skipped duplicates:{' '}
                    <strong className="font-mono">{importResult.skipped_duplicates}</strong>
                  </div>
                  {importResult.errors.length > 0 && (
                    <ul className="mt-2 list-disc pl-4 text-destructive">
                      {importResult.errors.map((eMsg, idx) => (
                        <li key={idx}>{eMsg}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setImportOpen(false)}
                  className="gp-btn-secondary px-3.5 py-2 text-xs cursor-pointer"
                >
                  Close
                </button>
                <button
                  type="submit"
                  disabled={!importFile || importing}
                  className="gp-btn-primary px-4 py-2 text-xs cursor-pointer"
                >
                  {importing ? 'Importing...' : 'Upload & Import'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <ConfirmActionDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title="Delete this question?"
        description={
          deleteTarget
            ? `This action will remove question ${deleteTarget.code} from the question bank. Continue only if you are sure.`
            : ''
        }
        confirmLabel="Delete Question"
        tone="destructive"
        onConfirm={confirmDeleteQuestion}
      />
    </div>
  );
}
