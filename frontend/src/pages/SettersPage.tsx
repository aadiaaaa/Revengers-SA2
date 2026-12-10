import { useEffect, useMemo, useState } from 'react';
import { Edit3, Plus, Search, Trash2, X } from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { Setter, Topic } from '../types/api';

export function SettersPage({ onBankMutated }: { onBankMutated: () => Promise<void> }) {
  const [setters, setSetters] = useState<Setter[]>([]);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [deptFilter, setDeptFilter] = useState('');

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Setter | null>(null);
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [department, setDepartment] = useState('');
  const [primaryTopicId, setPrimaryTopicId] = useState<string>('');
  const [isActive, setIsActive] = useState(true);
  const [saving, setSaving] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [sData, tData] = await Promise.all([api.listSetters(), api.listTopics()]);
      setSetters(sData);
      setTopics(tData);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load setters.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const departments = useMemo(
    () => Array.from(new Set(setters.map((s) => s.department))).sort(),
    [setters]
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return setters.filter((s) => {
      if (deptFilter && s.department !== deptFilter) return false;
      if (!q) return true;
      return (
        s.code.toLowerCase().includes(q) ||
        s.name.toLowerCase().includes(q) ||
        s.email.toLowerCase().includes(q) ||
        s.department.toLowerCase().includes(q)
      );
    });
  }, [setters, search, deptFilter]);

  const openCreate = () => {
    setEditing(null);
    setCode(`SET-${String(setters.length + 1).padStart(3, '0')}`);
    setName('');
    setEmail('');
    setDepartment('Computer Science');
    setPrimaryTopicId(topics[0]?.id ? String(topics[0].id) : '');
    setIsActive(true);
    setModalOpen(true);
  };

  const openEdit = (s: Setter) => {
    setEditing(s);
    setCode(s.code);
    setName(s.name);
    setEmail(s.email);
    setDepartment(s.department);
    setPrimaryTopicId(s.primary_topic_id ? String(s.primary_topic_id) : '');
    setIsActive(s.is_active);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const payload = {
        code,
        name,
        email,
        department,
        primary_topic_id: primaryTopicId ? Number(primaryTopicId) : null,
        is_active: isActive,
      };
      if (editing) {
        await api.updateSetter(editing.id, payload);
      } else {
        await api.createSetter(payload);
      }
      setModalOpen(false);
      await load();
      await onBankMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save setter.');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (s: Setter) => {
    if (!window.confirm(`Delete setter ${s.code} (${s.name})?`)) return;
    setError(null);
    try {
      await api.deleteSetter(s.id);
      await load();
      await onBankMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete setter.');
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Question Setters</h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage paper setters, authoring quotas, and per-paper representation limits.
          </p>
        </div>
        <button
          type="button"
          onClick={openCreate}
          className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#192D45] cursor-pointer"
        >
          <Plus className="h-4 w-4" />
          Add Setter
        </button>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      <div className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-white p-3.5 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by setter code, name, email, or department..."
            className="w-full rounded-md border border-slate-300 py-1.5 pr-3 pl-9 text-sm focus:border-blue-600 focus:outline-none"
          />
        </div>
        <select
          value={deptFilter}
          onChange={(e) => setDeptFilter(e.target.value)}
          aria-label="Filter by department"
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm focus:border-blue-600 focus:outline-none"
        >
          <option value="">All Departments ({departments.length})</option>
          {departments.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
      </div>

      <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Code</th>
                <th className="px-4 py-3">Setter Name</th>
                <th className="px-4 py-3">Department</th>
                <th className="px-4 py-3">Primary Topic</th>
                <th className="px-4 py-3 text-right">Authored Qs</th>
                <th className="px-4 py-3 text-right">Bank Usage</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                    Loading setters...
                  </td>
                </tr>
              ) : filtered.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                    No matching setters found.
                  </td>
                </tr>
              ) : (
                filtered.map((s) => (
                  <tr key={s.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                      {s.code}
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{s.name}</div>
                      <div className="font-mono text-[11px] text-slate-500">{s.email}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-700">{s.department}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {s.primary_topic_name ?? 'Cross-topic'}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs tabular-nums">
                      <span className="font-semibold text-slate-900">{s.active_question_count}</span>
                      <span className="text-slate-400"> / {s.question_count}</span>
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs text-slate-700 tabular-nums">
                      {s.total_usage.toLocaleString()}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge label={s.is_active ? 'Active' : 'Inactive'} tone={s.is_active ? 'pass' : 'neutral'} />
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => openEdit(s)}
                          className="rounded p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900 cursor-pointer"
                          aria-label={`Edit ${s.code}`}
                        >
                          <Edit3 className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDelete(s)}
                          className="rounded p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-700 cursor-pointer"
                          aria-label={`Delete ${s.code}`}
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                {editing ? `Edit Setter ${editing.code}` : 'Register Question Setter'}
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
            <form onSubmit={(e) => void handleSave(e)} className="mt-4 space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="setter-code" className="block text-xs font-medium text-slate-700">
                    Code
                  </label>
                  <input
                    id="setter-code"
                    required
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm focus:border-blue-600 focus:outline-none"
                  />
                </div>
                <div>
                  <label htmlFor="setter-dept" className="block text-xs font-medium text-slate-700">
                    Department
                  </label>
                  <input
                    id="setter-dept"
                    required
                    value={department}
                    onChange={(e) => setDepartment(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
                  />
                </div>
              </div>
              <div>
                <label htmlFor="setter-name" className="block text-xs font-medium text-slate-700">
                  Full Name
                </label>
                <input
                  id="setter-name"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="setter-email" className="block text-xs font-medium text-slate-700">
                  Email Address
                </label>
                <input
                  id="setter-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm focus:border-blue-600 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="setter-topic" className="block text-xs font-medium text-slate-700">
                  Primary Topic
                </label>
                <select
                  id="setter-topic"
                  value={primaryTopicId}
                  onChange={(e) => setPrimaryTopicId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
                >
                  <option value="">None / Cross-topic</option>
                  {topics.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.code} — {t.name}
                    </option>
                  ))}
                </select>
              </div>
              <label className="flex items-center gap-2 text-sm text-slate-700">
                <input
                  type="checkbox"
                  checked={isActive}
                  onChange={(e) => setIsActive(e.target.checked)}
                  className="h-4 w-4 rounded border-slate-300"
                />
                Setter is active
              </label>
              <div className="flex justify-end gap-2 pt-2">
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
                  {saving ? 'Saving...' : 'Save Setter'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
