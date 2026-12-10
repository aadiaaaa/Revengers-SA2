import { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  GitBranch,
  KeyRound,
  Lock,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  X,
} from 'lucide-react';
import { getStoredAccessToken } from '../api/authClient';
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
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type {
  AssignmentInclusionProof,
  AssignmentRegistry,
  Exam,
  ExportedCommitmentBundle,
  PublicVerificationKey,
  RegistryIntegrityReport,
  RegistryLeaf,
  VerifyInclusionProofResult,
} from '../types/api';

export function RegistryPage() {
  const [exams, setExams] = useState<Exam[]>([]);
  const [selectedExamId, setSelectedExamId] = useState<number | undefined>(undefined);
  const [registries, setRegistries] = useState<AssignmentRegistry[]>([]);
  const [activeRegistry, setActiveRegistry] = useState<AssignmentRegistry | null>(null);

  const [leaves, setLeaves] = useState<RegistryLeaf[]>([]);
  const [leavesTotal, setLeavesTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [search, setSearch] = useState('');

  const [loading, setLoading] = useState(true);
  const [committing, setCommitting] = useState(false);
  const [confirmCommitOpen, setConfirmCommitOpen] = useState(false);
  const [verifyingRegistry, setVerifyingRegistry] = useState(false);

  const [adminToken, setAdminToken] = useState('');
  const [initiatedBy, setInitiatedBy] = useState('chief-examination-custodian');
  const [correctionReason, setCorrectionReason] = useState('');
  const [createNewVersion, setCreateNewVersion] = useState(false);

  const [integrityReport, setIntegrityReport] = useState<RegistryIntegrityReport | null>(null);
  const [proofModal, setProofModal] = useState<AssignmentInclusionProof | null>(null);
  const [proofVerification, setProofVerification] = useState<VerifyInclusionProofResult | null>(null);
  const [verifyingProof, setVerifyingProof] = useState(false);
  const [exportModal, setExportModal] = useState<ExportedCommitmentBundle | null>(null);
  const [pubKeyModal, setPubKeyModal] = useState<PublicVerificationKey | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  const loadRegistries = useCallback(async (examIdOverride?: number) => {
    setLoading(true);
    setError(null);
    try {
      const [examList, regList] = await Promise.all([
        api.listExams(),
        api.listRegistries(examIdOverride ?? selectedExamId),
      ]);
      setExams(examList);
      if (!selectedExamId && examList.length > 0) {
        setSelectedExamId(examList[0].id);
      }
      setRegistries(regList);
      if (regList.length > 0) {
        const currentMatch = activeRegistry
          ? regList.find((r) => r.id === activeRegistry.id) ?? regList[0]
          : regList[0];
        setActiveRegistry(currentMatch);
      } else {
        setActiveRegistry(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Merkle assignment registry.');
    } finally {
      setLoading(false);
    }
  }, [selectedExamId, activeRegistry]);

  useEffect(() => {
    void loadRegistries();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadLeaves = useCallback(async () => {
    if (!activeRegistry) {
      setLeaves([]);
      setLeavesTotal(0);
      setTotalPages(1);
      return;
    }
    try {
      const res = await api.listRegistryLeaves(activeRegistry.id, {
        search: search || undefined,
        page,
        page_size: 25,
      });
      setLeaves(res.items);
      setLeavesTotal(res.total);
      setTotalPages(res.total_pages);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load assignment leaves.');
    }
  }, [activeRegistry, search, page]);

  useEffect(() => {
    void loadLeaves();
  }, [loadLeaves]);

  const handleCommitRegistry = (e: React.FormEvent) => {
    e.preventDefault();
    const manualTok = adminToken.trim();
    if (!manualTok && !getStoredAccessToken()) {
      setError('Enter the Custodian Admin Token to authorize committing a Merkle registry.');
      return;
    }
    setConfirmCommitOpen(true);
  };

  const executeCommitRegistry = async () => {
    const manualTok = adminToken.trim();
    setCommitting(true);
    setError(null);
    setBannerMsg(null);
    try {
      const created = await api.commitRegistry(
        {
          exam_id: selectedExamId,
          create_new_version: createNewVersion || registries.length > 0,
          correction_reason:
            createNewVersion || registries.length > 0 ? correctionReason : undefined,
          initiated_by: initiatedBy,
        },
        manualTok || undefined
      );
      setBannerMsg(
        `Committed ${created.registry_code} (v${created.registry_version}) with ${created.leaf_count} leaves and signed Ed25519 root commitment.`
      );
      setCorrectionReason('');
      setCreateNewVersion(false);
      setActiveRegistry(created);
      setIntegrityReport(null);
      await loadRegistries(selectedExamId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to commit Merkle assignment registry.');
    } finally {
      setCommitting(false);
    }
  };

  const handleVerifyIntegrity = async () => {
    if (!activeRegistry) return;
    setVerifyingRegistry(true);
    setError(null);
    setBannerMsg(null);
    try {
      const rep = await api.verifyRegistryIntegrity(activeRegistry.id);
      setIntegrityReport(rep);
      await loadRegistries(selectedExamId);
      if (rep.is_valid) {
        setBannerMsg(
          `Registry ${rep.registry_code} verified: Ed25519 signature, independent archive, all ${rep.leaf_count} leaves, and live Feature 1/2 packages match.`
        );
      } else {
        setError(`Registry integrity verification failed: ${rep.failure_reasons.join(' ')}`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registry integrity check failed.');
    } finally {
      setVerifyingRegistry(false);
    }
  };

  const handleInspectProof = async (centreId: number) => {
    if (!activeRegistry) return;
    setError(null);
    setProofVerification(null);
    try {
      const proof = await api.getAssignmentProof(activeRegistry.id, centreId);
      setProofModal(proof);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate inclusion proof.');
    }
  };

  const handleVerifyProof = async () => {
    if (!proofModal) return;
    setVerifyingProof(true);
    try {
      const res = await api.verifyInclusionProof({
        registry_id: proofModal.registry_id,
        assignment_record: proofModal.assignment_record,
        leaf_hash: proofModal.leaf_hash,
        siblings: proofModal.siblings,
      });
      setProofVerification(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Proof verification failed.');
    } finally {
      setVerifyingProof(false);
    }
  };

  const handleExportCommitment = async () => {
    if (!activeRegistry) return;
    setError(null);
    try {
      const bundle = await api.exportCommitmentBundle(activeRegistry.id);
      setExportModal(bundle);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to export signed commitment.');
    }
  };

  const handleViewPublicKey = async () => {
    setError(null);
    try {
      const key = await api.getRegistryPublicKey();
      setPubKeyModal(key);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to retrieve registry public key.');
    }
  };

  const needsCorrectionMode = registries.length > 0;

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Cryptographic Commitments"
        title="Merkle Tree Assignment Registry"
        description="Immutable SHA-256 Merkle commitment binding centre-to-paper assignments and encrypted package hashes, signed via Ed25519."
        actions={
          <>
            <button
              type="button"
              onClick={() => void handleViewPublicKey()}
              className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
            >
              <KeyRound className="h-3.5 w-3.5" />
              Registry Public Key
            </button>
            {activeRegistry && (
              <>
                <button
                  type="button"
                  onClick={() => void handleExportCommitment()}
                  className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
                >
                  <Download className="h-3.5 w-3.5" />
                  Export Signed Commitment
                </button>
                <button
                  type="button"
                  disabled={verifyingRegistry}
                  onClick={() => void handleVerifyIntegrity()}
                  className="gp-btn-primary px-3.5 py-2 text-xs cursor-pointer"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {verifyingRegistry ? 'Verifying Registry...' : 'Verify Registry Integrity'}
                </button>
              </>
            )}
          </>
        }
      />

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {bannerMsg && (
        <div className="flex items-start gap-2 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700 dark:text-emerald-300">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700 dark:text-emerald-400" />
          <span>{bannerMsg}</span>
        </div>
      )}

      {/* Registry Status & Commitment Summary */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="gp-card p-5 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/70 pb-3">
            <div className="flex items-center gap-2">
              <GitBranch className="h-4.5 w-4.5 text-[var(--chart-2)]" aria-hidden="true" />
              <h2 className="text-base font-semibold text-foreground">Active Registry Commitment</h2>
            </div>
            {activeRegistry ? (
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge
                  size="sm"
                  status={activeRegistry.status === 'committed' ? 'success' : 'expired'}
                  label={activeRegistry.status === 'committed' ? 'Committed (Immutable)' : 'Superseded (Historical)'}
                />
                {activeRegistry.commitment && (
                  <StatusBadge
                    size="sm"
                    status={activeRegistry.commitment.verification_status === 'verified' ? 'success' : 'failed'}
                    label={
                      activeRegistry.commitment.verification_status === 'verified'
                        ? 'Signature & Archive Verified'
                        : 'Tamper / Verification Failed'
                    }
                  />
                )}
              </div>
            ) : (
              <StatusBadge size="sm" status="pending" label="Not Committed" />
            )}
          </div>

          {loading ? (
            <div className="mt-4 h-36 animate-pulse rounded-lg bg-muted" />
          ) : activeRegistry ? (
            <dl className="mt-4 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">Registry Code &amp; Version</dt>
                <dd className="mt-0.5 font-mono font-semibold text-foreground">
                  {activeRegistry.registry_code} (v{activeRegistry.registry_version})
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Registered Assignments</dt>
                <dd className="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                  {activeRegistry.leaf_count.toLocaleString()} centre leaves
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-muted-foreground">Deterministic Merkle Root (SHA-256)</dt>
                <dd className="mt-0.5 break-all rounded-lg border border-border bg-muted/60 px-2.5 py-1.5 font-mono text-[11px] font-semibold text-foreground">
                  {activeRegistry.merkle_root}
                </dd>
              </div>
              {activeRegistry.commitment && (
                <>
                  <div>
                    <dt className="text-muted-foreground">Signing Key ID (Root Only)</dt>
                    <dd className="mt-0.5 font-mono text-foreground/90">
                      {activeRegistry.commitment.signing_key_id}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Independent Archive Ref</dt>
                    <dd className="mt-0.5 truncate font-mono text-foreground/90">
                      {activeRegistry.commitment.archive_ref}
                    </dd>
                  </div>
                </>
              )}
              <div>
                <dt className="text-muted-foreground">Initiated By</dt>
                <dd className="mt-0.5 font-mono text-foreground/90">{activeRegistry.initiated_by}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Committed At</dt>
                <dd className="mt-0.5 font-mono text-foreground/90">
                  {new Date(activeRegistry.created_at).toLocaleString()}
                </dd>
              </div>
              {activeRegistry.correction_reason && (
                <div className="sm:col-span-2">
                  <dt className="text-muted-foreground">Correction Reason</dt>
                  <dd className="mt-0.5 text-foreground/90">{activeRegistry.correction_reason}</dd>
                </div>
              )}
            </dl>
          ) : (
            <p className="mt-4 text-sm text-muted-foreground">
              No Merkle assignment registry committed yet for this exam. Ensure all 500 centre papers are encrypted in Feature 2, then commit an immutable registry using custodian authorization.
            </p>
          )}

          {integrityReport && (
            <div
              className={`mt-4 rounded-lg border p-3.5 text-xs ${
                integrityReport.is_valid
                  ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300'
                  : 'border-destructive/30 bg-destructive/10 text-red-950'
              }`}
            >
              <div className="font-semibold">
                {integrityReport.is_valid
                  ? '3-Layer Registry Integrity Audit Passed'
                  : '3-Layer Registry Integrity Audit Failed'}
              </div>
              <div className="mt-2 grid grid-cols-2 gap-2 font-mono text-[11px] sm:grid-cols-4">
                <div>Signature: {integrityReport.commitment_signature_valid ? 'PASS' : 'FAIL'}</div>
                <div>Archive=DB: {integrityReport.archive_matches_db ? 'PASS' : 'FAIL'}</div>
                <div>Tree Rebuild: {integrityReport.merkle_tree_reconstructed_valid ? 'PASS' : 'FAIL'}</div>
                <div>Live F1/F2 Match: {integrityReport.live_assignments_match ? 'PASS' : 'FAIL'}</div>
              </div>
              {integrityReport.mismatches.length > 0 && (
                <ul className="mt-2 list-disc pl-4 font-mono text-[11px]">
                  {integrityReport.mismatches.slice(0, 5).map((m, idx) => (
                    <li key={idx}>
                      {String(m.centre_code ?? m.centre_id)}: {String(m.reason)}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </section>

        {/* Custodian Commit / Correction Form */}
        <section className="gp-card p-5 lg:col-span-5">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-[var(--chart-2)]" aria-hidden="true" />
              <h2 className="text-base font-semibold text-foreground">
                {needsCorrectionMode ? 'Commit New Registry Version' : 'Commit Assignment Registry'}
              </h2>
            </div>
            <button
              type="button"
              onClick={() => void loadRegistries(selectedExamId)}
              className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
              aria-label="Refresh registry"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>

          <form onSubmit={(e) => void handleCommitRegistry(e)} className="space-y-3">
            <div>
              <label htmlFor="reg-exam" className="block text-xs font-medium text-foreground/90">
                Examination
              </label>
              <select
                id="reg-exam"
                value={selectedExamId ?? ''}
                onChange={(e) => {
                  const id = Number(e.target.value);
                  setSelectedExamId(id);
                  void loadRegistries(id);
                }}
                className="gp-input mt-1 w-full px-3 py-1.5 text-sm"
              >
                {exams.map((ex) => (
                  <option key={ex.id} value={ex.id}>
                    {ex.code} — {ex.title}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="reg-token" className="block text-xs font-medium text-foreground/90">
                  Custodian Admin Token
                </label>
                <input
                  id="reg-token"
                  type="password"
                  required={!getStoredAccessToken()}
                  value={adminToken}
                  onChange={(e) => setAdminToken(e.target.value)}
                  placeholder={
                    getStoredAccessToken()
                      ? 'Optional X-Admin-Token (Super Admin session active)'
                      : 'Enter token (dev: backend/.keys/dev_admin_token.txt)'
                  }
                  className="gp-input mt-1 w-full px-3 py-1.5 font-mono text-xs"
                />
              </div>
              <div>
                <label htmlFor="reg-actor" className="block text-xs font-medium text-foreground/90">
                  Initiated By
                </label>
                <input
                  id="reg-actor"
                  required
                  value={initiatedBy}
                  onChange={(e) => setInitiatedBy(e.target.value)}
                  className="gp-input mt-1 w-full px-3 py-1.5 font-mono text-xs"
                />
              </div>
            </div>

            {needsCorrectionMode && (
              <div>
                <label htmlFor="reg-reason" className="block text-xs font-medium text-foreground/90">
                  Correction Reason (Required for new immutable version)
                </label>
                <input
                  id="reg-reason"
                  required
                  value={correctionReason}
                  onChange={(e) => setCorrectionReason(e.target.value)}
                  placeholder="e.g., Re-committed after CTR-014 package version rotation"
                  className="gp-input mt-1 w-full px-3 py-1.5 text-xs"
                />
              </div>
            )}

            <button
              type="submit"
              disabled={committing || !selectedExamId}
              className="gp-btn-primary w-full px-4 py-2 text-xs cursor-pointer"
            >
              {committing
                ? 'Building Merkle Tree & Signing Root...'
                : needsCorrectionMode
                  ? `Commit Immutable Registry v${(registries[0]?.registry_version ?? 1) + 1}`
                  : 'Commit Initial Merkle Registry (v1)'}
            </button>
          </form>
        </section>
      </div>

      {/* Committed Leaves & Proof Lookup */}
      {activeRegistry && (
        <section className="gp-card overflow-hidden">
          <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-base font-semibold text-foreground">
                Committed Assignment Leaves ({leavesTotal.toLocaleString()})
              </h2>
              <p className="text-xs text-muted-foreground">
                Inspect any centre leaf and verify its standalone Merkle inclusion proof against the committed root.
              </p>
            </div>
            <div className="relative w-full sm:w-80">
              <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-muted-foreground" />
              <input
                type="search"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search centre code, leaf hash, or package hash..."
                className="gp-input w-full py-1.5 pr-3 pl-9 text-xs"
              />
            </div>
          </div>

          <Table containerClassName="max-h-[560px] overflow-y-auto" className="text-xs">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Idx</TableHead>
                <TableHead>Centre</TableHead>
                <TableHead className="text-right">Paper / Pkg</TableHead>
                <TableHead>Question Set Hash</TableHead>
                <TableHead>Encrypted Package Hash</TableHead>
                <TableHead>Leaf Hash</TableHead>
                <TableHead className="text-right">Inclusion Proof</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody className="font-mono tabular-nums">
              {leaves.map((lf) => (
                <TableRow key={lf.id}>
                  <TableCell className="text-muted-foreground">#{lf.leaf_index}</TableCell>
                  <TableCell className="font-sans">
                    <span className="font-mono font-semibold text-foreground">{lf.centre_code}</span>{' '}
                    <span className="text-muted-foreground">(ID {lf.centre_id})</span>
                  </TableCell>
                  <TableCell className="text-right text-foreground/90">
                    P#{lf.paper_id} / Pkg#{lf.package_id} v{lf.package_version}
                  </TableCell>
                  <TableCell className="text-[11px] text-muted-foreground">
                    {lf.question_set_hash.slice(0, 14)}...
                  </TableCell>
                  <TableCell className="text-[11px] text-muted-foreground">
                    {lf.encrypted_package_hash.slice(0, 14)}...
                  </TableCell>
                  <TableCell className="text-[11px] font-semibold text-foreground">
                    {lf.leaf_hash.slice(0, 16)}...
                  </TableCell>
                  <TableCell className="text-right font-sans">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void handleInspectProof(lf.centre_id)}
                      className="border border-border bg-accent text-foreground hover:bg-accent/80"
                    >
                      Inspect &amp; Verify Proof
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
            <TableFooter>
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={7} className="px-4 py-3 text-xs font-normal text-muted-foreground">
                  <div className="flex items-center justify-between">
                    <div className="tabular-nums">
                      Page <span className="font-mono font-semibold text-foreground">{page}</span> of{' '}
                      <span className="font-mono font-semibold text-foreground">{totalPages}</span> ({leavesTotal.toLocaleString()} leaves)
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
        </section>
      )}

      {/* Historical Registry Versions */}
      <section className="gp-card overflow-hidden">
        <div className="border-b border-border px-5 py-3.5">
          <h2 className="text-base font-semibold text-foreground">Historical Registry Versions</h2>
        </div>
        <Table containerClassName="max-h-96 overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Version</TableHead>
              <TableHead>Code</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Leaves</TableHead>
              <TableHead>Merkle Root</TableHead>
              <TableHead>Initiated By / Reason</TableHead>
              <TableHead>Created</TableHead>
              <TableHead className="text-right">View</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {registries.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-6 text-center text-muted-foreground">
                  No registry versions recorded yet.
                </TableCell>
              </TableRow>
            ) : (
              registries.map((r) => (
                <TableRow key={r.id} className={activeRegistry?.id === r.id ? 'bg-accent/60' : undefined}>
                  <TableCell className="font-mono font-semibold text-foreground">v{r.registry_version}</TableCell>
                  <TableCell className="font-mono text-foreground/90">{r.registry_code}</TableCell>
                  <TableCell>
                    <StatusBadge
                      size="sm"
                      status={r.status === 'committed' ? 'success' : 'expired'}
                      label={r.status}
                    />
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{r.leaf_count}</TableCell>
                  <TableCell className="font-mono text-[11px] text-muted-foreground">
                    {r.merkle_root.slice(0, 18)}...
                  </TableCell>
                  <TableCell className="text-foreground/90">
                    <div className="font-mono text-[11px]">{r.initiated_by}</div>
                    {r.correction_reason && (
                      <div className="text-[11px] text-muted-foreground">{r.correction_reason}</div>
                    )}
                  </TableCell>
                  <TableCell className="font-mono text-[11px] text-muted-foreground">
                    {new Date(r.created_at).toLocaleString()}
                  </TableCell>
                  <TableCell className="text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-2">
                      <Dialog>
                        <DialogTrigger asChild>
                          <Button size="sm" variant="outline">
                            View Details
                          </Button>
                        </DialogTrigger>
                        <DialogContent className="max-w-lg">
                          <DialogHeader>
                            <DialogTitle>Registry Commitment v{r.registry_version}</DialogTitle>
                            <DialogDescription>
                              {r.registry_code} · {r.leaf_count} assignment leaves
                            </DialogDescription>
                          </DialogHeader>
                          <div className="space-y-3 text-xs">
                            <div className="rounded-lg border border-border bg-muted/60 p-3 font-mono">
                              <div className="text-muted-foreground">Merkle Root (SHA-256)</div>
                              <div className="mt-1 break-all text-[11px] text-foreground">{r.merkle_root}</div>
                            </div>
                            <div className="grid grid-cols-2 gap-3">
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Initiated By</div>
                                <div className="mt-1 font-mono text-foreground">{r.initiated_by}</div>
                              </div>
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Committed At</div>
                                <div className="mt-1 font-mono text-foreground">
                                  {new Date(r.created_at).toLocaleString()}
                                </div>
                              </div>
                            </div>
                            {r.correction_reason && (
                              <div className="rounded-lg border border-border p-3">
                                <div className="text-muted-foreground">Correction Reason</div>
                                <div className="mt-1 text-foreground">{r.correction_reason}</div>
                              </div>
                            )}
                          </div>
                        </DialogContent>
                      </Dialog>
                      <button
                        type="button"
                        onClick={() => {
                          setActiveRegistry(r);
                          setIntegrityReport(null);
                          setPage(1);
                        }}
                        className="font-medium text-[var(--chart-2)] hover:opacity-80 cursor-pointer"
                      >
                        Inspect
                      </button>
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </section>

      {/* Inclusion Proof Modal */}
      {proofModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-border bg-card p-6 shadow-xl">
            <div className="flex items-start justify-between border-b border-border pb-4">
              <div>
                <div className="font-mono text-xs font-semibold text-[var(--chart-2)]">
                  {proofModal.registry_code} · Leaf #{proofModal.leaf_index}
                </div>
                <h2 className="mt-0.5 text-lg font-semibold text-foreground">
                  Merkle Inclusion Proof — {proofModal.centre_code} ({proofModal.centre_name})
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setProofModal(null)}
                className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted cursor-pointer"
                aria-label="Close proof modal"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4 space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-muted-foreground">
                  Proof Depth: <strong>{proofModal.siblings.length}</strong> sibling hash(es)
                </span>
                <button
                  type="button"
                  disabled={verifyingProof}
                  onClick={() => void handleVerifyProof()}
                  className="gp-btn-primary px-3.5 py-1.5 text-xs cursor-pointer"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {verifyingProof ? 'Verifying...' : 'Verify Inclusion Proof'}
                </button>
              </div>

              {proofVerification && (
                <div
                  className={`rounded-lg border p-3 ${
                    proofVerification.is_valid
                      ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300'
                      : 'border-destructive/30 bg-destructive/10 text-red-950'
                  }`}
                >
                  <div className="font-semibold">
                    {proofVerification.is_valid
                      ? 'Inclusion Proof Verified Against Signed Archived Root Commitment'
                      : `Proof Verification Failed: ${proofVerification.failure_reason}`}
                  </div>
                  <div className="mt-1.5 break-all font-mono text-[11px]">
                    Reconstructed Root: {proofVerification.reconstructed_root}
                  </div>
                </div>
              )}

              <div>
                <h3 className="mb-1 font-semibold text-foreground">Canonical Assignment Record</h3>
                <pre className="overflow-x-auto rounded-lg border border-border bg-muted p-3 font-mono text-[11px] text-foreground">
                  {JSON.stringify(proofModal.assignment_record, null, 2)}
                </pre>
              </div>

              <div>
                <h3 className="mb-1 font-semibold text-foreground">Leaf Hash &amp; Merkle Path</h3>
                <div className="mb-2 break-all rounded-lg border border-border bg-muted/60 p-2 font-mono text-[11px]">
                  <strong>Leaf:</strong> {proofModal.leaf_hash}
                </div>
                <div className="space-y-1.5">
                  {proofModal.siblings.map((sib, idx) => (
                    <div
                      key={idx}
                      className="flex items-center gap-2 rounded-lg border border-border px-2.5 py-1.5 font-mono text-[11px]"
                    >
                      <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold uppercase text-muted-foreground">
                        {sib.position}
                      </span>
                      <span className="break-all text-foreground/90">{sib.hash}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Exported Signed Commitment Modal */}
      {exportModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true">
          <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-border bg-card p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-foreground">
                Exported Signed Root Commitment ({exportModal.registry_code})
              </h2>
              <button
                type="button"
                onClick={() => setExportModal(null)}
                className="rounded-lg p-1 text-muted-foreground hover:bg-muted cursor-pointer"
                aria-label="Close export modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1.5 text-xs text-muted-foreground">
              Archive Reference: <code className="font-mono">{exportModal.archive_ref}</code>
            </p>
            <pre className="mt-3 max-h-96 overflow-auto rounded-lg border border-border bg-muted p-3 font-mono text-[11px] text-emerald-700 dark:text-emerald-300">
              {JSON.stringify(exportModal, null, 2)}
            </pre>
          </div>
        </div>
      )}

      {/* Registry Public Key Modal */}
      {pubKeyModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-lg rounded-2xl border border-border bg-card p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-foreground">
                Registry Root Public Verification Key ({pubKeyModal.signature_algorithm})
              </h2>
              <button
                type="button"
                onClick={() => setPubKeyModal(null)}
                className="rounded-lg p-1 text-muted-foreground hover:bg-muted cursor-pointer"
                aria-label="Close public key modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">
              Dedicated Ed25519 verification key for Merkle root commitments (kept separate from Feature 2 package-manifest signing keys).
            </p>
            <div className="mt-3 font-mono text-xs text-foreground/90">
              Key ID: <strong>{pubKeyModal.signing_key_id}</strong>
            </div>
            <pre className="mt-2 overflow-x-auto rounded-lg border border-border bg-muted p-3 font-mono text-[11px] text-emerald-700 dark:text-emerald-300">
              {pubKeyModal.public_key_pem}
            </pre>
          </div>
        </div>
      )}

      <ConfirmActionDialog
        open={confirmCommitOpen}
        onOpenChange={setConfirmCommitOpen}
        title={needsCorrectionMode ? 'Commit new immutable registry version?' : 'Commit initial Merkle assignment registry?'}
        description={
          needsCorrectionMode
            ? `This will append immutable registry v${(registries[0]?.registry_version ?? 1) + 1} with an Ed25519-signed Merkle root commitment and preserve all previous versions.`
            : 'This will build the deterministic SHA-256 Merkle tree across all committed centre paper packages and sign the root commitment with Ed25519.'
        }
        confirmLabel={needsCorrectionMode ? `Commit Registry v${(registries[0]?.registry_version ?? 1) + 1}` : 'Commit Registry v1'}
        busy={committing}
        onConfirm={executeCommitRegistry}
      />
    </div>
  );
}
