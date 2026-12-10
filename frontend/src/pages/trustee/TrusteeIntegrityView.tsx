import { useEffect, useState } from 'react';
import { CheckCircle2, FileCheck2, Play, Search, ShieldAlert, XCircle } from 'lucide-react';
import { trusteeApi } from '../../api/trusteeClient';
import { StatusBadge, type StatusVariant } from '@/components/ui/status-badge';
import type {
  TrusteeInclusionProof,
  TrusteeIntegrityReport,
  TrusteePortalRequest,
  TrusteeProofVerifyResult,
  VerificationState,
} from '../../types/trustee';

interface TrusteeIntegrityViewProps {
  token: string;
  requests: TrusteePortalRequest[];
  selectedRequestId: number | null;
  integrityReports: Record<number, TrusteeIntegrityReport>;
  onSelectRequest: (requestId: number) => void;
  onReportUpdated: (requestId: number, report: TrusteeIntegrityReport) => void;
}

const CHECK_LABELS: Array<{
  key: keyof TrusteeIntegrityReport['checks'];
  title: string;
  description: string;
}> = [
  {
    key: 'merkle_root_signature',
    title: 'Merkle Root Ed25519 Signature',
    description: 'Verifies the independent Ed25519 signature on the committed registry root.',
  },
  {
    key: 'merkle_inclusion_proof',
    title: 'Merkle Inclusion Proof Verification',
    description: 'Generates and cryptographically verifies a canonical SHA-256 inclusion path against the root.',
  },
  {
    key: 'assignment_integrity',
    title: 'Centre-to-Paper Assignment Integrity',
    description: 'Recomputes canonical assignment leaf hashes for assigned centres against persisted papers.',
  },
  {
    key: 'package_sha256_hashes',
    title: 'Encrypted Package SHA-256 Hashes',
    description: 'Verifies on-disk encrypted package archives and SHA-256 digests against registry hashes.',
  },
  {
    key: 'registry_version_consistency',
    title: 'Registry Version Consistency',
    description: 'Confirms the release request references an active, committed Merkle registry version.',
  },
  {
    key: 'release_manifest_verification',
    title: 'Release Manifest Ed25519 Verification',
    description: 'Verifies centre package manifests using the separate package-signing Ed25519 key.',
  },
];

function stateToVariant(state: VerificationState): StatusVariant {
  if (state === 'verified') return 'success';
  if (state === 'failed') return 'failed';
  if (state === 'pending') return 'in_review';
  return 'expired';
}

function stateToLabel(state: VerificationState): string {
  if (state === 'verified') return 'Verified';
  if (state === 'failed') return 'Failed';
  if (state === 'pending') return 'Pending';
  return 'Not Available';
}

