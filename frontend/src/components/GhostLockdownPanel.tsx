import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Lock,
  Plus,
  RefreshCw,
  Search,
  ShieldBan,
  Unlock,
} from 'lucide-react';
import { api } from '../api/client';
import { ConfirmActionDialog } from './ConfirmActionDialog';
import { Button } from '@/components/ui/button';
import { CorbelSegmentedControl } from '@/components/ui/corbel-kit';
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
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type {
  ContainmentRequestDetail,
  ContainmentRequestItem,
  ContainmentRequestStatus,
  LockdownOverview,
  PaperVersionItem,
  PaperVersionStatus,
  QuarantineRecordItem,
} from '../types/api';

function versionBadge(status: PaperVersionStatus): { variant: StatusVariant; label: string } {
  switch (status) {
    case 'active':
      return { variant: 'success', label: 'Active' };
    case 'released':
      return { variant: 'in_progress', label: 'Released' };
    case 'encrypted':
      return { variant: 'submitted', label: 'Encrypted' };
    case 'prepared':
      return { variant: 'in_review', label: 'Prepared' };
    case 'flagged':
      return { variant: 'pending', label: 'Flagged' };
    case 'revoked':
      return { variant: 'failed', label: 'Revoked' };
    default:
      return { variant: 'expired', label: 'Superseded' };
  }
}

