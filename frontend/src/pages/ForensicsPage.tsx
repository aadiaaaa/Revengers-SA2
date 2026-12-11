import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Download,
  Eye,
  FileCheck2,
  FileSearch,
  GitBranch,
  Lock,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  UserCheck,
  WifiOff,
} from 'lucide-react';
import { api } from '../api/client';
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { Button } from '@/components/ui/button';
import { CorbelPageHeader, CorbelSegmentedControl } from '@/components/ui/corbel-kit';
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
  ForensicCaseDetail,
  ForensicCaseItem,
  ForensicCaseStatus,
  ForensicConfidenceLevel,
  ForensicEvidenceItem,
  ForensicIntegrityStatus,
  ForensicsOverview,
} from '../types/api';

function caseStatusBadge(st: ForensicCaseStatus): { variant: StatusVariant; label: string } {
  switch (st) {
    case 'open':
      return { variant: 'pending', label: 'Open' };
    case 'under_investigation':
      return { variant: 'in_progress', label: 'Under Investigation' };
    case 'awaiting_review':
      return { variant: 'in_review', label: 'Awaiting Review' };
    default:
      return { variant: 'success', label: 'Closed' };
  }
}

function integrityBadge(st: ForensicIntegrityStatus): { variant: StatusVariant; label: string } {
  switch (st) {
    case 'verified':
      return { variant: 'success', label: 'Verified' };
    case 'compromised':
      return { variant: 'failed', label: 'Compromised' };
    default:
      return { variant: 'pending', label: 'Unverified' };
  }
}

function confidenceBadge(c: ForensicConfidenceLevel): { variant: StatusVariant; label: string } {
  switch (c) {
    case 'high':
      return { variant: 'success', label: 'High Confidence' };
    case 'moderate':
      return { variant: 'in_progress', label: 'Moderate Confidence' };
    case 'low':
      return { variant: 'pending', label: 'Low Confidence' };
    default:
      return { variant: 'expired', label: 'Insufficient Evidence' };
  }
}

function formatTs(iso: string | null | undefined, useUtc = false): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    timeZone: useUtc ? 'UTC' : undefined,
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }) + (useUtc ? ' UTC' : '');
}