export function TrusteeIntegrityView({
  token,
  requests,
  selectedRequestId,
  integrityReports,
  onSelectRequest,
  onReportUpdated,
}: TrusteeIntegrityViewProps) {
  const activeId = selectedRequestId ?? requests[0]?.id ?? null;
  const activeRequest = requests.find((r) => r.id === activeId) ?? null;
  const report = activeRequest ? integrityReports[activeRequest.id] ?? null : null;

  const [centreInput, setCentreInput] = useState<string>('');
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [proofCentreId, setProofCentreId] = useState<string>('1');
  const [proofLoading, setProofLoading] = useState(false);
  const [proofData, setProofData] = useState<TrusteeInclusionProof | null>(null);
  const [proofVerify, setProofVerify] = useState<TrusteeProofVerifyResult | null>(null);
  const [proofError, setProofError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    setProofData(null);
    setProofVerify(null);
    setProofError(null);
  }, [activeId]);

  async function handleRunVerification() {
    if (!activeRequest) return;
    setRunning(true);
    setError(null);
    try {
      const parsedCentre = centreInput.trim() ? Number(centreInput.trim()) : undefined;
      if (parsedCentre !== undefined && (!Number.isInteger(parsedCentre) || parsedCentre <= 0)) {
        throw new Error('Centre ID must be a positive integer.');
      }
      const res = await trusteeApi.verifyIntegrity(token, activeRequest.id, parsedCentre);
      onReportUpdated(activeRequest.id, res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Integrity verification request failed.');
    } finally {
      setRunning(false);
    }
  }

  async function handleInspectProof() {
    if (!activeRequest) return;
    const cid = Number(proofCentreId.trim());
    if (!Number.isInteger(cid) || cid <= 0) {
      setProofError('Enter a valid numeric Centre ID (e.g. 1..500).');
      return;
    }
    setProofLoading(true);
    setProofError(null);
    setProofVerify(null);
    try {
      const proof = await trusteeApi.getInclusionProof(token, activeRequest.id, cid);
      setProofData(proof);
      const verify = await trusteeApi.verifyInclusionProof(token, {
        registry_id: activeRequest.registry_id,
        assignment_record: proof.assignment_record as Record<string, unknown>,
        leaf_hash: proof.leaf_hash,
        siblings: proof.siblings,
      });
      setProofVerify(verify);
    } catch (err) {
      setProofError(err instanceof Error ? err.message : 'Failed to inspect inclusion proof.');
    } finally {
      setProofLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between border-b border-border pb-4">
        <div>
          <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-[var(--chart-2)]">
            Cryptographic Custody Audit
          </p>
          <h1 className="mt-1 text-xl font-semibold tracking-tight text-foreground">
            Cryptographic Integrity Verification
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Verify Merkle root signatures, assignment leaves, inclusion paths, package digests, and manifests before release approval.
          </p>
        </div>
        {requests.length > 0 && (
          <div className="flex items-center gap-2">
            <label htmlFor="integrity-req-select" className="text-xs font-medium text-muted-foreground">
              Release Request
            </label>
            <select
              id="integrity-req-select"
              value={activeId ?? ''}
              onChange={(e) => onSelectRequest(Number(e.target.value))}
              className="gp-input px-3 py-1.5 font-mono text-xs"
            >
              {requests.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.request_code} · {r.exam_code} (v{r.registry_version})
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {!activeRequest ? (
        <div className="gp-card p-8 text-center text-sm text-muted-foreground">
          No release requests are available to verify yet.
        </div>
      ) : (
        <>
          <div className="gp-card p-5">
            <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-sm font-semibold text-foreground">
                    {activeRequest.request_code}
                  </span>
                  <StatusBadge
                    status={running ? 'in_progress' : report ? stateToVariant(report.overall_status) : 'pending'}
                    spin={running}
                    label={
                      running
                        ? 'Verifying Proofs'
                        : report
                          ? `Overall: ${stateToLabel(report.overall_status)}`
                          : 'Overall: Pending Execution'
                    }
                  />
                </div>
                <div className="font-mono text-xs text-muted-foreground">
                  Registry {activeRequest.registry_code} (v{activeRequest.registry_version}) · Root{' '}
                  {activeRequest.merkle_root.slice(0, 20)}...
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={centreInput}
                  onChange={(e) => setCentreInput(e.target.value)}
                  placeholder="Sample Centre ID (auto)"
                  aria-label="Optional sample centre ID"
                  className="gp-input w-44 px-3 py-1.5 font-mono text-xs"
                />
                <button
                  type="button"
                  disabled={running}
                  onClick={() => void handleRunVerification()}
                  className="gp-btn-primary px-4 py-2 text-xs cursor-pointer"
                >
                  <Play className="h-3.5 w-3.5" />
                  {running ? 'Verifying Cryptographic Proofs...' : 'Run Live Verification'}
                </button>
              </div>
            </div>

            {error && (
              <div className="mt-4 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                {error}
              </div>
            )}

            {!report && (
              <div className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2.5 text-xs text-amber-700 dark:text-amber-300">
                Cryptographic verification has not run in this session yet. All checks remain <strong>Pending</strong> until backend verification executes.
              </div>
            )}
          </div>

          {/* 6 Check Cards */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {CHECK_LABELS.map((item) => {
              const status: VerificationState = report ? report.checks[item.key] : 'pending';
              return (
                <div
                  key={item.key}
                  className="gp-card p-4"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h2 className="text-sm font-semibold text-foreground">{item.title}</h2>
                      <p className="mt-1 text-xs text-muted-foreground">{item.description}</p>
                    </div>
                    <StatusBadge
                      size="sm"
                      status={stateToVariant(status)}
                      label={stateToLabel(status)}
                    />
                  </div>
                </div>
              );
            })}
          </div>

          {/* Detailed Verification Report */}
          {report && (
            <div className="gp-card p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/70 pb-3">
                <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                  {report.overall_status === 'verified' ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-700 dark:text-emerald-400" />
                  ) : (
                    <XCircle className="h-4 w-4 text-destructive" />
                  )}
                  Backend Verification Report
                </div>
                <span className="font-mono text-xs text-muted-foreground">
                  Verified At: {new Date(report.checked_at).toLocaleString()}
                </span>
              </div>

              <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-4">
                <div>
                  <dt className="text-muted-foreground">Packages Verified</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                    {report.package_verified_count} / {report.package_total_count}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Sample Inclusion Proof Centre</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-foreground">
                    {report.sample_proof_centre_code ?? 'N/A'}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Registry Version</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-foreground">
                    v{report.registry_version} ({report.registry_code})
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Merkle Root</dt>
                  <dd className="mt-0.5 truncate font-mono text-foreground/90" title={report.merkle_root}>
                    {report.merkle_root}
                  </dd>
                </div>
              </dl>

              {report.failure_reasons.length > 0 && (
                <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-xs text-destructive">
                  <div className="flex items-center gap-1.5 font-semibold">
                    <ShieldAlert className="h-4 w-4" />
                    Detected Integrity Failures
                  </div>
                  <ul className="mt-1 list-disc pl-5 space-y-0.5 font-mono">
                    {report.failure_reasons.map((msg, idx) => (
                      <li key={idx}>{msg}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {/* Centre Inclusion Proof Inspector */}
          <div className="gp-card p-5 space-y-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
                  <FileCheck2 className="h-4 w-4 text-[var(--chart-2)]" />
                  Centre Merkle Inclusion Proof Inspector
                </h2>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  Audit a single centre assignment proof against the committed Merkle root without downloading plaintext papers.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={proofCentreId}
                  onChange={(e) => setProofCentreId(e.target.value)}
                  placeholder="Centre ID (e.g. 1)"
                  aria-label="Centre ID for inclusion proof"
                  className="gp-input w-36 px-3 py-1.5 font-mono text-xs"
                />
                <button
                  type="button"
                  disabled={proofLoading}
                  onClick={() => void handleInspectProof()}
                  className="gp-btn-secondary px-3 py-1.5 text-xs cursor-pointer"
                >
                  <Search className="h-3.5 w-3.5" />
                  {proofLoading ? 'Checking...' : 'Verify Proof'}
                </button>
              </div>
            </div>

            {proofError && (
              <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                {proofError}
              </div>
            )}

            {proofData && (
              <div className="rounded-lg border border-border bg-muted/60 p-4 text-xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-foreground">
                    {proofData.centre_code} ({proofData.centre_name}) · Leaf Index {proofData.leaf_index} · Depth {proofData.siblings.length}
                  </span>
                  {proofVerify && (
                    <StatusBadge
                      size="sm"
                      status={proofVerify.is_valid ? 'success' : 'failed'}
                      label={proofVerify.is_valid ? 'Proof Verified Against Root' : 'Proof Verification Failed'}
                    />
                  )}
                </div>
                <div className="font-mono text-[11px] text-foreground/90 break-all">
                  <div>Leaf Hash: {proofData.leaf_hash}</div>
                  {proofVerify && <div>Reconstructed Root: {proofVerify.reconstructed_root}</div>}
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
