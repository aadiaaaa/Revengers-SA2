import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  PackageCheck,
  Plus,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldCheck,
  WifiOff,
} from 'lucide-react';
import { api } from '../api/client';
import { ConfirmActionDialog } from './ConfirmActionDialog';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { StatusBadge, type StatusVariant } from '@/components/ui/status-badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type {
  RegenerationJobDetail,
  RegenerationJobItem,
  RegenerationOverallStatus,
  RegenerationOverview,
} from '../types/api';

function overallStatusBadge(status: RegenerationOverallStatus): {
  variant: StatusVariant;
  label: string;
} {
  switch (status) {
    case 'active':
      return { variant: 'success', label: 'Active' };
    case 'ready_for_activation':
      return { variant: 'success', label: 'Ready to Activate' };
    case 'verified':
      return { variant: 'in_progress', label: 'Verified' };
    case 'delivered':
    case 'verification_pending':
      return { variant: 'in_progress', label: 'Delivered · Verifying' };
    case 'approved':
      return { variant: 'submitted', label: 'Trustee Approved' };
    case 'distribution_pending':
      return { variant: 'pending', label: 'Offline Pending' };
    case 'awaiting_approval':
    case 'generated':
    case 'pending_generation':
      return { variant: 'in_review', label: 'Awaiting Trustees' };
    default:
      return { variant: 'failed', label: 'Failed' };
  }
}

