import { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ChevronLeft,
  ChevronRight,
  Eye,
  KeyRound,
  Lock,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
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
  CentrePackageRow,
  CryptoStatus,
  EncryptedPackageDetail,
  GenerationJob,
  PublicVerificationKey,
} from '../types/api';

export function PackagesPage() {
  const [searchParams] = useSearchParams();
  const initialJobId = searchParams.get('job_id') ?? '';

  const [jobs, setJobs] = useState<GenerationJob[]>([]);
  const [jobId, setJobId] = useState(initialJobId);
  const [statusSummary, setStatusSummary] = useState<CryptoStatus | null>(null);
  const [rows, setRows] = useState<CentrePackageRow[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [bulkEncrypting, setBulkEncrypting] = useState(false);
  const [bulkVerifying, setBulkVerifying] = useState(false);
  const [busyPaperId, setBusyPaperId] = useState<number | null>(null);
  const [busyPkgId, setBusyPkgId] = useState<number | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [confirmBulkOpen, setConfirmBulkOpen] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  const [detailModal, setDetailModal] = useState<EncryptedPackageDetail | null>(null);
  const [pubKeyModal, setPubKeyModal] = useState<PublicVerificationKey | null>(null);

  useEffect(() => {
    void api.listJobs().then((list) => {
      const completed = list.filter((j) => j.status === 'completed');
      setJobs(completed);
      if (!jobId && completed.length > 0) {
        setJobId(String(completed[0].id));
      }
    });
  }, [jobId]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const numericJobId = jobId ? Number(jobId) : undefined;
      const [statusRes, listRes] = await Promise.all([
        api.getCryptoStatus({ job_id: numericJobId }),
        api.listCentrePackages({
          job_id: numericJobId,
          search: search || undefined,
          status: statusFilter || undefined,
          page,
          page_size: 25,
        }),
      ]);
      setStatusSummary(statusRes);
      setRows(listRes.items);
      setTotal(listRes.total);
      setTotalPages(listRes.total_pages);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load cryptographic packages.');
    } finally {
      setLoading(false);
    }
  }, [jobId, search, statusFilter, page]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleGenerateAll = async () => {
    setBulkEncrypting(true);
    setError(null);
    setBannerMsg(null);
    try {
      const res = await api.generatePackagesBulk({
        job_id: jobId ? Number(jobId) : undefined,
        force_new_version: false,
      });
      setBannerMsg(
        `Encrypted ${res.created_count} new centre package(s) and reused ${res.reused_count} verified package(s) in ${(res.duration_ms / 1000).toFixed(2)}s. All packages remain locked awaiting authorized release.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Bulk encryption failed.');
    } finally {
      setBulkEncrypting(false);
    }
  };

  const handleVerifyAll = async () => {
    setBulkVerifying(true);
    setError(null);
    setBannerMsg(null);
    try {
      const res = await api.verifyPackagesBulk({
        job_id: jobId ? Number(jobId) : undefined,
      });
      if (res.failed_count > 0) {
        setError(
          `Integrity check detected ${res.failed_count} tampered/invalid package(s) out of ${res.total_verified_checked}.`
        );
      } else {
        setBannerMsg(
          `Verified Ed25519 signatures and SHA-256 hashes for all ${res.verified_count} encrypted package(s) in ${(res.duration_ms / 1000).toFixed(2)}s.`
        );
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Bulk integrity verification failed.');
    } finally {
      setBulkVerifying(false);
    }
  };

  const handleGenerateSingle = async (paperId: number, forceNew = false) => {
    setBusyPaperId(paperId);
    setError(null);
    setBannerMsg(null);
    try {
      const detail = await api.generatePackageForPaper(paperId, forceNew);
      setBannerMsg(`Package ${detail.package_code} (v${detail.package_version}) encrypted, signed, and locked.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate encrypted package.');
    } finally {
      setBusyPaperId(null);
    }
  };

  const handleVerifySingle = async (packageId: number) => {
    setBusyPkgId(packageId);
    setError(null);
    setBannerMsg(null);
    try {
      const res = await api.verifyPackage(packageId);
      if (res.is_valid) {
        setBannerMsg(`Package ${res.package_code}: Signature Verified & Integrity Verified.`);
      } else {
        setError(`Package ${res.package_code} failed verification: ${res.failure_reasons.join(' ')}`);
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Package verification failed.');
    } finally {
      setBusyPkgId(null);
    }
  };

  const handleViewMetadata = async (packageId: number) => {
    setError(null);
    try {
      const detail = await api.getPackageDetail(packageId);
      setDetailModal(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load package metadata.');
    }
  };

  const handleViewPublicKey = async () => {
    setError(null);
    try {
      const key = await api.getPublicVerificationKey();
      setPubKeyModal(key);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load public verification key.');
    }
  };

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Centre Package Vault"
        title="Cryptographic Paper Packages"
        description="Centre-isolated AES-256-GCM encryption (HKDF-SHA256), separated answer keys, and Ed25519-signed manifests."
        actions={
          <>
            <button
              type="button"
              onClick={() => void handleViewPublicKey()}
              className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
            >
              <KeyRound className="h-3.5 w-3.5" />
              Public Verification Key
            </button>
            <button
              type="button"
              disabled={bulkVerifying || !statusSummary || statusSummary.encrypted_count === 0}
              onClick={() => void handleVerifyAll()}
              className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              {bulkVerifying ? 'Verifying All...' : 'Verify All Integrity'}
            </button>
            <button
              type="button"
              disabled={bulkEncrypting || !statusSummary || statusSummary.total_papers === 0}
              onClick={() => setConfirmBulkOpen(true)}
              className="gp-btn-primary px-3.5 py-2 text-xs cursor-pointer"
            >
              <Lock className="h-3.5 w-3.5" />
              {bulkEncrypting
                ? 'Encrypting All Centres...'
                : `Generate Packages for All Centres (${statusSummary?.total_papers ?? 0})`}
            </button>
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
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700 dark:text-emerald-400" />
          <span>{bannerMsg}</span>
        </div>
      )}

      {/* 4-Column Vault Status Strip */}
      {statusSummary && (
        <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Cryptographic Vault Metrics">
          <div className="gp-card p-4">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Encrypted Packages</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-foreground tabular-nums">
                {statusSummary.encrypted_count} / {statusSummary.total_papers}
              </span>
              <StatusBadge
                size="sm"
                status={
                  statusSummary.total_papers > 0 && statusSummary.encrypted_count === statusSummary.total_papers
                    ? 'success'
                    : statusSummary.encrypted_count === 0
                      ? 'expired'
                      : 'in_progress'
                }
                label={
                  statusSummary.total_papers > 0 && statusSummary.encrypted_count === statusSummary.total_papers
                    ? 'Encrypted'
                    : statusSummary.encrypted_count === 0
                      ? 'Not Generated'
                      : 'Partial'
                }
              />
            </div>
            <div className="mt-2 font-mono text-[11px] text-muted-foreground">
              {statusSummary.provider_metadata.encryption_algorithm} · {statusSummary.provider_metadata.kdf_algorithm}
            </div>
          </div>

          <div className="gp-card p-4">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Manifest Signatures</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-foreground tabular-nums">
                {statusSummary.signature_verified_count}
              </span>
              <span className="font-mono text-xs text-muted-foreground">Ed25519</span>
            </div>
            <div className="mt-2 truncate font-mono text-[11px] text-muted-foreground">
              Key ID: {statusSummary.provider_metadata.active_signing_key_id}
            </div>
          </div>

          <div className="gp-card p-4">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Package Integrity</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-foreground tabular-nums">
                {statusSummary.integrity_verified_count}
              </span>
              {statusSummary.verification_failed_count > 0 ? (
                <StatusBadge size="sm" status="failed" label={`${statusSummary.verification_failed_count} Failed`} />
              ) : (
                <StatusBadge size="sm" status="success" label="0 Tamper Alerts" />
              )}
            </div>
            <div className="mt-2 font-mono text-[11px] text-muted-foreground">
              SHA-256 + AAD Context Bound
            </div>
          </div>

          <div className="gp-card p-4">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Release Custody State</div>
            <div className="mt-1.5 flex items-center justify-between">
              <span className="font-mono text-2xl font-semibold text-foreground tabular-nums">
                {statusSummary.locked_count} Locked
              </span>
              <StatusBadge size="sm" status="pending" label="Locked — Awaiting Authorized Release" />
            </div>
            <div className="mt-2 text-[11px] text-muted-foreground">
              {statusSummary.provider_metadata.is_hardware_kms
                ? 'HSM / KMS Provider'
                : 'Dev Env Key Provider (Non-HSM)'}
            </div>
          </div>
        </section>
      )}

      {/* Filter & Job Selector */}
      <div className="gp-card grid grid-cols-1 gap-3 p-3.5 md:grid-cols-12">
        <div className="relative md:col-span-5">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-muted-foreground" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search centre code (CTR-001), city, or paper code..."
            className="gp-input w-full py-1.5 pr-3 pl-9 text-sm"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by package protection status"
          className="gp-input px-3 py-1.5 text-sm md:col-span-3"
        >
          <option value="">All Statuses</option>
          <option value="not_generated">Not Generated</option>
          <option value="encrypted">Encrypted</option>
          <option value="verified">Signature &amp; Integrity Verified</option>
          <option value="failed">Verification Failed</option>
        </select>
        {jobs.length > 0 && (
          <select
            value={jobId}
            onChange={(e) => {
              setJobId(e.target.value);
              setPage(1);
            }}
            aria-label="Select Paper Factory job"
            className="gp-input px-3 py-1.5 font-mono text-xs md:col-span-3"
          >
            {jobs.map((j) => (
              <option key={j.id} value={j.id}>
                Job #{j.id} ({j.exam_code} · {j.generated_papers} papers)
              </option>
            ))}
          </select>
        )}
        <button
          type="button"
          onClick={() => void loadData()}
          className="gp-btn-secondary px-3 py-1.5 text-xs md:col-span-1 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Sync
        </button>
      </div>

      {/* Packages Table */}
      <div className="gp-card overflow-hidden">
        <Table containerClassName="max-h-[600px] overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Centre</TableHead>
              <TableHead>Exam / Paper</TableHead>
              <TableHead className="text-right">Ver</TableHead>
              <TableHead>Encryption</TableHead>
              <TableHead>Manifest Signature</TableHead>
              <TableHead>Integrity</TableHead>
              <TableHead>Release Custody</TableHead>
              <TableHead>Created</TableHead>
              <TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={9} className="px-4 py-10 text-center text-muted-foreground">
                  Loading cryptographic package status...
                </TableCell>
              </TableRow>
            ) : rows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={9} className="px-4 py-10 text-center text-muted-foreground">
                  No generated centre papers available. Run Paper Factory first.
                </TableCell>
              </TableRow>
            ) : (
              rows.map((r) => {
                const hasPkg = r.package_id !== null;
                return (
                  <TableRow key={r.paper_id}>
                    <TableCell>
                      <div className="font-mono font-semibold text-foreground">
                        {r.centre_code}{' '}
                        <span className="font-normal text-muted-foreground">(ID {r.centre_id})</span>
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {r.centre_city} · {r.centre_region}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="font-mono text-foreground">
                        {r.exam_code} <span className="text-muted-foreground">(#{r.exam_id})</span>
                      </div>
                      <Link
                        to={`/admin/papers/${r.paper_id}`}
                        className="font-mono text-[11px] text-[var(--chart-2)] hover:underline"
                      >
                        Paper #{r.paper_id} · {r.paper_code}
                      </Link>
                    </TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {r.package_version ? `v${r.package_version}` : '—'}
                    </TableCell>
                    <TableCell>
                      <StatusBadge
                        size="sm"
                        status={r.encryption_status === 'encrypted' ? 'success' : 'expired'}
                        label={r.encryption_status === 'encrypted' ? 'Encrypted' : 'Not Generated'}
                      />
                    </TableCell>
                    <TableCell>
                      <StatusBadge
                        size="sm"
                        status={
                          r.signature_status === 'verified'
                            ? 'success'
                            : r.signature_status === 'invalid'
                              ? 'failed'
                              : 'expired'
                        }
                        label={
                          r.signature_status === 'verified'
                            ? 'Signature Verified'
                            : r.signature_status === 'invalid'
                              ? 'Verification Failed'
                              : 'Not Generated'
                        }
                      />
                    </TableCell>
                    <TableCell>
                      <StatusBadge
                        size="sm"
                        status={
                          r.integrity_status === 'verified'
                            ? 'success'
                            : r.integrity_status === 'failed'
                              ? 'failed'
                              : 'expired'
                        }
                        label={
                          r.integrity_status === 'verified'
                            ? 'Integrity Verified'
                            : r.integrity_status === 'failed'
                              ? 'Verification Failed'
                              : 'Not Generated'
                        }
                      />
                    </TableCell>
                    <TableCell>
                      {r.release_status === 'locked' ? (
                        <StatusBadge size="sm" status="pending" label="Locked — Awaiting Authorized Release" />
                      ) : (
                        <StatusBadge size="sm" status="expired" label="Not Generated" />
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-[11px] text-muted-foreground whitespace-nowrap">
                      {r.created_at ? new Date(r.created_at).toLocaleString() : '—'}
                    </TableCell>
                    <TableCell className="text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        {!hasPkg ? (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busyPaperId === r.paper_id}
                            onClick={() => void handleGenerateSingle(r.paper_id)}
                          >
                            {busyPaperId === r.paper_id ? 'Encrypting...' : 'Generate Package'}
                          </Button>
                        ) : (
                          <>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busyPkgId === r.package_id}
                              onClick={() => r.package_id && void handleVerifySingle(r.package_id)}
                            >
                              {busyPkgId === r.package_id ? 'Checking...' : 'Verify Integrity'}
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => r.package_id && void handleViewMetadata(r.package_id)}
                              className="border border-border bg-accent text-foreground hover:bg-accent/80"
                            >
                              <Eye className="h-3 w-3" />
                              Metadata
                            </Button>
                          </>
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
          <TableFooter>
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={9} className="px-4 py-3 text-xs font-normal text-muted-foreground">
                <div className="flex items-center justify-between">
                  <div className="tabular-nums">
                    Page <span className="font-mono font-semibold text-foreground">{page}</span> of{' '}
                    <span className="font-mono font-semibold text-foreground">{totalPages}</span> ({total.toLocaleString()} centres)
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
      </div>

      {/* Package Metadata & Audit Modal */}
      <Dialog open={Boolean(detailModal)} onOpenChange={(open) => !open && setDetailModal(null)}>
        <DialogContent className="max-h-[90vh] max-w-3xl overflow-y-auto">
          {detailModal && (
            <>
              <DialogHeader className="border-b border-border pb-4">
                <div className="font-mono text-xs font-semibold text-[var(--chart-2)]">{detailModal.package_code}</div>
                <DialogTitle>
                  {detailModal.centre_code} — {detailModal.centre_name}
                </DialogTitle>
                <DialogDescription asChild>
                  <div className="mt-1.5 flex flex-wrap gap-2">
                    <StatusBadge size="sm" status="success" label="Encrypted" />
                    <StatusBadge
                      size="sm"
                      status={detailModal.signature_status === 'verified' ? 'success' : 'failed'}
                      label={detailModal.signature_status === 'verified' ? 'Signature Verified' : 'Signature Invalid'}
                    />
                    <StatusBadge
                      size="sm"
                      status={detailModal.integrity_status === 'verified' ? 'success' : 'failed'}
                      label={detailModal.integrity_status === 'verified' ? 'Integrity Verified' : 'Verification Failed'}
                    />
                    <StatusBadge size="sm" status="pending" label="Locked — Awaiting Authorized Release" />
                  </div>
                </DialogDescription>
              </DialogHeader>

              <div className="space-y-5 text-xs">
                <dl className="grid grid-cols-1 gap-3 rounded-xl border border-border bg-muted/60 p-4 sm:grid-cols-2">
                  <div>
                    <dt className="text-muted-foreground">Algorithms</dt>
                    <dd className="mt-0.5 font-mono font-semibold text-foreground">
                      {detailModal.algorithm} · {detailModal.kdf_algorithm} · {detailModal.signature_algorithm}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Signing Key ID</dt>
                    <dd className="mt-0.5 font-mono font-semibold text-foreground">{detailModal.signing_key_id}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Questions Nonce (96-bit)</dt>
                    <dd className="mt-0.5 font-mono text-foreground/90">{detailModal.questions_nonce_b64}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Answer Key Nonce (96-bit)</dt>
                    <dd className="mt-0.5 font-mono text-foreground/90">{detailModal.answer_key_nonce_b64}</dd>
                  </div>
                  <div className="sm:col-span-2">
                    <dt className="text-muted-foreground">Question-Set SHA-256</dt>
                    <dd className="mt-0.5 break-all font-mono text-foreground/90">{detailModal.question_set_hash}</dd>
                  </div>
                  <div className="sm:col-span-2">
                    <dt className="text-muted-foreground">Encrypted Questions Payload SHA-256</dt>
                    <dd className="mt-0.5 break-all font-mono text-foreground/90">{detailModal.encrypted_questions_hash}</dd>
                  </div>
                  <div className="sm:col-span-2">
                    <dt className="text-muted-foreground">Encrypted Answer-Key Payload SHA-256</dt>
                    <dd className="mt-0.5 break-all font-mono text-foreground/90">{detailModal.encrypted_answer_key_hash}</dd>
                  </div>
                  <div className="sm:col-span-2">
                    <dt className="text-muted-foreground">Final Package Archive SHA-256</dt>
                    <dd className="mt-0.5 break-all font-mono text-foreground/90">{detailModal.package_hash}</dd>
                  </div>
                </dl>

                <div>
                  <h3 className="mb-1.5 font-semibold text-foreground">Signed Canonical Manifest</h3>
                  <pre className="max-h-52 overflow-auto rounded-lg border border-border bg-muted p-3 font-mono text-[11px] text-foreground">
                    {JSON.stringify(detailModal.manifest_json, null, 2)}
                  </pre>
                </div>

                <div>
                  <h3 className="mb-1.5 font-semibold text-foreground">Ed25519 Manifest Signature (Base64)</h3>
                  <div className="break-all rounded-lg border border-border bg-muted/60 p-2.5 font-mono text-[11px] text-foreground/90">
                    {detailModal.manifest_signature_b64}
                  </div>
                </div>

                <div>
                  <h3 className="mb-1.5 font-semibold text-foreground">Custody &amp; Integrity Audit Events</h3>
                  <div className="overflow-hidden rounded-lg border border-border">
                    <Table className="text-xs">
                      <TableHeader>
                        <TableRow className="hover:bg-transparent">
                          <TableHead className="h-9 px-3 py-2">Event</TableHead>
                          <TableHead className="h-9 px-3 py-2">Outcome</TableHead>
                          <TableHead className="h-9 px-3 py-2">Timestamp</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody className="font-mono">
                        {detailModal.audit_logs.map((log) => (
                          <TableRow key={log.id}>
                            <TableCell className="px-3 py-2 text-foreground">{log.event_type}</TableCell>
                            <TableCell className="px-3 py-2">
                              <StatusBadge
                                size="sm"
                                status={log.outcome === 'success' ? 'success' : 'failed'}
                                label={log.outcome}
                              />
                            </TableCell>
                            <TableCell className="px-3 py-2 text-muted-foreground">
                              {new Date(log.created_at).toLocaleString()}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* Public Verification Key Modal */}
      <Dialog open={Boolean(pubKeyModal)} onOpenChange={(open) => !open && setPubKeyModal(null)}>
        <DialogContent className="max-w-lg">
          {pubKeyModal && (
            <>
              <DialogHeader>
                <DialogTitle>
                  Centre Public Verification Key ({pubKeyModal.signature_algorithm})
                </DialogTitle>
                <DialogDescription>
                  Distribute this public Ed25519 key to examination centres to verify manifest authenticity.
                  Private signing keys and HKDF master secrets never leave the secure backend key provider.
                </DialogDescription>
              </DialogHeader>
              <div className="font-mono text-xs text-foreground/90">
                Key ID: <strong>{pubKeyModal.signing_key_id}</strong>
              </div>
              <pre className="overflow-x-auto rounded-lg border border-border bg-muted p-3 font-mono text-[11px] text-emerald-700 dark:text-emerald-300">
                {pubKeyModal.public_key_pem}
              </pre>
            </>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmActionDialog
        open={confirmBulkOpen}
        onOpenChange={setConfirmBulkOpen}
        title="Encrypt packages for all centres?"
        description={`This bulk cryptographic operation will encrypt question and answer-key payloads via AES-256-GCM and sign Ed25519 manifests for ${statusSummary?.total_papers ?? 0} papers.`}
        confirmLabel="Generate Encrypted Packages"
        busy={bulkEncrypting}
        onConfirm={handleGenerateAll}
      />
    </div>
  );
}
