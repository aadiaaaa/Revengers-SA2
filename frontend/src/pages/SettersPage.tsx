import { useEffect, useMemo, useState } from 'react';
import { Edit3, Plus, Search, Trash2, X } from 'lucide-react';
import { api } from '../api/client';
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { StatusBadge } from '@/components/ui/status-badge';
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
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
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
  const [deleteTarget, setDeleteTarget] = useState<Setter | null>(null);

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

  const handleDelete = (s: Setter) => {
    setDeleteTarget(s);
  };

  const confirmDeleteSetter = async () => {
    if (!deleteTarget) return;
    setError(null);
    try {
      await api.deleteSetter(deleteTarget.id);
      await load();
      await onBankMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete setter.');
    }
  };

  return (
    <div className="space-y-5">
      <CorbelPageHeader
        eyebrow="Authoring & Quotas"
        title="Question Setters"
        description="Manage paper setters, authoring quotas, and per-paper representation limits."
        actions={
          <button
            type="button"
            onClick={openCreate}
            className="gp-btn-primary px-3.5 py-2 text-xs cursor-pointer"
          >
            <Plus className="h-4 w-4" />
            Add Setter
          </button>
        }
      />

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          {error}
        </div>
      )}

      <div className="gp-card flex flex-col gap-3 p-3.5 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-muted-foreground" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by setter code, name, email, or department..."
            className="gp-input w-full py-1.5 pr-3 pl-9 text-sm"
          />
        </div>
        <select
          value={deptFilter}
          onChange={(e) => setDeptFilter(e.target.value)}
          aria-label="Filter by department"
          className="gp-input px-3 py-1.5 text-sm"
        >
          <option value="">All Departments ({departments.length})</option>
          {departments.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
      </div>

      <div className="gp-card overflow-hidden">
        <Table containerClassName="max-h-[560px] overflow-y-auto">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Code</TableHead>
              <TableHead>Setter Name</TableHead>
              <TableHead>Department</TableHead>
              <TableHead>Primary Topic</TableHead>
              <TableHead className="text-right">Authored Qs</TableHead>
              <TableHead className="text-right">Bank Usage</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-8 text-center text-muted-foreground">
                  Loading setters...
                </TableCell>
              </TableRow>
            ) : filtered.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-8 text-center text-muted-foreground">
                  No matching setters found.
                </TableCell>
              </TableRow>
            ) : (
              filtered.map((s) => (
                <TableRow key={s.id}>
                  <TableCell className="font-mono text-xs font-semibold text-foreground">
                    {s.code}
                  </TableCell>
                  <TableCell>
                    <div className="font-medium text-foreground">{s.name}</div>
                    <div className="font-mono text-[11px] text-muted-foreground">{s.email}</div>
                  </TableCell>
                  <TableCell className="text-xs text-foreground/90">{s.department}</TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    {s.primary_topic_name ?? 'Cross-topic'}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">
                    <span className="font-semibold text-foreground">{s.active_question_count}</span>
                    <span className="text-muted-foreground"> / {s.question_count}</span>
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs text-foreground/90 tabular-nums">
                    {s.total_usage.toLocaleString()}
                  </TableCell>
                  <TableCell>
                    <StatusBadge
                      size="sm"
                      status={s.is_active ? 'success' : 'expired'}
                      label={s.is_active ? 'Active' : 'Inactive'}
                    />
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <Dialog>
                        <DialogTrigger asChild>
                          <Button size="sm" variant="outline">
                            View Details
                          </Button>
                        </DialogTrigger>
                        <DialogContent>
                          <DialogHeader>
                            <DialogTitle>{s.name}</DialogTitle>
                            <DialogDescription>
                              Setter <span className="font-mono font-semibold text-foreground">{s.code}</span> · {s.department}
                            </DialogDescription>
                          </DialogHeader>
                          <div className="grid grid-cols-2 gap-3 text-xs">
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Email</div>
                              <div className="mt-1 font-mono text-foreground break-all">{s.email}</div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Primary Topic</div>
                              <div className="mt-1 font-medium text-foreground">
                                {s.primary_topic_name ?? 'Cross-topic'}
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Authored Questions</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {s.active_question_count} active / {s.question_count} total
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Cumulative Bank Usage</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {s.total_usage.toLocaleString()}
                              </div>
                            </div>
                          </div>
                        </DialogContent>
                      </Dialog>
                      <button
                        type="button"
                        onClick={() => openEdit(s)}
                        className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
                        aria-label={`Edit ${s.code}`}
                      >
                        <Edit3 className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(s)}
                        className="rounded-lg p-1.5 text-muted-foreground hover:bg-destructive/10 hover:text-destructive cursor-pointer"
                        aria-label={`Delete ${s.code}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-foreground">
                {editing ? `Edit Setter ${editing.code}` : 'Register Question Setter'}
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
            <form onSubmit={(e) => void handleSave(e)} className="mt-4 space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="setter-code" className="block text-xs font-medium text-foreground/90">
                    Code
                  </label>
                  <input
                    id="setter-code"
                    required
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-2 font-mono text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="setter-dept" className="block text-xs font-medium text-foreground/90">
                    Department
                  </label>
                  <input
                    id="setter-dept"
                    required
                    value={department}
                    onChange={(e) => setDepartment(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-2 text-sm"
                  />
                </div>
              </div>
              <div>
                <label htmlFor="setter-name" className="block text-xs font-medium text-foreground/90">
                  Full Name
                </label>
                <input
                  id="setter-name"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="gp-input mt-1 w-full px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="setter-email" className="block text-xs font-medium text-foreground/90">
                  Email Address
                </label>
                <input
                  id="setter-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="gp-input mt-1 w-full px-3 py-2 font-mono text-sm"
                />
              </div>
              <div>
                <label htmlFor="setter-topic" className="block text-xs font-medium text-foreground/90">
                  Primary Topic
                </label>
                <select
                  id="setter-topic"
                  value={primaryTopicId}
                  onChange={(e) => setPrimaryTopicId(e.target.value)}
                  className="gp-input mt-1 w-full px-3 py-2 text-sm"
                >
                  <option value="">None / Cross-topic</option>
                  {topics.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.code} — {t.name}
                    </option>
                  ))}
                </select>
              </div>
              <label className="flex items-center gap-2 text-sm text-foreground/90">
                <input
                  type="checkbox"
                  checked={isActive}
                  onChange={(e) => setIsActive(e.target.checked)}
                  className="h-4 w-4 rounded border-border text-[var(--chart-2)] focus:ring-[#6D28D9]"
                />
                Setter is active
              </label>
              <div className="flex justify-end gap-2 pt-2">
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
                  {saving ? 'Saving...' : 'Save Setter'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <ConfirmActionDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title="Delete this question setter?"
        description={
          deleteTarget
            ? `This action will remove setter ${deleteTarget.code} (${deleteTarget.name}) from the registry.`
            : ''
        }
        confirmLabel="Delete Setter"
        tone="destructive"
        onConfirm={confirmDeleteSetter}
      />
    </div>
  );
}