function formatTs(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function GhostRegenerationPanel({
  onMutated,
}: {
  onMutated?: () => Promise<void> | void;
}) {
  const [overview, setOverview] = useState<RegenerationOverview | null>(null);
  const [jobs, setJobs] = useState<RegenerationJobItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const [detailOpen, setDetailOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detail, setDetail] = useState<RegenerationJobDetail | null>(null);
  const [mutating, setMutating] = useState(false);
  const [activationNote, setActivationNote] = useState(
    'All 6 activation prerequisites verified. Switching active examination paper to replacement.',
  );
  const [confirmActivateJob, setConfirmActivateJob] = useState<RegenerationJobItem | null>(null);

  const [manualOpen, setManualOpen] = useState(false);
  const [manualForm, setManualForm] = useState({
    paper_id: '',
    original_version_number: '1',
    incident_id: '',
  });

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, jb] = await Promise.all([
        api.getRegenerationOverview(),
        api.listRegenerationJobs({ status: statusFilter }),
      ]);
      setOverview(ov);
      setJobs(jb);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const openJobDetail = async (jobId: number) => {
    setDetailOpen(true);
    setDetailLoading(true);
    try {
      const d = await api.getRegenerationJobDetail(jobId);
      setDetail(d);
    } catch (e) {
      setError((e as Error).message);
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  };

  const handleManualCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const pid = Number(manualForm.paper_id);
    if (!pid) {
      setError('A valid Paper ID is required.');
      return;
    }
    setMutating(true);
    setError(null);
    try {
      const res = await api.createRegenerationJob({
        paper_id: pid,
        original_version_number: manualForm.original_version_number
          ? Number(manualForm.original_version_number)
          : undefined,
        incident_id: manualForm.incident_id ? Number(manualForm.incident_id) : undefined,
      });
      setManualOpen(false);
      setManualForm({ paper_id: '', original_version_number: '1', incident_id: '' });
      setBanner(
        res.job.overall_status === 'failed'
          ? `Job ${res.job.job_code} recorded as FAILED: ${res.job.failure_reason ?? 'Constraint check failed.'}`
          : `Replacement job ${res.job.job_code} created (v${res.job.replacement_version_number ?? '?'}) awaiting 3-of-5 trustee approval.`,
      );
      await loadAll();
      if (onMutated) await onMutated();
      setDetail(res);
      setDetailOpen(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleRetry = async (jobId: number) => {
    setMutating(true);
    setError(null);
    try {
      const res = await api.retryRegenerationJob(jobId);
      setDetail(res);
      setBanner(`Retried ${res.job.job_code}: now '${res.job.overall_status}'.`);
      await loadAll();
      if (onMutated) await onMutated();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleDeliver = async (job: RegenerationJobItem) => {
    setMutating(true);
    setError(null);
    try {
      const res = await api.deliverRegenerationJob(job.id, job.is_offline_centre);
      setDetail(res);
      setBanner(
        res.job.is_offline_centre
          ? `Offline contingency bundle generated for ${res.job.job_code}. Status stays 'distribution_pending' until centre reconnects & signs ack.`
          : `Delivered encrypted package ${res.job.replacement_package_code ?? ''} to ${res.job.centre_code ?? 'centre'}.`,
      );
      await loadAll();
      if (onMutated) await onMutated();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const executeActivate = async () => {
    if (!confirmActivateJob) return;
    setMutating(true);
    setError(null);
    try {
      const res = await api.activateRegenerationJob(confirmActivateJob.id, activationNote);
      setConfirmActivateJob(null);
      setDetail(res);
      setBanner(
        `Activated replacement ${res.job.replacement_version_code ?? ''} for ${res.job.centre_code ?? ''}. Compromised v${res.job.original_version_number} remains permanently revoked.`,
      );
      await loadAll();
      if (onMutated) await onMutated();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  return (
    <div className="space-y-5">
      {error && (
        <div className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-xs text-destructive">
          {error}
        </div>
      )}

      {banner && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/5 px-4 py-3 text-xs text-emerald-700 dark:text-emerald-300">
          <ShieldCheck className="h-4 w-4 shrink-0" />
          <span>{banner}</span>
        </div>
      )}

      {/* Regeneration Overview Strip */}
      <section aria-label="VAYRON Regeneration Overview" className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
        <div className="gp-card p-3.5">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            Active Jobs
          </p>
          <p className="mt-1.5 font-mono text-xl font-semibold tabular-nums text-foreground">
            {overview?.active_jobs ?? 0}
          </p>
        </div>
        <div className="gp-card p-3.5">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            Generated
          </p>
          <p className="mt-1.5 font-mono text-xl font-semibold tabular-nums text-foreground">
            {overview?.generated_replacements ?? 0}
          </p>
        </div>
        <div className="gp-card p-3.5">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            Awaiting Approval
          </p>
          <p className="mt-1.5 font-mono text-xl font-semibold tabular-nums text-amber-600 dark:text-amber-400">
            {overview?.awaiting_approval ?? 0}
          </p>
        </div>
        <div className="gp-card p-3.5">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            Awaiting Delivery
          </p>
          <p className="mt-1.5 font-mono text-xl font-semibold tabular-nums text-foreground">
            {overview?.awaiting_delivery ?? 0}
          </p>
        </div>
        <div className="gp-card p-3.5">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            Awaiting Verify
          </p>
          <p className="mt-1.5 font-mono text-xl font-semibold tabular-nums text-sky-600 dark:text-sky-400">
            {overview?.awaiting_verification ?? 0}
          </p>
        </div>
        <div className="gp-card p-3.5">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            Ready to Activate
          </p>
          <p className="mt-1.5 font-mono text-xl font-semibold tabular-nums text-emerald-600 dark:text-emerald-400">
            {overview?.ready_for_activation ?? 0}
          </p>
        </div>
        <div className="gp-card p-3.5">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            Activated
          </p>
          <p className="mt-1.5 font-mono text-xl font-semibold tabular-nums text-emerald-600 dark:text-emerald-400">
            {overview?.activated_replacements ?? 0}
          </p>
        </div>
        <div className="gp-card p-3.5">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            Failed
          </p>
          <p className="mt-1.5 font-mono text-xl font-semibold tabular-nums text-destructive">
            {overview?.failed_jobs ?? 0}
          </p>
        </div>
      </section>

      {/* Toolbar & Jobs Table */}
      <section className="gp-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
            <PackageCheck className="h-4 w-4 text-primary" />
            <span>Replacement Paper Generation &amp; Distribution Queue ({jobs.length})</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter regeneration status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="gp-input h-8 px-2.5 text-xs"
            >
              <option value="all">All Statuses</option>
              <option value="awaiting_approval">Awaiting Approval</option>
              <option value="approved">Approved</option>
              <option value="distribution_pending">Offline Pending</option>
              <option value="delivered">Delivered</option>
              <option value="ready_for_activation">Ready to Activate</option>
              <option value="active">Active</option>
              <option value="failed">Failed</option>
            </select>
            <Button type="button" variant="outline" size="sm" onClick={() => setManualOpen(true)}>
              <Plus className="h-3.5 w-3.5" />
              Manual Regenerate
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadAll()}
              disabled={loading}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </div>
        </div>

        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Job</TableHead>
              <TableHead>Centre / Mode</TableHead>
              <TableHead>Paper Versions</TableHead>
              <TableHead>Overlap / Diff</TableHead>
              <TableHead>Trustee Quorum</TableHead>
              <TableHead>Delivery &amp; Verify</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Action</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {jobs.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="py-10 text-center text-xs text-muted-foreground">
                  {loading
                    ? 'Loading replacement generation jobs…'
                    : 'No replacement jobs recorded yet. Approving a containment revocation automatically initiates a replacement job.'}
                </TableCell>
              </TableRow>
            ) : (
              jobs.map((job) => {
                const st = overallStatusBadge(job.overall_status);
                return (
                  <TableRow key={job.id}>
                    <TableCell>
                      <div className="font-mono text-xs font-semibold text-foreground">
                        {job.job_code}
                      </div>
                      <div className="font-mono text-[11px] text-muted-foreground">
                        {formatTs(job.created_at)}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="text-xs font-medium text-foreground">
                        {job.centre_code ?? `Centre #${job.centre_id}`}
                      </div>
                      <div className="flex items-center gap-1 text-[11px] text-muted-foreground">
                        {job.is_offline_centre && <WifiOff className="h-3 w-3 text-amber-600" />}
                        <span className="font-mono">{job.connectivity_mode ?? 'online'}</span>
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="font-mono text-xs text-foreground">
                        {job.paper_code ?? `Paper #${job.original_paper_id}`}
                      </div>
                      <div className="font-mono text-[11px] text-muted-foreground">
                        v{job.original_version_number} ({job.original_version_status ?? 'revoked'}) →{' '}
                        {job.replacement_version_number
                          ? `v${job.replacement_version_number} (${job.replacement_version_status ?? '?'})`
                          : 'Not generated'}
                      </div>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      <div>Overlap: {job.overlap_with_compromised_count} / 90</div>
                      <div className="text-[11px]">
                        {(job.constraints_summary as { total_questions?: number })?.total_questions
                          ? `${(job.constraints_summary as { total_questions?: number }).total_questions} Qs · max ${(job.constraints_summary as { max_per_setter?: number }).max_per_setter ?? '?'}/setter`
                          : 'Pending check'}
                      </div>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-foreground">
                      <div>
                        {job.trustee_approvals_count} / {job.trustee_quorum_required}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {job.release_request_code ?? '—'}
                      </div>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      <div className="font-mono text-foreground">{job.delivery_status}</div>
                      <div className="font-mono text-[11px]">Ack: {job.verification_status}</div>
                    </TableCell>
                    <TableCell>
                      <StatusBadge size="sm" status={st.variant} label={st.label} />
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => void openJobDetail(job.id)}
                      >
                        Inspect
                      </Button>
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </section>

      {/* Job Detail & Controls Dialog */}
      <Dialog open={detailOpen} onOpenChange={setDetailOpen}>
        <DialogContent className="max-h-[88vh] max-w-3xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="font-mono text-base">
              {detail ? `${detail.job.job_code} — Replacement Lifecycle` : 'Replacement Job Detail'}
            </DialogTitle>
            <DialogDescription>
              Zero-trust replacement generation, 3-of-5 trustee authorization, signed centre receipt,
              and controlled activation.
            </DialogDescription>
          </DialogHeader>

          {detailLoading || !detail ? (
            <div className="py-10 text-center text-xs text-muted-foreground">
              Loading regeneration record…
            </div>
          ) : (
            <div className="space-y-4 text-xs">
              {detail.job.overall_status === 'failed' && (
                <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 font-semibold text-destructive">
                      <AlertTriangle className="h-4 w-4" />
                      <span>Generation Failed Safe (Constraints Preserved)</span>
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={mutating}
                      onClick={() => void handleRetry(detail.job.id)}
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Retry Generation
                    </Button>
                  </div>
                  <p className="text-destructive">{detail.job.failure_reason}</p>
                  <p className="text-[11px] text-muted-foreground">
                    Compromised v{detail.job.original_version_number} remains revoked. Retry count:{' '}
                    {detail.job.retry_count}.
                  </p>
                </div>
              )}

              {detail.job.is_offline_centre && detail.job.offline_contingency_note && (
                <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-3.5 space-y-1">
                  <div className="flex items-center gap-2 font-semibold text-amber-800 dark:text-amber-300">
                    <WifiOff className="h-4 w-4" />
                    <span>Offline Centre Contingency Protocol</span>
                  </div>
                  <p className="text-amber-900 dark:text-amber-200">
                    {detail.job.offline_contingency_note}
                  </p>
                </div>
              )}

              {/* Stage summary grid */}
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                {[
                  ['1. Generation', detail.job.generation_status],
                  [
                    '2. Trustees',
                    `${detail.job.approval_status} (${detail.job.trustee_approvals_count}/${detail.job.trustee_quorum_required})`,
                  ],
                  ['3. Delivery', detail.job.delivery_status],
                  ['4. Verify Ack', detail.job.verification_status],
                  ['5. Activation', detail.job.activation_status],
                ].map(([label, val]) => (
                  <div key={label} className="rounded-lg border border-border bg-muted/40 p-2.5">
                    <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                      {label}
                    </p>
                    <p className="mt-1 font-mono text-[11px] font-semibold text-foreground">{val}</p>
                  </div>
                ))}
              </div>

              {/* Cryptographic & Constraint Metadata */}
              <div className="rounded-xl border border-border p-3.5 space-y-2">
                <p className="font-semibold text-foreground">Cryptographic &amp; Constraint Binding</p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 font-mono text-[11px]">
                  <div>
                    <span className="text-muted-foreground">Original Version: </span>
                    {detail.job.original_version_code} ({detail.job.original_version_status})
                  </div>
                  <div>
                    <span className="text-muted-foreground">Replacement Version: </span>
                    {detail.job.replacement_version_code ?? '—'} (
                    {detail.job.replacement_version_status ?? 'none'})
                  </div>
                  <div>
                    <span className="text-muted-foreground">Package Code: </span>
                    {detail.job.replacement_package_code ?? '—'}
                  </div>
                  <div>
                    <span className="text-muted-foreground">Release Request: </span>
                    {detail.job.release_request_code ?? '—'} (
                    {detail.job.release_request_status ?? '—'})
                  </div>
                  <div className="sm:col-span-2 truncate">
                    <span className="text-muted-foreground">Package SHA-256: </span>
                    {detail.job.replacement_package_hash ?? '—'}
                  </div>
                  <div className="sm:col-span-2 truncate">
                    <span className="text-muted-foreground">Approved Merkle Root: </span>
                    {detail.job.approved_merkle_root ?? '—'}
                  </div>
                  <div className="sm:col-span-2">
                    <span className="text-muted-foreground">Constraints &amp; Overlap: </span>
                    {JSON.stringify(detail.job.constraints_summary)}
                  </div>
                </div>
              </div>

              {/* Action Controls */}
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-muted/30 p-3.5">
                <div className="space-y-1">
                  <p className="font-semibold text-foreground">Controlled Distribution &amp; Activation</p>
                  <p className="text-[11px] text-muted-foreground">
                    Activation requires: generation complete, 3-of-5 trustee quorum, unmodified
                    approved hash, centre un-quarantined, and Ed25519 centre acknowledgement.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {detail.job.approval_status === 'approved' &&
                    detail.job.activation_status !== 'activated' && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={mutating}
                        onClick={() => void handleDeliver(detail.job)}
                      >
                        <Send className="h-3.5 w-3.5" />
                        {detail.job.is_offline_centre
                          ? 'Export Offline Contingency'
                          : 'Deliver to Centre'}
                      </Button>
                    )}

                  {detail.job.overall_status === 'ready_for_activation' && (
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        aria-label="Activation note"
                        value={activationNote}
                        onChange={(e) => setActivationNote(e.target.value)}
                        placeholder="Activation note..."
                        className="gp-input h-8 w-56 text-xs"
                      />
                      <Button
                        type="button"
                        size="sm"
                        disabled={mutating}
                        onClick={() => setConfirmActivateJob(detail.job)}
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Activate Replacement v{detail.job.replacement_version_number}
                      </Button>
                    </div>
                  )}
                </div>
              </div>

              {/* Audit Timeline */}
              <div className="rounded-xl border border-border p-3.5 space-y-2">
                <p className="font-semibold text-foreground">
                  Regeneration Audit Trail ({detail.audit_timeline.length})
                </p>
                <div className="max-h-56 space-y-2 overflow-y-auto pr-1">
                  {detail.audit_timeline.map((ev) => (
                    <div
                      key={ev.id}
                      className="rounded-lg border border-border/70 bg-background px-3 py-2 text-[11px]"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-foreground">
                          {ev.event_type}
                        </span>
                        <span className="font-mono text-muted-foreground">
                          {ev.actor_username} ({ev.actor_role}) · {formatTs(ev.created_at)}
                        </span>
                      </div>
                      {ev.note && <p className="mt-1 text-foreground">{ev.note}</p>}
                      {(ev.from_status || ev.to_status) && (
                        <p className="mt-0.5 font-mono text-[10px] text-muted-foreground">
                          {ev.from_status ?? 'start'} → {ev.to_status ?? 'same'}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Manual Regenerate Dialog */}
      <Dialog open={manualOpen} onOpenChange={setManualOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Manual Replacement Generation</DialogTitle>
            <DialogDescription>
              Initiate replacement generation for a revoked paper version while preserving all 90Q /
              9-per-topic / max-6-setter rules.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleManualCreate} className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-foreground">Compromised Paper ID</label>
              <input
                type="number"
                required
                min={1}
                value={manualForm.paper_id}
                onChange={(e) => setManualForm((f) => ({ ...f, paper_id: e.target.value }))}
                placeholder="e.g. 52"
                className="gp-input w-full"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="font-medium text-foreground">Revoked Version #</label>
                <input
                  type="number"
                  min={1}
                  value={manualForm.original_version_number}
                  onChange={(e) =>
                    setManualForm((f) => ({ ...f, original_version_number: e.target.value }))
                  }
                  className="gp-input w-full"
                />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-foreground">Incident ID (optional)</label>
                <input
                  type="number"
                  min={1}
                  value={manualForm.incident_id}
                  onChange={(e) => setManualForm((f) => ({ ...f, incident_id: e.target.value }))}
                  className="gp-input w-full"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setManualOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={mutating}>
                {mutating ? 'Generating…' : 'Generate Replacement'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Controlled Activation Confirmation Dialog */}
      <ConfirmActionDialog
        open={Boolean(confirmActivateJob)}
        onOpenChange={(open) => {
          if (!open) setConfirmActivateJob(null);
        }}
        title="Confirm Controlled Replacement Activation"
        description={
          confirmActivateJob
            ? `Switch live paper ${confirmActivateJob.paper_code ?? confirmActivateJob.original_paper_id} at ${confirmActivateJob.centre_code ?? ''} to replacement v${confirmActivateJob.replacement_version_number}? Compromised v${confirmActivateJob.original_version_number} remains permanently revoked and previously submitted v${confirmActivateJob.original_version_number} responses remain preserved.`
            : ''
        }
        confirmLabel={mutating ? 'Activating…' : 'Confirm Activation'}
        tone="default"
        busy={mutating}
        onConfirm={() => void executeActivate()}
      />
    </div>
  );
}