export function ForensicsPage({ isInvestigatorOnly = false }: { isInvestigatorOnly?: boolean }) {
  const isAdmin = !isInvestigatorOnly;

  const [overview, setOverview] = useState<ForensicsOverview | null>(null);
  const [cases, setCases] = useState<ForensicCaseItem[]>([]);
  const [statusFilter, setStatusFilter] = useState('all');
  const [severityFilter, setSeverityFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const [selectedCaseId, setSelectedCaseId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ForensicCaseDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailTab, setDetailTab] = useState<
    | 'overview'
    | 'timeline'
    | 'evidence'
    | 'correlation'
    | 'attribution'
    | 'findings'
    | 'custody'
    | 'report'
  >('overview');
  const [mutating, setMutating] = useState(false);
  const [displayUtc, setDisplayUtc] = useState(false);

  // Create Case modal
  const [createOpen, setCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState({
    title: '',
    description: '',
    severity: 'high' as 'medium' | 'high' | 'critical',
    incident_id: '',
    centre_id: '',
    paper_id: '',
    allow_multiple_for_incident: false,
    assigned_investigator_user_id: '',
  });

  // Case Governance forms
  const [assignUserId, setAssignUserId] = useState('');
  const [closeDialogOpen, setCloseDialogOpen] = useState(false);
  const [closureReason, setClosureReason] = useState('');
  const [closureSummary, setClosureSummary] = useState('');

  // Evidence inspection modal + annotations
  const [evModalOpen, setEvModalOpen] = useState(false);
  const [activeEv, setActiveEv] = useState<ForensicEvidenceItem | null>(null);
  const [annText, setAnnText] = useState('');

  // Findings form
  const [findingForm, setFindingForm] = useState({
    category: 'key_exposure',
    title: '',
    description: '',
    confidence_level: 'moderate' as ForensicConfidenceLevel,
    supporting_evidence_ids: [] as number[],
    contradicting_evidence_ids: [] as number[],
    investigation_notes: '',
  });

  // Report form & finalization dialog
  const [reportSummary, setReportSummary] = useState('');
  const [reportRecs, setReportRecs] = useState(
    'Maintain revocation on compromised package version.\nRotate host/agent credentials and inspect OS logs before removing quarantine.',
  );
  const [amendReason, setAmendReason] = useState('');
  const [finalizeTargetId, setFinalizeTargetId] = useState<number | null>(null);

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, cs] = await Promise.all([
        api.getForensicsOverview(),
        api.listForensicCases({
          status: statusFilter,
          severity: severityFilter,
          search: search.trim() || undefined,
        }),
      ]);
      setOverview(ov);
      setCases(cs);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [statusFilter, severityFilter, search]);

  const loadCaseDetail = useCallback(async (cid: number) => {
    setDetailLoading(true);
    setError(null);
    try {
      const d = await api.getForensicCaseDetail(cid);
      setDetail(d);
      setAssignUserId(
        d.case.assigned_investigator_user_id ? String(d.case.assigned_investigator_user_id) : '',
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  const openCase = async (cid: number) => {
    setSelectedCaseId(cid);
    setDetailTab('overview');
    await loadCaseDetail(cid);
  };

  const handleCreateCase = async (e: React.FormEvent) => {
    e.preventDefault();
    setMutating(true);
    setError(null);
    try {
      const created = await api.createForensicCase({
        title: createForm.title,
        description: createForm.description,
        severity: createForm.severity,
        incident_id: createForm.incident_id ? Number(createForm.incident_id) : undefined,
        centre_id: createForm.centre_id ? Number(createForm.centre_id) : undefined,
        paper_id: createForm.paper_id ? Number(createForm.paper_id) : undefined,
        allow_multiple_for_incident: createForm.allow_multiple_for_incident,
        assigned_investigator_user_id: createForm.assigned_investigator_user_id
          ? Number(createForm.assigned_investigator_user_id)
          : undefined,
      });
      setCreateOpen(false);
      setCreateForm({
        title: '',
        description: '',
        severity: 'high',
        incident_id: '',
        centre_id: '',
        paper_id: '',
        allow_multiple_for_incident: false,
        assigned_investigator_user_id: '',
      });
      setBanner(`Opened forensic case ${created.case.case_code} and collected initial evidence.`);
      await loadList();
      setSelectedCaseId(created.case.id);
      setDetail(created);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleAssign = async () => {
    if (!detail || !assignUserId) return;
    setMutating(true);
    setError(null);
    try {
      const updated = await api.assignForensicInvestigator(detail.case.id, Number(assignUserId));
      setDetail(updated);
      setBanner(
        `Assigned case ${updated.case.case_code} to ${updated.case.assigned_investigator_username ?? 'investigator'}.`,
      );
      await loadList();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleCollect = async () => {
    if (!detail) return;
    setMutating(true);
    setError(null);
    try {
      const res = await api.collectForensicEvidence(detail.case.id);
      setDetail(res.case_detail);
      setBanner(
        `Evidence collection completed: ${res.collected_now} new record(s) sealed into vault.`,
      );
      await loadList();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleInspectEvidence = async (evId: number) => {
    if (!detail) return;
    setMutating(true);
    setError(null);
    try {
      const ev = await api.inspectForensicEvidence(detail.case.id, evId);
      setActiveEv(ev);
      setEvModalOpen(true);
      await loadCaseDetail(detail.case.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleVerifyEvidence = async (evId: number) => {
    if (!detail) return;
    setMutating(true);
    setError(null);
    try {
      const res = await api.verifyForensicEvidence(detail.case.id, evId);
      if (activeEv?.id === evId) {
        await loadCaseDetail(detail.case.id);
        setActiveEv((prev) => (prev ? { ...prev, ...res.evidence } : res.evidence));
      } else {
        await loadCaseDetail(detail.case.id);
      }
      setBanner(
        res.evidence.integrity_status === 'verified'
          ? `Verified ${res.evidence.evidence_code}: SHA-256 content, envelope, and custody chain intact.`
          : `Integrity warning on ${res.evidence.evidence_code}: ${res.failure_reasons.join('; ')}`,
      );
      await loadList();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleAddAnnotation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || !activeEv || !annText.trim()) return;
    setMutating(true);
    setError(null);
    try {
      await api.annotateForensicEvidence(detail.case.id, activeEv.id, { content: annText });
      setAnnText('');
      const fresh = await api.getForensicCaseDetail(detail.case.id);
      setDetail(fresh);
      const updatedEv = fresh.evidence.find((x) => x.id === activeEv.id) ?? null;
      setActiveEv(updatedEv);
      setBanner('Appended investigator annotation cleanly (original snapshot untouched).');
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleExportEvidence = async (ev: ForensicEvidenceItem) => {
    if (!detail) return;
    setMutating(true);
    setError(null);
    try {
      const bundle = await api.exportForensicEvidence(
        detail.case.id,
        ev.id,
        'Investigator sanitized forensic export',
      );
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${ev.evidence_code}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      await loadCaseDetail(detail.case.id);
      setBanner(`Exported ${ev.evidence_code} and recorded transfer in Chain of Custody.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleCreateFinding = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    setMutating(true);
    setError(null);
    try {
      await api.createForensicFinding(detail.case.id, findingForm);
      setFindingForm({
        category: 'key_exposure',
        title: '',
        description: '',
        confidence_level: 'moderate',
        supporting_evidence_ids: [],
        contradicting_evidence_ids: [],
        investigation_notes: '',
      });
      await loadCaseDetail(detail.case.id);
      await loadList();
      setBanner('Recorded evidence-linked investigation finding.');
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleReviewFinding = async (
    findingId: number,
    reviewStatus: 'submitted_for_review' | 'verified' | 'rejected',
  ) => {
    if (!detail) return;
    setMutating(true);
    setError(null);
    try {
      await api.reviewForensicFinding(
        detail.case.id,
        findingId,
        reviewStatus,
        `Marked ${reviewStatus} via forensic review`,
      );
      await loadCaseDetail(detail.case.id);
      setBanner(`Updated finding review status to '${reviewStatus}'.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleGenerateReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    setMutating(true);
    setError(null);
    try {
      const reps = reportRecs
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean);
      const rep = await api.generateForensicReport(detail.case.id, {
        executive_summary: reportSummary,
        recommendations: reps,
        amendment_reason: amendReason.trim() || undefined,
      });
      setReportSummary('');
      setAmendReason('');
      await loadCaseDetail(detail.case.id);
      await loadList();
      setBanner(`Generated ${rep.report_code} (v${rep.version_number}) with SHA-256 ${rep.integrity_hash.slice(0, 12)}…`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleFinalizeReport = async () => {
    if (!detail || finalizeTargetId === null) return;
    setMutating(true);
    setError(null);
    try {
      const rep = await api.finalizeForensicReport(
        detail.case.id,
        finalizeTargetId,
        'Super Admin formal forensic sign-off',
      );
      setFinalizeTargetId(null);
      await loadCaseDetail(detail.case.id);
      setBanner(`Finalized immutable report ${rep.report_code} (SHA-256 ${rep.integrity_hash.slice(0, 12)}…).`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const handleCloseCase = async () => {
    if (!detail) return;
    setMutating(true);
    setError(null);
    try {
      const updated = await api.closeForensicCase(detail.case.id, closureReason, closureSummary);
      setCloseDialogOpen(false);
      setDetail(updated);
      await loadList();
      setBanner(`Closed forensic case ${updated.case.case_code}.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setMutating(false);
    }
  };

  const latestReport = detail?.reports[0] ?? null;

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Phase 4 Digital Forensics & Evidence-Based Attribution"
        title="VAYRON Forensics — Investigation Workbench"
        description={
          isInvestigatorOnly
            ? 'Assigned forensic cases, tamper-evident evidence custody verification, timeline correlation, and report drafting.'
            : 'Incident reconstruction across Sentinel, Lockdown, and Regeneration with SHA-256 custody chains and immutable forensic reporting.'
        }
        badge={
          overview ? (
            overview.integrity_warning_cases > 0 ? (
              <StatusBadge
                status="failed"
                label={`${overview.integrity_warning_cases} Integrity Warning(s)`}
              />
            ) : (
              <StatusBadge status="success" label="Custody Integrity Nominal" />
            )
          ) : undefined
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {isAdmin && (
              <Button type="button" variant="outline" size="sm" onClick={() => setCreateOpen(true)}>
                <Plus className="h-3.5 w-3.5" />
                Open Forensic Case
              </Button>
            )}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadList()}
              disabled={loading}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </div>
        }
      />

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

      {/* Overview Strip */}
      <section aria-label="Forensic Overview" className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Total Cases</p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {overview?.total_cases ?? 0}
          </p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Open Cases</p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-amber-600 dark:text-amber-400">
            {overview?.open_cases ?? 0}
          </p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Investigating</p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-sky-600 dark:text-sky-400">
            {overview?.under_investigation ?? 0}
          </p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Awaiting Review</p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {overview?.awaiting_review ?? 0}
          </p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Closed Cases</p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-emerald-600 dark:text-emerald-400">
            {overview?.closed_cases ?? 0}
          </p>
        </div>
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Integrity Warnings</p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-destructive">
            {overview?.integrity_warning_cases ?? 0}
          </p>
        </div>
      </section>

      {/* Case Registry */}
      <section className="gp-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
            <FileSearch className="h-4 w-4 text-primary" />
            <span>Forensic Case Registry ({cases.length})</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search case code or title..."
                className="gp-input h-8 w-52 pl-8 text-xs"
              />
            </div>
            <select
              aria-label="Filter case status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="gp-input h-8 px-2.5 text-xs"
            >
              <option value="all">All Statuses</option>
              <option value="open">Open</option>
              <option value="under_investigation">Under Investigation</option>
              <option value="awaiting_review">Awaiting Review</option>
              <option value="closed">Closed</option>
            </select>
            <select
              aria-label="Filter case severity"
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
              className="gp-input h-8 px-2.5 text-xs"
            >
              <option value="all">All Severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
            </select>
          </div>
        </div>

        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Case ID</TableHead>
              <TableHead>Incident</TableHead>
              <TableHead>Title</TableHead>
              <TableHead>Severity</TableHead>
              <TableHead>Centre</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Investigator</TableHead>
              <TableHead>Created / Last Activity</TableHead>
              <TableHead className="text-right">Workspace</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {cases.length === 0 ? (
              <TableRow>
                <TableCell colSpan={9} className="py-10 text-center text-xs text-muted-foreground">
                  {loading
                    ? 'Loading forensic case registry…'
                    : 'No forensic cases match the selected filters. High-confidence Sentinel or Lockdown revocations automatically generate cases.'}
                </TableCell>
              </TableRow>
            ) : (
              cases.map((c) => {
                const st = caseStatusBadge(c.status);
                return (
                  <TableRow
                    key={c.id}
                    className={selectedCaseId === c.id ? 'bg-accent/50' : undefined}
                  >
                    <TableCell className="font-mono text-xs font-semibold text-foreground">
                      <div>{c.case_code}</div>
                      {c.integrity_warning && (
                        <span className="inline-flex items-center gap-1 text-[10px] text-destructive">
                          <AlertTriangle className="h-3 w-3" /> Integrity alert
                        </span>
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      {c.incident_code ?? 'Manual'}
                    </TableCell>
                    <TableCell>
                      <div className="max-w-[260px] truncate text-xs font-medium text-foreground">
                        {c.title}
                      </div>
                      <div className="font-mono text-[11px] text-muted-foreground">
                        {c.evidence_count} ev · {c.findings_count} findings · {c.reports_count} reports
                      </div>
                    </TableCell>
                    <TableCell>
                      <StatusBadge
                        size="sm"
                        status={c.severity === 'critical' ? 'failed' : c.severity === 'high' ? 'pending' : 'in_review'}
                        label={c.severity}
                      />
                    </TableCell>
                    <TableCell className="font-mono text-xs text-foreground">
                      {c.centre_code ?? 'Global'}
                    </TableCell>
                    <TableCell>
                      <StatusBadge size="sm" status={st.variant} label={st.label} />
                    </TableCell>
                    <TableCell className="text-xs text-foreground">
                      {c.assigned_investigator_username ?? 'Unassigned'}
                    </TableCell>
                    <TableCell className="font-mono text-[11px] text-muted-foreground">
                      <div>{formatTs(c.created_at, displayUtc)}</div>
                      <div>Act: {formatTs(c.last_activity_at, displayUtc)}</div>
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        type="button"
                        variant={selectedCaseId === c.id ? 'default' : 'outline'}
                        size="sm"
                        onClick={() => void openCase(c.id)}
                      >
                        Open Case
                      </Button>
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </section>

      {/* Case Detail Workspace */}
      {selectedCaseId !== null && (
        <section className="gp-card p-5 space-y-5">
          {detailLoading || !detail ? (
            <div className="py-12 text-center text-xs text-muted-foreground">
              Loading forensic case dossier…
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm font-semibold text-foreground">
                      {detail.case.case_code}
                    </span>
                    <StatusBadge
                      size="sm"
                      status={caseStatusBadge(detail.case.status).variant}
                      label={caseStatusBadge(detail.case.status).label}
                    />
                    {detail.case.integrity_warning && (
                      <StatusBadge size="sm" status="failed" label="Integrity Warning" />
                    )}
                  </div>
                  <h2 className="text-base font-semibold text-foreground">{detail.case.title}</h2>
                  <p className="text-xs text-muted-foreground">{detail.case.description}</p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={mutating}
                    onClick={() => void api.downloadForensicOfflineBundle(detail.case.id, detail.case.case_code)}
                  >
                    <Download className="h-3.5 w-3.5" />
                    Offline Verifiable Bundle (.zip)
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={mutating}
                    onClick={() => void handleCollect()}
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Collect Fresh Evidence
                  </Button>
                  {isAdmin && detail.case.status !== 'closed' && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setCloseDialogOpen(true)}
                    >
                      <Lock className="h-3.5 w-3.5" />
                      Close Case
                    </Button>
                  )}
                </div>
              </div>

              <div className="overflow-x-auto pb-1">
                <CorbelSegmentedControl
                  ariaLabel="Forensic Case Detail Tabs"
                  value={detailTab}
                  onChange={setDetailTab}
                  items={[
                    { id: 'overview', label: 'Overview' },
                    { id: 'timeline', label: 'Timeline', count: detail.timeline.total_events },
                    { id: 'evidence', label: 'Evidence Vault', count: detail.evidence.length },
                    { id: 'correlation', label: 'Correlation', count: detail.correlation.correlations.length },
                    { id: 'attribution', label: 'Attribution', count: detail.attribution.assessments.length },
                    { id: 'findings', label: 'Findings', count: detail.findings.length },
                    { id: 'custody', label: 'Chain of Custody', count: detail.custody_chain.length },
                    { id: 'report', label: 'Final Report', count: detail.reports.length },
                  ]}
                />
              </div>

              {/* TAB 1: Overview */}
              {detailTab === 'overview' && (
                <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 text-xs">
                  <div className="rounded-xl border border-border p-4 space-y-2.5">
                    <p className="font-semibold text-foreground">Case Metadata &amp; Scope</p>
                    <div className="grid grid-cols-2 gap-2 font-mono text-[11px]">
                      <div><span className="text-muted-foreground">Trigger: </span>{detail.case.trigger_source}</div>
                      <div><span className="text-muted-foreground">Incident: </span>{detail.case.incident_code ?? 'Manual'}</div>
                      <div><span className="text-muted-foreground">Centre: </span>{detail.case.centre_code ?? '—'}</div>
                      <div><span className="text-muted-foreground">Paper / Ver: </span>{detail.case.paper_code ?? '—'} v{detail.case.paper_version ?? '?'}</div>
                      <div><span className="text-muted-foreground">Opened: </span>{formatTs(detail.case.opened_at, displayUtc)}</div>
                      <div><span className="text-muted-foreground">Investigator: </span>{detail.case.assigned_investigator_username ?? 'Unassigned'}</div>
                    </div>
                    {detail.case.integrity_warning && detail.case.integrity_warning_reason && (
                      <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-2.5 text-destructive">
                        {detail.case.integrity_warning_reason}
                      </div>
                    )}
                    {detail.case.status === 'closed' && (
                      <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-2.5">
                        <p className="font-semibold text-foreground">Closed by {detail.case.closed_by_username}</p>
                        <p className="text-muted-foreground">Reason: {detail.case.closure_reason}</p>
                        <p className="text-muted-foreground">Summary: {detail.case.final_findings_summary}</p>
                      </div>
                    )}
                  </div>

                  {isAdmin && detail.case.status !== 'closed' && (
                    <div className="rounded-xl border border-border p-4 space-y-3">
                      <p className="font-semibold text-foreground flex items-center gap-2">
                        <UserCheck className="h-4 w-4 text-primary" />
                        <span>Investigator Assignment</span>
                      </p>
                      <div className="flex flex-wrap items-center gap-2">
                        <select
                          aria-label="Select investigator"
                          value={assignUserId}
                          onChange={(e) => setAssignUserId(e.target.value)}
                          className="gp-input h-8 flex-1 text-xs"
                        >
                          <option value="">Select investigator account…</option>
                          {overview?.investigators.map((inv) => (
                            <option key={inv.id} value={inv.id}>
                              {inv.username} ({inv.role_code}) — {inv.full_name}
                            </option>
                          ))}
                        </select>
                        <Button
                          type="button"
                          size="sm"
                          disabled={mutating || !assignUserId}
                          onClick={() => void handleAssign()}
                        >
                          Assign Case
                        </Button>
                      </div>
                      <p className="text-[11px] text-muted-foreground">
                        Only assigned INVESTIGATOR users (or SUPER_ADMIN) can access this case on the backend.
                      </p>
                    </div>
                  )}
                </div>
              )}

              {/* TAB 2: Timeline */}
              {detailTab === 'timeline' && (
                <div className="space-y-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-muted-foreground">
                      {detail.timeline.timezone_note} Delayed offline events:{' '}
                      <span className="font-mono text-foreground">{detail.timeline.delayed_offline_events}</span>
                    </p>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setDisplayUtc((v) => !v)}
                    >
                      <Clock className="h-3.5 w-3.5" />
                      Display: {displayUtc ? 'UTC Canonical' : 'Local Timezone'}
                    </Button>
                  </div>

                  {detail.timeline.unobserved_gaps.map((g, idx) => (
                    <div
                      key={idx}
                      className="rounded-lg border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-300"
                    >
                      UNOBSERVED GAP ({Math.round(g.duration_seconds / 60)}m): {formatTs(g.gap_start, displayUtc)} →{' '}
                      {formatTs(g.gap_end, displayUtc)} — {g.reason}
                    </div>
                  ))}

                  <Table className="text-xs">
                    <TableHeader>
                      <TableRow className="hover:bg-transparent">
                        <TableHead>Timestamp</TableHead>
                        <TableHead>Source / Type</TableHead>
                        <TableHead>Actor / Device</TableHead>
                        <TableHead>Summary</TableHead>
                        <TableHead>Evidence / Integrity</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {detail.timeline.timeline.map((ev, i) => (
                        <TableRow key={i}>
                          <TableCell className="font-mono text-[11px] text-foreground">
                            <div>{formatTs(ev.timestamp, displayUtc)}</div>
                            {ev.delayed_offline_sync && (
                              <span className="inline-flex items-center gap-1 text-[10px] text-amber-600">
                                <WifiOff className="h-3 w-3" /> Synced {formatTs(ev.received_timestamp, displayUtc)}
                              </span>
                            )}
                          </TableCell>
                          <TableCell className="font-mono text-[11px]">
                            <div className="text-foreground">{ev.event_type}</div>
                            <div className="text-muted-foreground">{ev.source}</div>
                          </TableCell>
                          <TableCell className="font-mono text-[11px] text-muted-foreground">
                            {ev.actor_or_device ?? '—'}
                          </TableCell>
                          <TableCell className="text-foreground">{ev.summary}</TableCell>
                          <TableCell className="font-mono text-[11px]">
                            <div>{ev.evidence_ref ?? 'Uncollected'}</div>
                            <StatusBadge
                              size="sm"
                              status={
                                ev.integrity_status === 'verified'
                                  ? 'success'
                                  : ev.integrity_status === 'compromised'
                                    ? 'failed'
                                    : 'pending'
                              }
                              label={ev.integrity_status}
                            />
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}

              {/* TAB 3: Evidence Vault */}
              {detailTab === 'evidence' && (
                <div className="space-y-3">
                  <p className="text-[11px] text-muted-foreground">
                    All SHA-256 hashes prove integrity relative to the captured snapshot at collection.
                    Private signing keys, decryption keys, and plaintext questions are never collected or exposed.
                  </p>
                  <Table className="text-xs">
                    <TableHeader>
                      <TableRow className="hover:bg-transparent">
                        <TableHead>Evidence ID</TableHead>
                        <TableHead>Category &amp; Source</TableHead>
                        <TableHead>Collected</TableHead>
                        <TableHead>SHA-256 Content Hash</TableHead>
                        <TableHead>Integrity</TableHead>
                        <TableHead>Custody</TableHead>
                        <TableHead className="text-right">Actions</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {detail.evidence.map((ev) => {
                        const ib = integrityBadge(ev.integrity_status);
                        return (
                          <TableRow key={ev.id}>
                            <TableCell className="font-mono text-xs font-semibold text-foreground">
                              {ev.evidence_code}
                            </TableCell>
                            <TableCell>
                              <div className="font-medium text-foreground">{ev.category}</div>
                              <div className="font-mono text-[11px] text-muted-foreground">
                                {ev.source_system} · {ev.source_table}#{ev.source_record_id}
                              </div>
                            </TableCell>
                            <TableCell className="font-mono text-[11px] text-muted-foreground">
                              {formatTs(ev.collection_timestamp, displayUtc)}
                            </TableCell>
                            <TableCell className="font-mono text-[11px] text-foreground">
                              {ev.original_content_hash.slice(0, 16)}…
                            </TableCell>
                            <TableCell>
                              <StatusBadge size="sm" status={ib.variant} label={ib.label} />
                            </TableCell>
                            <TableCell className="font-mono text-[11px] text-muted-foreground">
                              {ev.custody_count} ev · {ev.annotations_count} notes
                            </TableCell>
                            <TableCell className="text-right space-x-1.5">
                              <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                disabled={mutating}
                                onClick={() => void handleInspectEvidence(ev.id)}
                              >
                                <Eye className="h-3.5 w-3.5" />
                                Inspect
                              </Button>
                              <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                disabled={mutating}
                                onClick={() => void handleVerifyEvidence(ev.id)}
                              >
                                Verify
                              </Button>
                              <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                disabled={mutating}
                                onClick={() => void handleExportEvidence(ev)}
                              >
                                <Download className="h-3.5 w-3.5" />
                              </Button>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </div>
              )}

              {/* TAB 4: Correlation */}
              {detailTab === 'correlation' && (
                <div className="space-y-3 text-xs">
                  {detail.correlation.correlations.map((cr) => (
                    <div key={cr.correlation_id} className="rounded-xl border border-border p-3.5 space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 font-mono font-semibold text-foreground">
                          <GitBranch className="h-3.5 w-3.5 text-primary" />
                          <span>{cr.source_entity} → {cr.target_entity}</span>
                        </div>
                        <StatusBadge
                          size="sm"
                          status={
                            cr.relationship_type === 'cryptographically_verified'
                              ? 'success'
                              : cr.relationship_type === 'directly_observed'
                                ? 'in_progress'
                                : cr.relationship_type === 'inferred'
                                  ? 'pending'
                                  : 'expired'
                          }
                          label={cr.relationship_type.replace(/_/g, ' ')}
                        />
                      </div>
                      <p className="text-foreground">{cr.why_linked}</p>
                      <p className="text-[11px] text-muted-foreground">Limitation: {cr.caveat}</p>
                    </div>
                  ))}
                </div>
              )}

              {/* TAB 5: Attribution */}
              {detailTab === 'attribution' && (
                <div className="space-y-4 text-xs">
                  <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-3.5 text-amber-900 dark:text-amber-200">
                    <span className="font-semibold">Attribution Guardrail: </span>
                    {detail.attribution.policy_notice}
                  </div>
                  {detail.attribution.assessments.map((as, idx) => {
                    const cb = confidenceBadge(as.confidence_level);
                    return (
                      <div key={idx} className="rounded-xl border border-border p-4 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-semibold text-foreground">
                            [{as.subject_type.toUpperCase()}] {as.subject_identity}
                          </span>
                          <StatusBadge size="sm" status={cb.variant} label={cb.label} />
                        </div>
                        <p className="text-foreground">{as.explanation}</p>
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3 text-[11px]">
                          <div className="rounded-lg border border-border/70 p-2.5">
                            <p className="font-semibold text-foreground mb-1">Supporting Evidence</p>
                            <p className="font-mono text-muted-foreground">
                              {as.supporting_evidence.join(', ') || 'None'}
                            </p>
                          </div>
                          <div className="rounded-lg border border-border/70 p-2.5">
                            <p className="font-semibold text-foreground mb-1">Contradicting Factors</p>
                            <p className="text-muted-foreground">
                              {as.contradicting_evidence.join('; ') || 'None observed'}
                            </p>
                          </div>
                          <div className="rounded-lg border border-border/70 p-2.5">
                            <p className="font-semibold text-foreground mb-1">Missing Evidence</p>
                            <p className="text-muted-foreground">
                              {as.missing_evidence.join('; ') || 'None noted'}
                            </p>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              {/* TAB 6: Findings */}
              {detailTab === 'findings' && (
                <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 text-xs">
                  <form onSubmit={handleCreateFinding} className="rounded-xl border border-border p-4 space-y-3">
                    <p className="font-semibold text-foreground">Create Investigation Finding</p>
                    <div className="grid grid-cols-2 gap-3">
                      <select
                        value={findingForm.category}
                        onChange={(e) => setFindingForm((f) => ({ ...f, category: e.target.value }))}
                        className="gp-input text-xs"
                      >
                        <option value="key_exposure">Key Exposure</option>
                        <option value="agent_tampering">Agent Tampering</option>
                        <option value="unauthorized_access">Unauthorized Access</option>
                        <option value="package_integrity">Package Integrity</option>
                        <option value="offline_delay">Offline Sync Delay</option>
                        <option value="attribution">Attribution</option>
                      </select>
                      <select
                        value={findingForm.confidence_level}
                        onChange={(e) =>
                          setFindingForm((f) => ({
                            ...f,
                            confidence_level: e.target.value as ForensicConfidenceLevel,
                          }))
                        }
                        className="gp-input text-xs"
                      >
                        <option value="insufficient_evidence">Insufficient Evidence</option>
                        <option value="low">Low Confidence</option>
                        <option value="moderate">Moderate Confidence</option>
                        <option value="high">High Confidence</option>
                      </select>
                    </div>
                    <input
                      type="text"
                      required
                      value={findingForm.title}
                      onChange={(e) => setFindingForm((f) => ({ ...f, title: e.target.value }))}
                      placeholder="Concise finding title"
                      className="gp-input w-full"
                    />
                    <textarea
                      required
                      rows={3}
                      value={findingForm.description}
                      onChange={(e) => setFindingForm((f) => ({ ...f, description: e.target.value }))}
                      placeholder="Evidence-backed description & factual observations"
                      className="gp-input w-full"
                    />
                    <div className="space-y-1">
                      <p className="font-medium text-foreground">Supporting Evidence Records</p>
                      <div className="max-h-28 overflow-y-auto rounded-lg border border-border p-2 space-y-1">
                        {detail.evidence.map((ev) => (
                          <label key={ev.id} className="flex items-center gap-2 font-mono text-[11px]">
                            <input
                              type="checkbox"
                              checked={findingForm.supporting_evidence_ids.includes(ev.id)}
                              onChange={(e) =>
                                setFindingForm((f) => ({
                                  ...f,
                                  supporting_evidence_ids: e.target.checked
                                    ? [...f.supporting_evidence_ids, ev.id]
                                    : f.supporting_evidence_ids.filter((x) => x !== ev.id),
                                }))
                              }
                            />
                            <span>{ev.evidence_code} ({ev.category})</span>
                          </label>
                        ))}
                      </div>
                    </div>
                    <Button type="submit" size="sm" disabled={mutating || detail.case.status === 'closed'}>
                      <ClipboardCheck className="h-3.5 w-3.5" />
                      Save Draft Finding
                    </Button>
                  </form>

                  <div className="space-y-3">
                    {detail.findings.length === 0 ? (
                      <div className="rounded-xl border border-border p-6 text-center text-muted-foreground">
                        No findings authored for this case yet.
                      </div>
                    ) : (
                      detail.findings.map((f) => (
                        <div key={f.id} className="rounded-xl border border-border p-4 space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-mono font-semibold text-foreground">{f.finding_code} · {f.title}</span>
                            <StatusBadge
                              size="sm"
                              status={
                                f.review_status === 'verified'
                                  ? 'success'
                                  : f.review_status === 'rejected'
                                    ? 'failed'
                                    : 'pending'
                              }
                              label={f.review_status}
                            />
                          </div>
                          <p className="text-foreground">{f.description}</p>
                          <p className="font-mono text-[11px] text-muted-foreground">
                            Supporting IDs: {f.supporting_evidence_ids.join(', ') || 'None'} ·{' '}
                            {confidenceBadge(f.confidence_level).label}
                          </p>
                          <div className="flex flex-wrap gap-2 pt-1">
                            {f.review_status === 'draft' && (
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                disabled={mutating}
                                onClick={() => void handleReviewFinding(f.id, 'submitted_for_review')}
                              >
                                Submit for Review
                              </Button>
                            )}
                            {isAdmin && f.review_status !== 'verified' && (
                              <Button
                                type="button"
                                size="sm"
                                disabled={mutating}
                                onClick={() => void handleReviewFinding(f.id, 'verified')}
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Verify Finding
                              </Button>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}

              {/* TAB 7: Chain of Custody */}
              {detailTab === 'custody' && (
                <Table className="text-xs">
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Ev # / Seq</TableHead>
                      <TableHead>Action</TableHead>
                      <TableHead>Actor</TableHead>
                      <TableHead>Custody Hash / Prev</TableHead>
                      <TableHead>Signature</TableHead>
                      <TableHead>Reason</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {detail.custody_chain.map((c) => (
                      <TableRow key={c.id}>
                        <TableCell className="font-mono text-[11px] text-foreground">
                          EV#{c.evidence_id} · Seq #{c.sequence_number}
                        </TableCell>
                        <TableCell className="font-mono text-[11px] text-foreground">{c.action}</TableCell>
                        <TableCell className="font-mono text-[11px] text-muted-foreground">
                          {c.actor_username} ({c.actor_role})
                        </TableCell>
                        <TableCell className="font-mono text-[10px] text-muted-foreground">
                          <div>Cur: {c.current_custody_hash.slice(0, 14)}…</div>
                          <div>Prv: {c.previous_custody_hash.slice(0, 14)}…</div>
                        </TableCell>
                        <TableCell className="font-mono text-[11px] text-foreground">
                          {c.signature_algorithm ?? 'SHA256-CHAIN'}
                        </TableCell>
                        <TableCell className="text-[11px] text-foreground">{c.reason}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}

              {/* TAB 8: Final Report */}
              {detailTab === 'report' && (
                <div className="space-y-4 text-xs">
                  <form onSubmit={handleGenerateReport} className="rounded-xl border border-border p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="font-semibold text-foreground">
                        {latestReport?.review_status === 'finalized'
                          ? `Issue Amended Report (Current v${latestReport.version_number} Immutable)`
                          : 'Generate Structured Forensic Report (15 Sections)'}
                      </p>
                    </div>
                    <textarea
                      required
                      rows={3}
                      value={reportSummary}
                      onChange={(e) => setReportSummary(e.target.value)}
                      placeholder="Executive summary of confirmed telemetry, containment timeline, and verified findings..."
                      className="gp-input w-full"
                    />
                    <textarea
                      rows={2}
                      value={reportRecs}
                      onChange={(e) => setReportRecs(e.target.value)}
                      placeholder="Recommendations (one per line)"
                      className="gp-input w-full"
                    />
                    {latestReport?.review_status === 'finalized' && (
                      <input
                        type="text"
                        required
                        value={amendReason}
                        onChange={(e) => setAmendReason(e.target.value)}
                        placeholder="Mandatory amendment reason (required because previous report is finalized)"
                        className="gp-input w-full"
                      />
                    )}
                    <Button type="submit" size="sm" disabled={mutating}>
                      <FileCheck2 className="h-3.5 w-3.5" />
                      {latestReport?.review_status === 'finalized' ? 'Create Amended Version' : 'Generate Draft Report'}
                    </Button>
                  </form>

                  <div className="space-y-3">
                    {detail.reports.map((rep) => (
                      <div key={rep.id} className="rounded-xl border border-border p-4 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="font-mono font-semibold text-foreground">
                            {rep.report_code} (v{rep.version_number})
                          </div>
                          <div className="flex items-center gap-2">
                            <StatusBadge
                              size="sm"
                              status={
                                rep.review_status === 'finalized'
                                  ? 'success'
                                  : rep.review_status === 'superseded'
                                    ? 'expired'
                                    : 'in_review'
                              }
                              label={rep.review_status}
                            />
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              onClick={() =>
                                void api.downloadForensicReportPdf(
                                  detail.case.id,
                                  rep.id,
                                  `${rep.report_code}.pdf`,
                                )
                              }
                            >
                              <Download className="h-3.5 w-3.5" />
                              PDF
                            </Button>
                            {isAdmin && rep.review_status !== 'finalized' && rep.review_status !== 'superseded' && (
                              <Button
                                type="button"
                                size="sm"
                                onClick={() => setFinalizeTargetId(rep.id)}
                              >
                                <Lock className="h-3.5 w-3.5" />
                                Finalize
                              </Button>
                            )}
                          </div>
                        </div>
                        <p className="font-mono text-[11px] text-muted-foreground">
                          SHA-256: {rep.integrity_hash} · Author: {rep.author_username}
                          {rep.approved_by_username ? ` · Finalized by: ${rep.approved_by_username}` : ''}
                        </p>
                        {rep.amendment_reason && (
                          <p className="text-[11px] text-amber-700 dark:text-amber-300">
                            Amendment Note: {rep.amendment_reason}
                          </p>
                        )}
                        <p className="text-foreground">
                          {String((rep.report_content as { executive_summary?: string }).executive_summary ?? '')}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </section>
      )}

      {/* Create Case Dialog */}
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Open Forensic Investigation Case</DialogTitle>
            <DialogDescription>
              Initialize a formal investigation and seal relevant Sentinel, Lockdown, and Regeneration evidence.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateCase} className="space-y-3 text-xs">
            <input
              type="text"
              required
              value={createForm.title}
              onChange={(e) => setCreateForm((f) => ({ ...f, title: e.target.value }))}
              placeholder="Investigation title"
              className="gp-input w-full"
            />
            <textarea
              required
              rows={3}
              value={createForm.description}
              onChange={(e) => setCreateForm((f) => ({ ...f, description: e.target.value }))}
              placeholder="Scope & justification"
              className="gp-input w-full"
            />
            <div className="grid grid-cols-3 gap-2">
              <select
                value={createForm.severity}
                onChange={(e) =>
                  setCreateForm((f) => ({ ...f, severity: e.target.value as 'medium' | 'high' | 'critical' }))
                }
                className="gp-input"
              >
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
              </select>
              <input
                type="number"
                value={createForm.incident_id}
                onChange={(e) => setCreateForm((f) => ({ ...f, incident_id: e.target.value }))}
                placeholder="Incident ID (opt)"
                className="gp-input"
              />
              <input
                type="number"
                value={createForm.centre_id}
                onChange={(e) => setCreateForm((f) => ({ ...f, centre_id: e.target.value }))}
                placeholder="Centre ID (opt)"
                className="gp-input"
              />
            </div>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={createForm.allow_multiple_for_incident}
                onChange={(e) =>
                  setCreateForm((f) => ({ ...f, allow_multiple_for_incident: e.target.checked }))
                }
              />
              <span>Explicitly authorize separate parallel investigation if incident already has a case</span>
            </label>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={mutating}>
                Open Case
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Evidence Detail & Versioned Annotations Dialog */}
      <Dialog open={evModalOpen} onOpenChange={setEvModalOpen}>
        <DialogContent className="max-h-[88vh] max-w-3xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="font-mono text-sm">
              {activeEv ? `${activeEv.evidence_code} — Immutable Snapshot & Annotations` : 'Evidence Detail'}
            </DialogTitle>
            <DialogDescription>
              Original snapshot is read-only and SHA-256 sealed. Investigator annotations are stored separately.
            </DialogDescription>
          </DialogHeader>
          {activeEv && (
            <div className="space-y-4 text-xs">
              <div className="rounded-lg border border-border bg-muted/40 p-3 font-mono text-[11px] space-y-1">
                <div>Content Hash: {activeEv.original_content_hash}</div>
                <div>Envelope Hash: {activeEv.evidence_integrity_hash}</div>
                <div>Verification Note: {activeEv.verification_note}</div>
              </div>
              <div>
                <p className="mb-1 font-semibold text-foreground">Original Captured Record (Immutable)</p>
                <pre className="max-h-48 overflow-auto rounded-lg border border-border bg-background p-3 font-mono text-[11px]">
                  {JSON.stringify(activeEv.original_snapshot ?? {}, null, 2)}
                </pre>
              </div>
              <div className="space-y-2">
                <p className="font-semibold text-foreground">
                  Investigator Annotations ({activeEv.annotations?.length ?? 0})
                </p>
                {activeEv.annotations?.map((a) => (
                  <div key={a.id} className="rounded-lg border border-border p-2.5">
                    <div className="flex justify-between font-mono text-[10px] text-muted-foreground">
                      <span>v{a.version_number} · {a.author_username} ({a.author_role})</span>
                      <span>{formatTs(a.created_at, displayUtc)}</span>
                    </div>
                    <p className="mt-1 text-foreground">{a.content}</p>
                  </div>
                ))}
                <form onSubmit={handleAddAnnotation} className="flex gap-2">
                  <input
                    type="text"
                    required
                    value={annText}
                    onChange={(e) => setAnnText(e.target.value)}
                    placeholder="Add versioned investigator annotation..."
                    className="gp-input flex-1"
                  />
                  <Button type="submit" size="sm" disabled={mutating}>
                    Add Note
                  </Button>
                </form>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Finalize Report Confirmation */}
      <ConfirmActionDialog
        open={finalizeTargetId !== null}
        onOpenChange={(open) => !open && setFinalizeTargetId(null)}
        title="Finalize Immutable Forensic Report"
        description="Once finalized, this report version becomes permanently immutable. Any future corrections will require issuing a new versioned report with an explicit amendment reason."
        confirmLabel={mutating ? 'Finalizing…' : 'Finalize & Lock Report'}
        tone="default"
        busy={mutating}
        onConfirm={() => void handleFinalizeReport()}
      />

      {/* Close Case Confirmation Dialog */}
      <Dialog open={closeDialogOpen} onOpenChange={setCloseDialogOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Close Forensic Case</DialogTitle>
            <DialogDescription>
              Record final closure rationale and summary before closing {detail?.case.case_code}.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 text-xs">
            <input
              type="text"
              required
              value={closureReason}
              onChange={(e) => setClosureReason(e.target.value)}
              placeholder="Closure reason (min 5 chars)"
              className="gp-input w-full"
            />
            <textarea
              required
              rows={3}
              value={closureSummary}
              onChange={(e) => setClosureSummary(e.target.value)}
              placeholder="Final findings summary"
              className="gp-input w-full"
            />
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setCloseDialogOpen(false)}>
                Cancel
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={mutating || closureReason.trim().length < 5 || closureSummary.trim().length < 5}
                onClick={() => void handleCloseCase()}
              >
                Confirm Close Case
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
