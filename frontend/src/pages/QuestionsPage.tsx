import { useCallback, useEffect, useState } from 'react';
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Edit3,
  Plus,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { DifficultyBadge, StatusBadge } from '../components/StatusBadge';
import type {
  BulkImportResult,
  CorrectOption,
  DifficultyLevel,
  Question,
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

  const [expandedId, setExpandedId] = useState<number | null>(null);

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

  useEffect(() => {
    void Promise.all([api.listTopics(), api.listSetters()]).then(([t, s]) => {
      setTopics(t);
      setSetters(s);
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

  const handleDelete = async (q: Question) => {
    if (!window.confirm(`Delete question ${q.code}?`)) return;
    setError(null);
    try {
      await api.deleteQuestion(q.id);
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
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Question Bank</h1>
          <p className="mt-1 text-sm text-slate-600 tabular-nums">
            {total.toLocaleString()} item(s) matching current filters. Verified SHA-256 stem deduplication.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setImportResult(null);
              setImportFile(null);
              setImportOpen(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <Upload className="h-4 w-4" />
            Import CSV / JSON
          </button>
          <button
            type="button"
            onClick={openCreate}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#192D45] cursor-pointer"
          >
            <Plus className="h-4 w-4" />
            Add Question
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Filter Bar */}
      <div className="grid grid-cols-1 gap-2.5 rounded-lg border border-[#E2E8F0] bg-white p-3.5 md:grid-cols-12">
        <div className="relative md:col-span-4">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by code or question stem..."
            className="w-full rounded-md border border-slate-300 py-1.5 pr-3 pl-9 text-sm focus:border-blue-600 focus:outline-none"
          />
        </div>
        <select
          value={topicFilter}
          onChange={(e) => {
            setTopicFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by topic"
          className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm md:col-span-3"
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
          className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm md:col-span-2"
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
          className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm md:col-span-1"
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
          className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm md:col-span-2"
        >
          <option value="">All Statuses</option>
          <option value="active">Active</option>
          <option value="draft">Draft</option>
          <option value="retired">Retired</option>
        </select>
      </div>

      {/* Questions Table */}
      <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold text-slate-600">
              <tr>
                <th className="w-8 px-3 py-3" />
                <th className="px-3 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('code')}
                    className="inline-flex items-center gap-1 hover:text-slate-900 cursor-pointer"
                  >
                    Code
                  </button>
                </th>
                <th className="px-3 py-3">Topic</th>
                <th className="px-3 py-3">Setter</th>
                <th className="px-3 py-3">Question Stem</th>
                <th className="px-3 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('difficulty')}
                    className="inline-flex items-center gap-1 hover:text-slate-900 cursor-pointer"
                  >
                    Difficulty
                  </button>
                </th>
                <th className="px-3 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => toggleSort('usage_count')}
                    className="inline-flex items-center gap-1 hover:text-slate-900 cursor-pointer"
                  >
                    Usage
                  </button>
                </th>
                <th className="px-3 py-3">Status</th>
                <th className="px-3 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-slate-500">
                    Loading question bank...
                  </td>
                </tr>
              ) : questions.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-slate-500">
                    No questions match your current filters.
                  </td>
                </tr>
              ) : (
                questions.map((q) => {
                  const isOpen = expandedId === q.id;
                  return (
                    <>
                      <tr key={q.id} className="hover:bg-slate-50/70">
                        <td className="px-3 py-2.5">
                          <button
                            type="button"
                            onClick={() => setExpandedId(isOpen ? null : q.id)}
                            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
                            aria-label={isOpen ? `Collapse ${q.code}` : `Inspect ${q.code}`}
                          >
                            {isOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                          </button>
                        </td>
                        <td className="px-3 py-2.5 font-mono text-xs font-semibold text-slate-900 whitespace-nowrap">
                          {q.code}
                        </td>
                        <td className="px-3 py-2.5 font-mono text-xs text-slate-700 whitespace-nowrap">
                          {q.topic_code}
                        </td>
                        <td className="px-3 py-2.5 text-xs text-slate-700 whitespace-nowrap">
                          <span className="font-mono">{q.setter_code}</span>
                        </td>
                        <td className="px-3 py-2.5 max-w-md truncate text-xs text-slate-800">{q.stem}</td>
                        <td className="px-3 py-2.5">
                          <DifficultyBadge difficulty={q.difficulty} />
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono text-xs font-medium text-slate-800 tabular-nums">
                          {q.usage_count}
                        </td>
                        <td className="px-3 py-2.5">
                          <StatusBadge
                            label={q.status}
                            tone={q.status === 'active' ? 'pass' : q.status === 'draft' ? 'warn' : 'neutral'}
                          />
                        </td>
                        <td className="px-3 py-2.5 text-right whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => openEdit(q)}
                            className="rounded p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900 cursor-pointer"
                            aria-label={`Edit ${q.code}`}
                          >
                            <Edit3 className="h-4 w-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleDelete(q)}
                            className="rounded p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-700 cursor-pointer"
                            aria-label={`Delete ${q.code}`}
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </td>
                      </tr>
                      {isOpen && (
                        <tr key={`${q.id}-detail`} className="bg-slate-50/80">
                          <td colSpan={9} className="px-6 py-4 text-xs">
                            <div className="space-y-3">
                              <div className="font-medium text-slate-900">{q.stem}</div>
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
                                      className={`rounded border px-3 py-2 ${
                                        isKey
                                          ? 'border-emerald-300 bg-emerald-50/70 text-emerald-950'
                                          : 'border-slate-200 bg-white text-slate-700'
                                      }`}
                                    >
                                      <span className="font-mono font-semibold">{opt}.</span> {text}{' '}
                                      {isKey && (
                                        <span className="ml-1 font-mono text-[10px] font-semibold text-emerald-700">
                                          [KEY]
                                        </span>
                                      )}
                                    </div>
                                  );
                                })}
                              </div>
                              <div className="flex flex-wrap items-center gap-4 font-mono text-[11px] text-slate-500">
                                <span>Topic: {q.topic_name}</span>
                                <span>Setter: {q.setter_name}</span>
                                <span>Marks: {q.marks}</span>
                                <span className="truncate">Hash: {q.content_hash.slice(0, 20)}...</span>
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        <div className="flex items-center justify-between border-t border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
          <div className="tabular-nums">
            Page <span className="font-mono font-semibold">{page}</span> of{' '}
            <span className="font-mono font-semibold">{totalPages}</span> ({total.toLocaleString()} total)
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2.5 py-1 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2.5 py-1 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Add / Edit Question Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4" role="dialog" aria-modal="true">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                {editing ? `Edit Question ${editing.code}` : 'Add Bank Question'}
              </h2>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleSaveQuestion(e)} className="mt-4 space-y-3.5">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label htmlFor="q-code" className="block text-xs font-medium text-slate-700">
                    Code
                  </label>
                  <input
                    id="q-code"
                    required
                    value={formCode}
                    onChange={(e) => setFormCode(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-topic" className="block text-xs font-medium text-slate-700">
                    Topic
                  </label>
                  <select
                    id="q-topic"
                    required
                    value={formTopicId}
                    onChange={(e) => setFormTopicId(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                  >
                    {topics.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.code} — {t.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="q-setter" className="block text-xs font-medium text-slate-700">
                    Setter
                  </label>
                  <select
                    id="q-setter"
                    required
                    value={formSetterId}
                    onChange={(e) => setFormSetterId(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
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
                <label htmlFor="q-stem" className="block text-xs font-medium text-slate-700">
                  Question Stem
                </label>
                <textarea
                  id="q-stem"
                  required
                  rows={3}
                  value={formStem}
                  onChange={(e) => setFormStem(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="q-opt-a" className="block text-xs font-medium text-slate-700">
                    Option A
                  </label>
                  <input
                    id="q-opt-a"
                    required
                    value={formOptA}
                    onChange={(e) => setFormOptA(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-opt-b" className="block text-xs font-medium text-slate-700">
                    Option B
                  </label>
                  <input
                    id="q-opt-b"
                    required
                    value={formOptB}
                    onChange={(e) => setFormOptB(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-opt-c" className="block text-xs font-medium text-slate-700">
                    Option C
                  </label>
                  <input
                    id="q-opt-c"
                    required
                    value={formOptC}
                    onChange={(e) => setFormOptC(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-opt-d" className="block text-xs font-medium text-slate-700">
                    Option D
                  </label>
                  <input
                    id="q-opt-d"
                    required
                    value={formOptD}
                    onChange={(e) => setFormOptD(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div>
                  <label htmlFor="q-correct" className="block text-xs font-medium text-slate-700">
                    Correct Key
                  </label>
                  <select
                    id="q-correct"
                    value={formCorrect}
                    onChange={(e) => setFormCorrect(e.target.value as CorrectOption)}
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                  >
                    <option value="A">A</option>
                    <option value="B">B</option>
                    <option value="C">C</option>
                    <option value="D">D</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="q-diff" className="block text-xs font-medium text-slate-700">
                    Difficulty
                  </label>
                  <select
                    id="q-diff"
                    value={formDiff}
                    onChange={(e) => setFormDiff(e.target.value as DifficultyLevel)}
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                  >
                    <option value="easy">Easy</option>
                    <option value="medium">Medium</option>
                    <option value="hard">Hard</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="q-marks" className="block text-xs font-medium text-slate-700">
                    Marks
                  </label>
                  <input
                    id="q-marks"
                    type="number"
                    min={1}
                    max={20}
                    value={formMarks}
                    onChange={(e) => setFormMarks(Number(e.target.value))}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="q-status" className="block text-xs font-medium text-slate-700">
                    Status
                  </label>
                  <select
                    id="q-status"
                    value={formStatus}
                    onChange={(e) => setFormStatus(e.target.value as QuestionStatus)}
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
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
                  className="rounded-md border border-slate-300 px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-md bg-[#0D1B2A] px-4 py-2 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-60 cursor-pointer"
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
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-lg rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">Bulk Import Questions (CSV / JSON)</h2>
              <button
                type="button"
                onClick={() => setImportOpen(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-2 text-xs text-slate-600">
              Include columns: <code className="rounded bg-slate-100 px-1">code</code>,{' '}
              <code className="rounded bg-slate-100 px-1">topic_code</code>,{' '}
              <code className="rounded bg-slate-100 px-1">setter_code</code>,{' '}
              <code className="rounded bg-slate-100 px-1">stem</code>,{' '}
              <code className="rounded bg-slate-100 px-1">option_a..d</code>,{' '}
              <code className="rounded bg-slate-100 px-1">correct_option</code>,{' '}
              <code className="rounded bg-slate-100 px-1">difficulty</code>.
            </p>
            <form onSubmit={(e) => void handleImport(e)} className="mt-4 space-y-4">
              <input
                type="file"
                accept=".csv,.json"
                required
                onChange={(e) => setImportFile(e.target.files?.[0] ?? null)}
                className="block w-full rounded-md border border-slate-300 px-3 py-2 text-xs file:mr-3 file:rounded file:border-0 file:bg-slate-100 file:px-3 file:py-1 file:text-xs file:font-medium"
              />
              {importResult && (
                <div className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
                  <div>
                    Inserted: <strong className="font-mono">{importResult.inserted}</strong> · Skipped duplicates:{' '}
                    <strong className="font-mono">{importResult.skipped_duplicates}</strong>
                  </div>
                  {importResult.errors.length > 0 && (
                    <ul className="mt-2 list-disc pl-4 text-red-700">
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
                  className="rounded-md border border-slate-300 px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  Close
                </button>
                <button
                  type="submit"
                  disabled={!importFile || importing}
                  className="rounded-md bg-[#0D1B2A] px-4 py-2 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-60 cursor-pointer"
                >
                  {importing ? 'Importing...' : 'Upload & Import'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