function containmentBadge(status: ContainmentRequestStatus): { variant: StatusVariant; label: string } {
  switch (status) {
    case 'pending_approval':
      return { variant: 'pending', label: 'Pending Approval' };
    case 'approved':
    case 'executed':
      return { variant: 'failed', label: 'Approved · Revoked' };
    default:
      return { variant: 'expired', label: 'Rejected' };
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

export function GhostLockdownPanel({
  onMutated,
}: {
  onMutated?: () => Promise<void> | void;
}) {
  const [subTab, setSubTab] = useState<'requests' | 'versions' | 'quarantine'>('requests');
  const [overview, setOverview] = useState<LockdownOverview | null>(null);
  const [requests, setRequests] = useState<ContainmentRequestItem[]>([]);
  const [versions, setVersions] = useState<PaperVersionItem[]>([]);
  const [verTotal, setVerTotal] = useState(0);
  const [verPage, setVerPage] = useState(1);
  const [verTotalPages, setVerTotalPages] = useState(1);
  const [verSearch, setVerSearch] = useState('');
  const [verStatusFilter, setVerStatusFilter] = useState('all');
  const [quarantines, setQuarantines] = useState<QuarantineRecordItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  // Request Detail + Approval/Rejection workflow
  const [reqDetailOpen, setReqDetailOpen] = useState(false);
  const [reqDetail, setReqDetail] = useState<ContainmentRequestDetail | null>(null);
  const [approvalNote, setApprovalNote] = useState('');
  const [quarantineDevice, setQuarantineDevice] = useState(true);
  const [quarantineCentre, setQuarantineCentre] = useState(false);
  const [rejectionReason, setRejectionReason] = useState('');

  // Manual Containment Request dialog
  const [manualOpen, setManualOpen] = useState(false);
  const [manualForm, setManualForm] = useState({
    centre_id: '',
    paper_id: '',
    reason: '',
    quarantine_device: true,
    quarantine_centre: false,
  });

  // Global AlertDialog confirmations
  const [confirmDialog, setConfirmDialog] = useState<
    | { kind: 'approve_req'; reqId: number; code: string; versionCode: string }
    | { kind: 'reject_req'; reqId: number; code: string }
    | { kind: 'supersede_ver'; versionId: number; versionCode: string }
    | { kind: 'release_quarantine'; qId: number; qCode: string; scope: string }
    | null
  >(null);
  const [dialogReason, setDialogReason] = useState('');
  const [actionBusy, setActionBusy] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, reqs, qList] = await Promise.all([
        api.getLockdownOverview(),
        api.listContainmentRequests(),
        api.listQuarantines(),
      ]);
      setOverview(ov);
      setRequests(reqs);
      setQuarantines(qList);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadVersions = useCallback(async () => {
    try {
      const res = await api.listPaperVersions({
        search: verSearch.trim() || undefined,
        status: verStatusFilter,
        page: verPage,
        page_size: 25,
      });
      setVersions(res.items);
      setVerTotal(res.total);
      setVerTotalPages(res.total_pages);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [verSearch, verStatusFilter, verPage]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    void loadVersions();
  }, [loadVersions]);

  const refreshAll = async () => {
    await Promise.all([loadAll(), loadVersions()]);
    if (onMutated) await onMutated();
  };

  const openRequestDetail = async (id: number) => {
    setReqDetailOpen(true);
    setApprovalNote('');
    setRejectionReason('');
    try {
      const d = await api.getContainmentRequestDetail(id);
      setReqDetail(d);
      setQuarantineDevice(d.request.quarantine_device_requested);
      setQuarantineCentre(d.request.quarantine_centre_requested);
    } catch (e) {
      setError((e as Error).message);
      setReqDetail(null);
    }
  };

  const handleManualCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionBusy(true);
    setError(null);
    try {
      const created = await api.createContainmentRequest({
        centre_id: Number(manualForm.centre_id),
        paper_id: Number(manualForm.paper_id),
        reason: manualForm.reason.trim(),
        quarantine_device: manualForm.quarantine_device,
        quarantine_centre: manualForm.quarantine_centre,
        flag_paper_version: true,
      });
      setManualOpen(false);
      setManualForm({
        centre_id: '',
        paper_id: '',
        reason: '',
        quarantine_device: true,
        quarantine_centre: false,
      });
      setBanner(
        `Containment request ${created.request.request_code} created for ${created.request.version_code}.`,
      );
      await refreshAll();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setActionBusy(false);
    }
  };

  const executeConfirmDialog = async () => {
    if (!confirmDialog) return;
    setActionBusy(true);
    setError(null);
    try {
      if (confirmDialog.kind === 'approve_req') {
        const res = await api.approveContainmentRequest(confirmDialog.reqId, {
          approval_note: approvalNote.trim() || `Approved revocation for ${confirmDialog.versionCode}`,
          quarantine_device: quarantineDevice,
          quarantine_centre: quarantineCentre,
        });
        setReqDetail(res);
        setBanner(
          `Revoked ${confirmDialog.versionCode} under containment ${confirmDialog.code}. Forensic files preserved.`,
        );
      } else if (confirmDialog.kind === 'reject_req') {
        const res = await api.rejectContainmentRequest(
          confirmDialog.reqId,
          rejectionReason.trim() || 'Super Admin forensic review cleared compromise risk.',
        );
        setReqDetail(res);
        setBanner(`Containment request ${confirmDialog.code} rejected.`);
      } else if (confirmDialog.kind === 'supersede_ver') {
        await api.supersedePaperVersion(
          confirmDialog.versionId,
          dialogReason.trim() || 'Superseded by Super Admin lifecycle control.',
        );
        setBanner(`Paper version ${confirmDialog.versionCode} marked SUPERSEDED.`);
      } else if (confirmDialog.kind === 'release_quarantine') {
        await api.releaseQuarantine(
          confirmDialog.qId,
          dialogReason.trim() || 'Quarantine cleared following Super Admin verification.',
        );
        setBanner(`Quarantine ${confirmDialog.qCode} (${confirmDialog.scope}) released.`);
      }
      setDialogReason('');
      await refreshAll();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setActionBusy(false);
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
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{banner}</span>
        </div>
      )}

      {/* Lockdown Metrics Strip */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Pending Containment
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-amber-600 dark:text-amber-400">
            {overview?.pending_containment_requests ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Awaiting approval</p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Flagged Versions
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {overview?.flagged_versions ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Under forensic hold</p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Revoked Versions
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-destructive">
            {overview?.revoked_versions ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Blocked from submissions</p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Superseded Versions
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {overview?.superseded_versions ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Retired versions</p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Quarantined Devices
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-destructive">
            {overview?.quarantined_devices ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Isolated hosts</p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Quarantined Centres
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-destructive">
            {overview?.quarantined_centres ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Full centre lockdown</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <CorbelSegmentedControl
          ariaLabel="VAYRON Lockdown Views"
          value={subTab}
          onChange={setSubTab}
          items={[
            { id: 'requests', label: 'Containment Requests', count: requests.length },
            { id: 'versions', label: 'Paper Versions & Revocations', count: verTotal },
            { id: 'quarantine', label: 'Quarantine Registry', count: quarantines.length },
          ]}
        />
        <div className="flex items-center gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => setManualOpen(true)}>
            <Plus className="h-3.5 w-3.5" />
            Initiate Containment Request
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={() => void refreshAll()} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        </div>
      </div>

      {/* Subtab 1: Containment Requests */}
      {subTab === 'requests' && (
        <div className="gp-card overflow-hidden">
          {requests.length === 0 ? (
            <div className="p-10 text-center text-xs text-muted-foreground">
              <Lock className="mx-auto mb-2 h-7 w-7 text-muted-foreground" />
              <p className="text-sm font-medium text-foreground">No Containment Requests</p>
              <p className="mt-1">
                Confirmed compromises automatically open a pending containment request; 3 warnings escalate to investigation without auto-revocation.
              </p>
            </div>
          ) : (
            <Table className="text-xs">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Request</TableHead>
                  <TableHead>Centre / Device</TableHead>
                  <TableHead>Paper Version</TableHead>
                  <TableHead>Trigger</TableHead>
                  <TableHead>Version State</TableHead>
                  <TableHead>Containment</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {requests.map((r) => {
                  const cb = containmentBadge(r.status);
                  const vb = r.version_status ? versionBadge(r.version_status) : null;
                  return (
                    <TableRow
                      key={r.id}
                      className="cursor-pointer"
                      onClick={() => void openRequestDetail(r.id)}
                    >
                      <TableCell>
                        <div className="font-mono font-semibold text-foreground">{r.request_code}</div>
                        <div className="text-[11px] text-muted-foreground">
                          {r.incident_code ?? 'Manual'} · {r.evidence_hashes.length} hash ref(s)
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="font-mono text-foreground">{r.centre_code}</div>
                        <div className="font-mono text-[11px] text-muted-foreground">
                          {r.device_code ?? 'Centre-wide'}
                        </div>
                      </TableCell>
                      <TableCell className="font-mono text-foreground">
                        {r.version_code ?? `Paper #${r.paper_id} v${r.paper_version}`}
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {r.trigger_classification.replace(/_/g, ' ')}
                      </TableCell>
                      <TableCell>
                        {vb ? <StatusBadge size="sm" status={vb.variant} label={vb.label} /> : '—'}
                      </TableCell>
                      <TableCell>
                        <StatusBadge size="sm" status={cb.variant} label={cb.label} />
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            void openRequestDetail(r.id);
                          }}
                        >
                          {r.status === 'pending_approval' ? 'Review & Decide' : 'Audit Trail'}
                        </Button>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </div>
      )}

      {/* Subtab 2: Paper Version Lifecycle & Revocation History */}
      {subTab === 'versions' && (
        <div className="gp-card overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border p-4">
            <div className="relative flex-1 max-w-sm">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
              <input
                type="text"
                value={verSearch}
                onChange={(e) => {
                  setVerSearch(e.target.value);
                  setVerPage(1);
                }}
                placeholder="Search paper code, version code, centre…"
                className="h-9 w-full rounded-lg border border-border bg-background pl-8 pr-3 text-xs text-foreground"
              />
            </div>
            <select
              aria-label="Filter paper version status"
              value={verStatusFilter}
              onChange={(e) => {
                setVerStatusFilter(e.target.value);
                setVerPage(1);
              }}
              className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs text-foreground"
            >
              <option value="all">All Lifecycle States</option>
              <option value="prepared">prepared</option>
              <option value="encrypted">encrypted</option>
              <option value="released">released</option>
              <option value="active">active</option>
              <option value="flagged">flagged</option>
              <option value="revoked">revoked</option>
              <option value="superseded">superseded</option>
            </select>
          </div>

          <Table className="text-xs">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Version Code</TableHead>
                <TableHead>Centre</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Forensic Package Hash</TableHead>
                <TableHead>Revocation / Audit</TableHead>
                <TableHead className="text-right">Lifecycle Action</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {versions.map((v) => {
                const vb = versionBadge(v.status);
                return (
                  <TableRow key={v.id}>
                    <TableCell>
                      <div className="font-mono font-semibold text-foreground">{v.version_code}</div>
                      <div className="font-mono text-[11px] text-muted-foreground">
                        {v.exam_code} · v{v.version_number}
                      </div>
                    </TableCell>
                    <TableCell className="font-mono text-foreground">{v.centre_code}</TableCell>
                    <TableCell>
                      <StatusBadge size="sm" status={vb.variant} label={vb.label} />
                    </TableCell>
                    <TableCell className="font-mono text-[11px] text-muted-foreground">
                      {v.forensic_package_hash ? `${v.forensic_package_hash.slice(0, 16)}…` : 'Not encrypted'}
                    </TableCell>
                    <TableCell className="text-[11px] text-muted-foreground">
                      {v.revoked_at ? (
                        <div>
                          <span className="font-medium text-destructive">
                            Revoked by {v.revoked_by_username}
                          </span>{' '}
                          ({formatTs(v.revoked_at)})
                        </div>
                      ) : v.superseded_at ? (
                        <div>Superseded {formatTs(v.superseded_at)}</div>
                      ) : (
                        <span>Activated {formatTs(v.activated_at)}</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right">
                      {v.status !== 'revoked' && v.status !== 'superseded' && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            setDialogReason('Administrative version retirement');
                            setConfirmDialog({
                              kind: 'supersede_ver',
                              versionId: v.id,
                              versionCode: v.version_code,
                            });
                          }}
                        >
                          Supersede
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
            <TableFooter>
              <TableRow>
                <TableCell colSpan={6} className="bg-card">
                  <div className="flex items-center justify-between text-xs text-muted-foreground">
                    <span>
                      Page {verPage} of {verTotalPages} ({verTotal} versions)
                    </span>
                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={verPage <= 1}
                        onClick={() => setVerPage((p) => Math.max(1, p - 1))}
                      >
                        <ChevronLeft className="h-3.5 w-3.5" />
                        Prev
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={verPage >= verTotalPages}
                        onClick={() => setVerPage((p) => Math.min(verTotalPages, p + 1))}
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
      )}

      {/* Subtab 3: Quarantine Registry */}
      {subTab === 'quarantine' && (
        <div className="gp-card overflow-hidden">
          {quarantines.length === 0 ? (
            <div className="p-10 text-center text-xs text-muted-foreground">
              <ShieldBan className="mx-auto mb-2 h-7 w-7 text-muted-foreground" />
              No device or centre quarantine records active.
            </div>
          ) : (
            <Table className="text-xs">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Quarantine Code</TableHead>
                  <TableHead>Scope</TableHead>
                  <TableHead>Target</TableHead>
                  <TableHead>Reason</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {quarantines.map((q) => (
                  <TableRow key={q.id}>
                    <TableCell className="font-mono font-semibold text-foreground">
                      {q.quarantine_code}
                    </TableCell>
                    <TableCell className="font-mono uppercase text-foreground">{q.scope}</TableCell>
                    <TableCell>
                      <div className="font-mono text-foreground">{q.centre_code}</div>
                      <div className="font-mono text-[11px] text-muted-foreground">
                        {q.device_code ?? q.version_code ?? 'Centre Scope'}
                      </div>
                    </TableCell>
                    <TableCell className="max-w-xs text-muted-foreground">{q.reason}</TableCell>
                    <TableCell>
                      <StatusBadge
                        size="sm"
                        status={q.status === 'active' ? 'failed' : 'success'}
                        label={q.status === 'active' ? 'Quarantined' : 'Released'}
                      />
                    </TableCell>
                    <TableCell className="text-right">
                      {q.status === 'active' ? (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            setDialogReason('Forensic verification completed; host/centre cleared.');
                            setConfirmDialog({
                              kind: 'release_quarantine',
                              qId: q.id,
                              qCode: q.quarantine_code,
                              scope: q.scope,
                            });
                          }}
                        >
                          <Unlock className="h-3.5 w-3.5" />
                          Release Quarantine
                        </Button>
                      ) : (
                        <span className="font-mono text-[11px] text-muted-foreground">
                          Cleared by {q.released_by_username}
                        </span>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </div>
      )}

      {/* Containment Request Detail & Decision Modal */}
      <Dialog open={reqDetailOpen} onOpenChange={setReqDetailOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>
              {reqDetail
                ? `${reqDetail.request.request_code} — Containment Authorization`
                : 'Containment Request Detail'}
            </DialogTitle>
            <DialogDescription>
              {reqDetail
                ? `${reqDetail.request.centre_code} · ${reqDetail.request.version_code ?? ''} · Initiated by ${reqDetail.request.initiated_by_username}`
                : 'Inspect evidence references and decide containment authorization.'}
            </DialogDescription>
          </DialogHeader>

          {reqDetail && (
            <div className="space-y-5 pt-1 text-xs">
              <div className="rounded-xl border border-border bg-muted/30 p-4 space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    size="sm"
                    status={containmentBadge(reqDetail.request.status).variant}
                    label={containmentBadge(reqDetail.request.status).label}
                  />
                  {reqDetail.request.version_status && (
                    <StatusBadge
                      size="sm"
                      status={versionBadge(reqDetail.request.version_status).variant}
                      label={`Paper: ${versionBadge(reqDetail.request.version_status).label}`}
                    />
                  )}
                </div>
                <p className="text-foreground">{reqDetail.request.reason}</p>
                {reqDetail.request.evidence_hashes.length > 0 && (
                  <div className="font-mono text-[10px] text-muted-foreground break-all">
                    Evidence SHA-256: {reqDetail.request.evidence_hashes.join(', ')}
                  </div>
                )}
              </div>

              <div className="space-y-2">
                <h4 className="font-semibold uppercase tracking-wider text-muted-foreground">
                  Containment Audit Timeline ({reqDetail.actions.length})
                </h4>
                <div className="divide-y divide-border rounded-xl border border-border bg-card">
                  {reqDetail.actions.map((a) => (
                    <div key={a.id} className="px-3.5 py-2.5">
                      <div className="flex justify-between font-mono text-foreground">
                        <span>@{a.actor_username} · {a.action_type}</span>
                        <span className="text-muted-foreground">{formatTs(a.created_at)}</span>
                      </div>
                      <p className="mt-1 text-muted-foreground">{a.note}</p>
                    </div>
                  ))}
                </div>
              </div>

              {reqDetail.request.status === 'pending_approval' && (
                <div className="space-y-3 rounded-xl border border-destructive/25 bg-destructive/5 p-4">
                  <div className="flex items-center gap-2 font-semibold text-destructive">
                    <AlertTriangle className="h-4 w-4" />
                    <span>Super Admin Authorization Controls</span>
                  </div>
                  <div className="flex flex-wrap gap-4">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={quarantineDevice}
                        onChange={(e) => setQuarantineDevice(e.target.checked)}
                      />
                      <span>Quarantine Affected Device ({reqDetail.request.device_code ?? 'None'})</span>
                    </label>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={quarantineCentre}
                        onChange={(e) => setQuarantineCentre(e.target.checked)}
                      />
                      <span>Quarantine Entire Centre ({reqDetail.request.centre_code})</span>
                    </label>
                  </div>
                  <input
                    type="text"
                    value={approvalNote}
                    onChange={(e) => setApprovalNote(e.target.value)}
                    placeholder="Approval / revocation rationale for immutable audit log…"
                    className="h-9 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground"
                  />
                  <div className="flex flex-wrap justify-between gap-2 pt-1">
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={rejectionReason}
                        onChange={(e) => setRejectionReason(e.target.value)}
                        placeholder="Rejection reason if false alarm…"
                        className="h-8 rounded-lg border border-border bg-background px-2.5 text-xs"
                      />
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          setConfirmDialog({
                            kind: 'reject_req',
                            reqId: reqDetail.request.id,
                            code: reqDetail.request.request_code,
                          })
                        }
                      >
                        Reject Request
                      </Button>
                    </div>
                    <Button
                      type="button"
                      variant="destructive"
                      size="sm"
                      onClick={() =>
                        setConfirmDialog({
                          kind: 'approve_req',
                          reqId: reqDetail.request.id,
                          code: reqDetail.request.request_code,
                          versionCode: reqDetail.request.version_code ?? `Paper #${reqDetail.request.paper_id}`,
                        })
                      }
                    >
                      Approve &amp; Revoke Paper Version
                    </Button>
                  </div>
                </div>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Manual Containment Dialog */}
      <Dialog open={manualOpen} onOpenChange={setManualOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Initiate Containment Request</DialogTitle>
            <DialogDescription>
              Flag an examination paper version and create an authorization request requiring explicit Super Admin revocation approval.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleManualCreate} className="space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-3">
              <input
                required
                type="number"
                placeholder="Centre ID"
                value={manualForm.centre_id}
                onChange={(e) => setManualForm({ ...manualForm, centre_id: e.target.value })}
                className="h-9 rounded-lg border border-border bg-background px-3"
              />
              <input
                required
                type="number"
                placeholder="Paper ID"
                value={manualForm.paper_id}
                onChange={(e) => setManualForm({ ...manualForm, paper_id: e.target.value })}
                className="h-9 rounded-lg border border-border bg-background px-3"
              />
            </div>
            <textarea
              required
              minLength={5}
              rows={3}
              placeholder="Containment reason & incident summary…"
              value={manualForm.reason}
              onChange={(e) => setManualForm({ ...manualForm, reason: e.target.value })}
              className="w-full rounded-lg border border-border bg-background p-3"
            />
            <div className="flex flex-wrap gap-4">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={manualForm.quarantine_device}
                  onChange={(e) => setManualForm({ ...manualForm, quarantine_device: e.target.checked })}
                />
                <span>Request Device Quarantine</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={manualForm.quarantine_centre}
                  onChange={(e) => setManualForm({ ...manualForm, quarantine_centre: e.target.checked })}
                />
                <span>Request Centre Quarantine</span>
              </label>
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setManualOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={actionBusy}>
                {actionBusy ? 'Creating…' : 'Create Request'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Global AlertDialog Confirmation for Consequential Lockdown Actions */}
      <ConfirmActionDialog
        open={Boolean(confirmDialog)}
        onOpenChange={(open) => !open && setConfirmDialog(null)}
        title={
          confirmDialog?.kind === 'approve_req'
            ? `Revoke ${confirmDialog.versionCode}?`
            : confirmDialog?.kind === 'reject_req'
              ? `Reject containment request ${confirmDialog.code}?`
              : confirmDialog?.kind === 'supersede_ver'
                ? `Mark ${confirmDialog.versionCode} as Superseded?`
                : confirmDialog?.kind === 'release_quarantine'
                  ? `Release ${confirmDialog.qCode} (${confirmDialog.scope} quarantine)?`
                  : ''
        }
        description={
          confirmDialog?.kind === 'approve_req' ? (
            'Approving permanently transitions the paper version to REVOKED, locks new examination sessions & submissions, preserves forensic packages/hashes, and keeps already-submitted student responses intact.'
          ) : confirmDialog?.kind === 'reject_req' ? (
            'Rejecting clears the pending hold on the paper version if no other active containment requests apply.'
          ) : confirmDialog?.kind === 'supersede_ver' || confirmDialog?.kind === 'release_quarantine' ? (
            <div className="space-y-2.5">
              <p>
                {confirmDialog.kind === 'supersede_ver'
                  ? 'Superseded paper versions cannot accept new examination attempts or submissions.'
                  : 'Releasing quarantine records an immutable audit event and lifts operational lockdown for that scope.'}
              </p>
              <input
                type="text"
                value={dialogReason}
                onChange={(e) => setDialogReason(e.target.value)}
                placeholder="Enter mandatory audit reason…"
                className="h-9 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground"
              />
            </div>
          ) : (
            ''
          )
        }
        confirmLabel={
          confirmDialog?.kind === 'approve_req'
            ? 'Confirm Revocation'
            : confirmDialog?.kind === 'reject_req'
              ? 'Confirm Reject'
              : confirmDialog?.kind === 'supersede_ver'
                ? 'Confirm Supersede'
                : 'Release Quarantine'
        }
        tone={confirmDialog?.kind === 'approve_req' ? 'destructive' : 'default'}
        busy={actionBusy}
        onConfirm={executeConfirmDialog}
      />
    </div>
  );
}
