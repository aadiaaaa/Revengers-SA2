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
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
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

  const handleCommitRegistry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!adminToken.trim()) {
      setError('Enter the Custodian Admin Token to authorize committing a Merkle registry.');
      return;
    }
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
        adminToken.trim()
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
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Merkle Tree Assignment Registry
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Immutable SHA-256 Merkle commitment binding centre-to-paper assignments and encrypted package hashes, signed via Ed25519.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleViewPublicKey()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <KeyRound className="h-3.5 w-3.5" />
            Registry Public Key
          </button>
          {activeRegistry && (
            <>
              <button
                type="button"
                onClick={() => void handleExportCommitment()}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" />
                Export Signed Commitment
              </button>
              <button
                type="button"
                disabled={verifyingRegistry}
                onClick={() => void handleVerifyIntegrity()}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-50 cursor-pointer"
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                {verifyingRegistry ? 'Verifying Registry...' : 'Verify Registry Integrity'}
              </button>
            </>
          )}
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {bannerMsg && (
        <div className="flex items-start gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
          <span>{bannerMsg}</span>
        </div>
      )}

      {/* Registry Status & Commitment Summary */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              <GitBranch className="h-4.5 w-4.5 text-slate-700" aria-hidden="true" />
              <h2 className="text-base font-semibold text-slate-900">Active Registry Commitment</h2>
            </div>
            {activeRegistry ? (
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge
                  label={activeRegistry.status === 'committed' ? 'Committed (Immutable)' : 'Superseded (Historical)'}
                  tone={activeRegistry.status === 'committed' ? 'pass' : 'neutral'}
                />
                {activeRegistry.commitment && (
                  <StatusBadge
                    label={
                      activeRegistry.commitment.verification_status === 'verified'
                        ? 'Signature & Archive Verified'
                        : 'Tamper / Verification Failed'
                    }
                    tone={activeRegistry.commitment.verification_status === 'verified' ? 'pass' : 'fail'}
                  />
                )}
              </div>
            ) : (
              <StatusBadge label="Not Committed" tone="neutral" />
            )}
          </div>

          {loading ? (
            <div className="mt-4 h-36 animate-pulse rounded bg-slate-100" />
          ) : activeRegistry ? (
            <dl className="mt-4 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              <div>
                <dt className="text-slate-500">Registry Code &amp; Version</dt>
                <dd className="mt-0.5 font-mono font-semibold text-slate-900">
                  {activeRegistry.registry_code} (v{activeRegistry.registry_version})
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Registered Assignments</dt>
                <dd className="mt-0.5 font-mono font-semibold text-slate-900 tabular-nums">
                  {activeRegistry.leaf_count.toLocaleString()} centre leaves
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-slate-500">Deterministic Merkle Root (SHA-256)</dt>
                <dd className="mt-0.5 break-all rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-[11px] font-semibold text-slate-900">
                  {activeRegistry.merkle_root}
                </dd>
              </div>
              {activeRegistry.commitment && (
                <>
                  <div>
                    <dt className="text-slate-500">Signing Key ID (Root Only)</dt>
                    <dd className="mt-0.5 font-mono text-slate-800">
                      {activeRegistry.commitment.signing_key_id}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Independent Archive Ref</dt>
                    <dd className="mt-0.5 truncate font-mono text-slate-800">
                      {activeRegistry.commitment.archive_ref}
                    </dd>
                  </div>
                </>
              )}
              <div>
                <dt className="text-slate-500">Initiated By</dt>
                <dd className="mt-0.5 font-mono text-slate-800">{activeRegistry.initiated_by}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Committed At</dt>
                <dd className="mt-0.5 font-mono text-slate-800">
                  {new Date(activeRegistry.created_at).toLocaleString()}
                </dd>
              </div>
              {activeRegistry.correction_reason && (
                <div className="sm:col-span-2">
                  <dt className="text-slate-500">Correction Reason</dt>
                  <dd className="mt-0.5 text-slate-800">{activeRegistry.correction_reason}</dd>
                </div>
              )}
            </dl>
          ) : (
            <p className="mt-4 text-sm text-slate-500">
              No Merkle assignment registry committed yet for this exam. Ensure all 500 centre papers are encrypted in Feature 2, then commit an immutable registry using custodian authorization.
            </p>
          )}

          {integrityReport && (
            <div
              className={`mt-4 rounded-md border p-3.5 text-xs ${
                integrityReport.is_valid
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-950'
                  : 'border-red-200 bg-red-50 text-red-950'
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
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-5">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-slate-700" aria-hidden="true" />
              <h2 className="text-base font-semibold text-slate-900">
                {needsCorrectionMode ? 'Commit New Registry Version' : 'Commit Assignment Registry'}
              </h2>
            </div>
            <button
              type="button"
              onClick={() => void loadRegistries(selectedExamId)}
              className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
              aria-label="Refresh registry"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>

          <form onSubmit={(e) => void handleCommitRegistry(e)} className="space-y-3">
            <div>
              <label htmlFor="reg-exam" className="block text-xs font-medium text-slate-700">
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
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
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
                <label htmlFor="reg-token" className="block text-xs font-medium text-slate-700">
                  Custodian Admin Token
                </label>
                <input
                  id="reg-token"
                  type="password"
                  required
                  value={adminToken}
                  onChange={(e) => setAdminToken(e.target.value)}
                  placeholder="Enter token (dev: backend/.keys/dev_admin_token.txt)"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-xs"
                />
              </div>
              <div>
                <label htmlFor="reg-actor" className="block text-xs font-medium text-slate-700">
                  Initiated By
                </label>
                <input
                  id="reg-actor"
                  required
                  value={initiatedBy}
                  onChange={(e) => setInitiatedBy(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-xs"
                />
              </div>
            </div>

            {needsCorrectionMode && (
              <div>
                <label htmlFor="reg-reason" className="block text-xs font-medium text-slate-700">
                  Correction Reason (Required for new immutable version)
                </label>
                <input
                  id="reg-reason"
                  required
                  value={correctionReason}
                  onChange={(e) => setCorrectionReason(e.target.value)}
                  placeholder="e.g., Re-committed after CTR-014 package version rotation"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs"
                />
              </div>
            )}

            <button
              type="submit"
              disabled={committing || !selectedExamId}
              className="w-full rounded-md bg-[#0D1B2A] px-4 py-2 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-50 cursor-pointer"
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
        <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
          <div className="flex flex-col gap-3 border-b border-slate-200 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Committed Assignment Leaves ({leavesTotal.toLocaleString()})
              </h2>
              <p className="text-xs text-slate-500">
                Inspect any centre leaf and verify its standalone Merkle inclusion proof against the committed root.
              </p>
            </div>
            <div className="relative w-full sm:w-80">
              <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
              <input
                type="search"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search centre code, leaf hash, or package hash..."
                className="w-full rounded-md border border-slate-300 py-1.5 pr-3 pl-9 text-xs"
              />
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 font-semibold text-slate-600">
                <tr>
                  <th className="px-4 py-3">Idx</th>
                  <th className="px-4 py-3">Centre</th>
                  <th className="px-4 py-3 text-right">Paper / Pkg</th>
                  <th className="px-4 py-3">Question Set Hash</th>
                  <th className="px-4 py-3">Encrypted Package Hash</th>
                  <th className="px-4 py-3">Leaf Hash</th>
                  <th className="px-4 py-3 text-right">Inclusion Proof</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                {leaves.map((lf) => (
                  <tr key={lf.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5 text-slate-500">#{lf.leaf_index}</td>
                    <td className="px-4 py-2.5 font-sans">
                      <span className="font-mono font-semibold text-slate-900">{lf.centre_code}</span>{' '}
                      <span className="text-slate-500">(ID {lf.centre_id})</span>
                    </td>
                    <td className="px-4 py-2.5 text-right text-slate-800">
                      P#{lf.paper_id} / Pkg#{lf.package_id} v{lf.package_version}
                    </td>
                    <td className="px-4 py-2.5 text-[11px] text-slate-600">
                      {lf.question_set_hash.slice(0, 14)}...
                    </td>
                    <td className="px-4 py-2.5 text-[11px] text-slate-600">
                      {lf.encrypted_package_hash.slice(0, 14)}...
                    </td>
                    <td className="px-4 py-2.5 text-[11px] font-semibold text-slate-900">
                      {lf.leaf_hash.slice(0, 16)}...
                    </td>
                    <td className="px-4 py-2.5 text-right font-sans">
                      <button
                        type="button"
                        onClick={() => void handleInspectProof(lf.centre_id)}
                        className="rounded border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-800 hover:bg-blue-100 cursor-pointer"
                      >
                        Inspect &amp; Verify Proof
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between border-t border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
            <div className="tabular-nums">
              Page <span className="font-mono font-semibold">{page}</span> of{' '}
              <span className="font-mono font-semibold">{totalPages}</span> ({leavesTotal.toLocaleString()} leaves)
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
        </section>
      )}

      {/* Historical Registry Versions */}
      <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Historical Registry Versions</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Version</th>
                <th className="px-4 py-3">Code</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Leaves</th>
                <th className="px-4 py-3">Merkle Root</th>
                <th className="px-4 py-3">Initiated By / Reason</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3 text-right">View</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {registries.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-6 text-center text-slate-500">
                    No registry versions recorded yet.
                  </td>
                </tr>
              ) : (
                registries.map((r) => (
                  <tr key={r.id} className={activeRegistry?.id === r.id ? 'bg-blue-50/40' : 'hover:bg-slate-50'}>
                    <td className="px-4 py-3 font-mono font-semibold text-slate-900">v{r.registry_version}</td>
                    <td className="px-4 py-3 font-mono text-slate-800">{r.registry_code}</td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        label={r.status}
                        tone={r.status === 'committed' ? 'pass' : 'neutral'}
                      />
                    </td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">{r.leaf_count}</td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-600">
                      {r.merkle_root.slice(0, 18)}...
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      <div className="font-mono text-[11px]">{r.initiated_by}</div>
                      {r.correction_reason && (
                        <div className="text-[11px] text-slate-500">{r.correction_reason}</div>
                      )}
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-500">
                      {new Date(r.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => {
                          setActiveRegistry(r);
                          setIntegrityReport(null);
                          setPage(1);
                        }}
                        className="font-medium text-blue-700 hover:text-blue-900 cursor-pointer"
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Inclusion Proof Modal */}
      {proofModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4" role="dialog" aria-modal="true">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-start justify-between border-b border-slate-200 pb-4">
              <div>
                <div className="font-mono text-xs font-semibold text-blue-800">
                  {proofModal.registry_code} · Leaf #{proofModal.leaf_index}
                </div>
                <h2 className="mt-0.5 text-lg font-semibold text-slate-900">
                  Merkle Inclusion Proof — {proofModal.centre_code} ({proofModal.centre_name})
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setProofModal(null)}
                className="rounded p-1.5 text-slate-400 hover:bg-slate-100 cursor-pointer"
                aria-label="Close proof modal"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4 space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-slate-600">
                  Proof Depth: <strong>{proofModal.siblings.length}</strong> sibling hash(es)
                </span>
                <button
                  type="button"
                  disabled={verifyingProof}
                  onClick={() => void handleVerifyProof()}
                  className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-50 cursor-pointer"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {verifyingProof ? 'Verifying...' : 'Verify Inclusion Proof'}
                </button>
              </div>

              {proofVerification && (
                <div
                  className={`rounded-md border p-3 ${
                    proofVerification.is_valid
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-950'
                      : 'border-red-200 bg-red-50 text-red-950'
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
                <h3 className="mb-1 font-semibold text-slate-900">Canonical Assignment Record</h3>
                <pre className="overflow-x-auto rounded border border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
                  {JSON.stringify(proofModal.assignment_record, null, 2)}
                </pre>
              </div>

              <div>
                <h3 className="mb-1 font-semibold text-slate-900">Leaf Hash &amp; Merkle Path</h3>
                <div className="mb-2 break-all rounded border border-slate-200 bg-slate-50 p-2 font-mono text-[11px]">
                  <strong>Leaf:</strong> {proofModal.leaf_hash}
                </div>
                <div className="space-y-1.5">
                  {proofModal.siblings.map((sib, idx) => (
                    <div
                      key={idx}
                      className="flex items-center gap-2 rounded border border-slate-200 px-2.5 py-1.5 font-mono text-[11px]"
                    >
                      <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-700">
                        {sib.position}
                      </span>
                      <span className="break-all text-slate-800">{sib.hash}</span>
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
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4" role="dialog" aria-modal="true">
          <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                Exported Signed Root Commitment ({exportModal.registry_code})
              </h2>
              <button
                type="button"
                onClick={() => setExportModal(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 cursor-pointer"
                aria-label="Close export modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1.5 text-xs text-slate-600">
              Archive Reference: <code className="font-mono">{exportModal.archive_ref}</code>
            </p>
            <pre className="mt-3 max-h-96 overflow-auto rounded border border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-emerald-300">
              {JSON.stringify(exportModal, null, 2)}
            </pre>
          </div>
        </div>
      )}

      {/* Registry Public Key Modal */}
      {pubKeyModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-lg rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                Registry Root Public Verification Key ({pubKeyModal.signature_algorithm})
              </h2>
              <button
                type="button"
                onClick={() => setPubKeyModal(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 cursor-pointer"
                aria-label="Close public key modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-2 text-xs text-slate-600">
              Dedicated Ed25519 verification key for Merkle root commitments (kept separate from Feature 2 package-manifest signing keys).
            </p>
            <div className="mt-3 font-mono text-xs text-slate-700">
              Key ID: <strong>{pubKeyModal.signing_key_id}</strong>
            </div>
            <pre className="mt-2 overflow-x-auto rounded border border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-emerald-300">
              {pubKeyModal.public_key_pem}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
