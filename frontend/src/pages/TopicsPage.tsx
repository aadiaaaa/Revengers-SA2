import { useEffect, useState } from 'react';
import { Plus, Trash2, Edit3, X } from 'lucide-react';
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
import type { Topic } from '../types/api';

export function TopicsPage({ onBankMutated }: { onBankMutated: () => Promise<void> }) {
  const [topics, setTopics] = useState<Topic[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Topic | null>(null);

  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [displayOrder, setDisplayOrder] = useState(1);
  const [isActive, setIsActive] = useState(true);
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Topic | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listTopics();
      setTopics(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load topics.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const openCreate = () => {
    setEditing(null);
    setCode(`TOP-${String(topics.length + 1).padStart(2, '0')}`);
    setName('');
    setDescription('');
    setDisplayOrder(topics.length + 1);
    setIsActive(true);
    setModalOpen(true);
  };

  const openEdit = (t: Topic) => {
    setEditing(t);
    setCode(t.code);
    setName(t.name);
    setDescription(t.description ?? '');
    setDisplayOrder(t.display_order);
    setIsActive(t.is_active);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      if (editing) {
        await api.updateTopic(editing.id, {
          code,
          name,
          description: description || null,
          display_order: displayOrder,
          is_active: isActive,
        });
      } else {
        await api.createTopic({
          code,
          name,
          description: description || null,
          display_order: displayOrder,
          is_active: isActive,
        });
      }
      setModalOpen(false);
      await load();
      await onBankMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save topic.');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = (t: Topic) => {
    setDeleteTarget(t);
  };

  const confirmDeleteTopic = async () => {
    if (!deleteTarget) return;
    setError(null);
    try {
      await api.deleteTopic(deleteTarget.id);
      await load();
      await onBankMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete topic.');
    }
  };

  return (
    <div className="space-y-5">
      <CorbelPageHeader
        eyebrow="Question Bank Structure"
        title="Syllabus Topics"
        description="Manage topic domains and verify per-topic question quotas and difficulty supply."
        actions={
          <button
            type="button"
            onClick={openCreate}
            className="gp-btn-primary px-3.5 py-2 text-xs cursor-pointer"
          >
            <Plus className="h-4 w-4" />
            Add Topic
          </button>
        }
      />

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          {error}
        </div>
      )}

      <div className="gp-card overflow-hidden">
        <Table containerClassName="max-h-[560px] overflow-y-auto">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Order</TableHead>
              <TableHead>Code</TableHead>
              <TableHead>Topic Name</TableHead>
              <TableHead className="text-right">Active / Total</TableHead>
              <TableHead className="text-right">Easy / Med / Hard</TableHead>
              <TableHead className="text-right">Bank Usage</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-8 text-center text-muted-foreground">
                  Loading syllabus topics...
                </TableCell>
              </TableRow>
            ) : topics.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-8 text-center text-muted-foreground">
                  No topics configured yet.
                </TableCell>
              </TableRow>
            ) : (
              topics.map((t) => (
                <TableRow key={t.id}>
                  <TableCell className="font-mono text-xs text-muted-foreground tabular-nums">
                    {t.display_order}
                  </TableCell>
                  <TableCell className="font-mono text-xs font-semibold text-foreground">
                    {t.code}
                  </TableCell>
                  <TableCell>
                    <div className="font-medium text-foreground">{t.name}</div>
                    {t.description && (
                      <div className="mt-0.5 max-w-md truncate text-xs text-muted-foreground">
                        {t.description}
                      </div>
                    )}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">
                    <span className="font-semibold text-foreground">{t.active_question_count}</span>
                    <span className="text-muted-foreground"> / {t.question_count}</span>
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs text-foreground/90 tabular-nums">
                    {t.easy_count} / {t.medium_count} / {t.hard_count}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs text-foreground/90 tabular-nums">
                    {t.total_usage.toLocaleString()}
                  </TableCell>
                  <TableCell>
                    <StatusBadge
                      size="sm"
                      status={t.is_active ? 'success' : 'expired'}
                      label={t.is_active ? 'Active' : 'Inactive'}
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
                            <DialogTitle>{t.name}</DialogTitle>
                            <DialogDescription>
                              Syllabus Topic <span className="font-mono font-semibold text-foreground">{t.code}</span> · Display Order #{t.display_order}
                            </DialogDescription>
                          </DialogHeader>
                          <div className="space-y-3 text-sm">
                            {t.description && (
                              <p className="rounded-lg border border-border bg-muted/60 p-3 text-xs text-foreground/90">
                                {t.description}
                              </p>
                            )}
                            <div className="grid grid-cols-2 gap-3 text-xs">
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Active / Total Questions</div>
                                <div className="mt-1 font-mono font-semibold text-foreground">
                                  {t.active_question_count} / {t.question_count}
                                </div>
                              </div>
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Total Bank Usage</div>
                                <div className="mt-1 font-mono font-semibold text-foreground">
                                  {t.total_usage.toLocaleString()}
                                </div>
                              </div>
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Difficulty Mix (E / M / H)</div>
                                <div className="mt-1 font-mono font-semibold text-foreground">
                                  {t.easy_count} / {t.medium_count} / {t.hard_count}
                                </div>
                              </div>
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Status</div>
                                <div className="mt-1">
                                  <StatusBadge
                                    size="sm"
                                    status={t.is_active ? 'success' : 'expired'}
                                    label={t.is_active ? 'Active' : 'Inactive'}
                                  />
                                </div>
                              </div>
                            </div>
                          </div>
                        </DialogContent>
                      </Dialog>
                      <button
                        type="button"
                        onClick={() => openEdit(t)}
                        className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
                        aria-label={`Edit ${t.code}`}
                      >
                        <Edit3 className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(t)}
                        className="rounded-lg p-1.5 text-muted-foreground hover:bg-destructive/10 hover:text-destructive cursor-pointer"
                        aria-label={`Delete ${t.code}`}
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
                {editing ? `Edit Topic ${editing.code}` : 'Create Syllabus Topic'}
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
                  <label htmlFor="topic-code" className="block text-xs font-medium text-foreground/90">
                    Code
                  </label>
                  <input
                    id="topic-code"
                    required
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    className="gp-input mt-1 w-full px-3 py-2 font-mono text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="topic-order" className="block text-xs font-medium text-foreground/90">
                    Display Order
                  </label>
                  <input
                    id="topic-order"
                    type="number"
                    min={0}
                    required
                    value={displayOrder}
                    onChange={(e) => setDisplayOrder(Number(e.target.value))}
                    className="gp-input mt-1 w-full px-3 py-2 font-mono text-sm"
                  />
                </div>
              </div>
              <div>
                <label htmlFor="topic-name" className="block text-xs font-medium text-foreground/90">
                  Name
                </label>
                <input
                  id="topic-name"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="gp-input mt-1 w-full px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="topic-desc" className="block text-xs font-medium text-foreground/90">
                  Description
                </label>
                <textarea
                  id="topic-desc"
                  rows={2}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="gp-input mt-1 w-full px-3 py-2 text-sm"
                />
              </div>
              <label className="flex items-center gap-2 text-sm text-foreground/90">
                <input
                  type="checkbox"
                  checked={isActive}
                  onChange={(e) => setIsActive(e.target.checked)}
                  className="h-4 w-4 rounded border-border text-[var(--chart-2)] focus:ring-[#6D28D9]"
                />
                Topic is active for paper generation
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
                  {saving ? 'Saving...' : 'Save Topic'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <ConfirmActionDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title="Delete this syllabus topic?"
        description={
          deleteTarget
            ? `This will permanently remove topic ${deleteTarget.code} (${deleteTarget.name}) if no questions reference it.`
            : ''
        }
        confirmLabel="Delete Topic"
        tone="destructive"
        onConfirm={confirmDeleteTopic}
      />
    </div>
  );
}
