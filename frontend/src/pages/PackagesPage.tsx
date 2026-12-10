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
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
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
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Cryptographic Paper Packages
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Centre-isolated AES-256-GCM encryption (HKDF-SHA256), separated answer keys, and Ed25519-signed manifests.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleViewPublicKey()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <KeyRound className="h-3.5 w-3.5" />
            Public Verification Key
          </button>
          <button
            type="button"
            disabled={bulkVerifying || !statusSummary || statusSummary.encrypted_count === 0}
            onClick={() => void handleVerifyAll()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            {bulkVerifying ? 'Verifying All...' : 'Verify All Integrity'}
          </button>
          <button
            type="button"
            disabled={bulkEncrypting || !statusSummary || statusSummary.total_papers === 0}
            onClick={() => void handleGenerateAll()}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-50 cursor-pointer"
          >
            <Lock className="h-3.5 w-3.5" />
            {bulkEncrypting
              ? 'Encrypting All Centres...'
              : `Generate Packages for All Centres (${statusSummary?.total_papers ?? 0})`}
          </button>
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
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
          <span>{bannerMsg}</span>
        </div>
      )}

      {/* 4-Column Vault Status Strip */}
      {statusSummary && (
        <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Cryptographic Vault Metrics">
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="text-xs font-medium text-slate-500">Encrypted Packages</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                {statusSummary.encrypted_count} / {statusSummary.total_papers}
              </span>
              <StatusBadge
                label={
                  statusSummary.total_papers > 0 && statusSummary.encrypted_count === statusSummary.total_papers
                    ? 'Encrypted'
                    : statusSummary.encrypted_count === 0
                      ? 'Not Generated'
                      : 'Partial'
                }
                tone={
                  statusSummary.total_papers > 0 && statusSummary.encrypted_count === statusSummary.total_papers
                    ? 'pass'
                    : statusSummary.encrypted_count === 0
                      ? 'neutral'
                      : 'warn'
                }
              />
            </div>
            <div className="mt-2 font-mono text-[11px] text-slate-500">
              {statusSummary.provider_metadata.encryption_algorithm} · {statusSummary.provider_metadata.kdf_algorithm}
            </div>
          </div>

          <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="text-xs font-medium text-slate-500">Manifest Signatures</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                {statusSummary.signature_verified_count}
              </span>
              <span className="font-mono text-xs text-slate-500">Ed25519</span>
            </div>
            <div className="mt-2 truncate font-mono text-[11px] text-slate-500">
              Key ID: {statusSummary.provider_metadata.active_signing_key_id}
            </div>
          </div>

          <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="text-xs font-medium text-slate-500">Package Integrity</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                {statusSummary.integrity_verified_count}
              </span>
              {statusSummary.verification_failed_count > 0 ? (
                <StatusBadge label={`${statusSummary.verification_failed_count} Failed`} tone="fail" />
              ) : (
                <StatusBadge label="0 Tamper Alerts" tone="pass" />
              )}
            </div>
            <div className="mt-2 font-mono text-[11px] text-slate-500">
              SHA-256 + AAD Context Bound
            </div>
          </div>

          <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="text-xs font-medium text-slate-500">Release Custody State</div>
            <div className="mt-1.5 flex items-center justify-between">
              <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                {statusSummary.locked_count} Locked
              </span>
              <StatusBadge label="Locked — Awaiting Authorized Release" tone="warn" />
            </div>
            <div className="mt-2 text-[11px] text-slate-500">
              {statusSummary.provider_metadata.is_hardware_kms
                ? 'HSM / KMS Provider'
                : 'Dev Env Key Provider (Non-HSM)'}
            </div>
          </div>
        </section>
      )}

      {/* Filter & Job Selector */}
      <div className="grid grid-cols-1 gap-3 rounded-lg border border-[#E2E8F0] bg-white p-3.5 md:grid-cols-12">
        <div className="relative md:col-span-5">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search centre code (CTR-001), city, or paper code..."
            className="w-full rounded-md border border-slate-300 py-1.5 pr-3 pl-9 text-sm focus:border-blue-600 focus:outline-none"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by package protection status"
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm md:col-span-3"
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
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs md:col-span-3"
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
          className="inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 md:col-span-1 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Sync
        </button>
      </div>

      {/* Packages Table */}
      <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Centre</th>
                <th className="px-4 py-3">Exam / Paper</th>
                <th className="px-4 py-3 text-right">Ver</th>
                <th className="px-4 py-3">Encryption</th>
                <th className="px-4 py-3">Manifest Signature</th>
                <th className="px-4 py-3">Integrity</th>
                <th className="px-4 py-3">Release Custody</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-slate-500">
                    Loading cryptographic package status...
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-slate-500">
                    No generated centre papers available. Run Paper Factory first.
                  </td>
                </tr>
              ) : (
                rows.map((r) => {
                  const hasPkg = r.package_id !== null;
                  return (
                    <tr key={r.paper_id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <div className="font-mono font-semibold text-slate-900">
                          {r.centre_code}{' '}
                          <span className="font-normal text-slate-400">(ID {r.centre_id})</span>
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {r.centre_city} · {r.centre_region}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-mono text-slate-800">
                          {r.exam_code} <span className="text-slate-400">(#{r.exam_id})</span>
                        </div>
                        <Link
                          to={`/papers/${r.paper_id}`}
                          className="font-mono text-[11px] text-blue-700 hover:underline"
                        >
                          Paper #{r.paper_id} · {r.paper_code}
                        </Link>
                      </td>
                      <td className="px-4 py-3 text-right font-mono tabular-nums">
                        {r.package_version ? `v${r.package_version}` : '—'}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge
                          label={r.encryption_status === 'encrypted' ? 'Encrypted' : 'Not Generated'}
                          tone={r.encryption_status === 'encrypted' ? 'pass' : 'neutral'}
                        />
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge
                          label={
                            r.signature_status === 'verified'
                              ? 'Signature Verified'
                              : r.signature_status === 'invalid'
                                ? 'Verification Failed'
                                : 'Not Generated'
                          }
                          tone={
                            r.signature_status === 'verified'
                              ? 'pass'
                              : r.signature_status === 'invalid'
                                ? 'fail'
                                : 'neutral'
                          }
                        />
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge
                          label={
                            r.integrity_status === 'verified'
                              ? 'Integrity Verified'
                              : r.integrity_status === 'failed'
                                ? 'Verification Failed'
                                : 'Not Generated'
                          }
                          tone={
                            r.integrity_status === 'verified'
                              ? 'pass'
                              : r.integrity_status === 'failed'
                                ? 'fail'
                                : 'neutral'
                          }
                        />
                      </td>
                      <td className="px-4 py-3">
                        {r.release_status === 'locked' ? (
                          <StatusBadge label="Locked — Awaiting Authorized Release" tone="warn" />
                        ) : (
                          <StatusBadge label="Not Generated" tone="neutral" />
                        )}
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                        {r.created_at ? new Date(r.created_at).toLocaleString() : '—'}
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          {!hasPkg ? (
                            <button
                              type="button"
                              disabled={busyPaperId === r.paper_id}
                              onClick={() => void handleGenerateSingle(r.paper_id)}
                              className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
                            >
                              {busyPaperId === r.paper_id ? 'Encrypting...' : 'Generate Package'}
                            </button>
                          ) : (
                            <>
                              <button
                                type="button"
                                disabled={busyPkgId === r.package_id}
                                onClick={() => r.package_id && void handleVerifySingle(r.package_id)}
                                className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
                              >
                                {busyPkgId === r.package_id ? 'Checking...' : 'Verify Integrity'}
                              </button>
                              <button
                                type="button"
                                onClick={() => r.package_id && void handleViewMetadata(r.package_id)}
                                className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-800 hover:bg-blue-100 cursor-pointer"
                              >
                                <Eye className="h-3 w-3" />
                                Metadata
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
          <div className="tabular-nums">
            Page <span className="font-mono font-semibold">{page}</span> of{' '}
            <span className="font-mono font-semibold">{totalPages}</span> ({total.toLocaleString()} centres)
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
      </div>

      {/* Package Metadata & Audit Modal */}
      {detailModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4" role="dialog" aria-modal="true">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 pb-4">
              <div>
                <div className="font-mono text-xs font-semibold text-blue-800">{detailModal.package_code}</div>
                <h2 className="mt-0.5 text-lg font-semibold text-slate-900">
                  {detailModal.centre_code} — {detailModal.centre_name}
                </h2>
                <div className="mt-1.5 flex flex-wrap gap-2">
                  <StatusBadge label="Encrypted" tone="pass" />
                  <StatusBadge
                    label={detailModal.signature_status === 'verified' ? 'Signature Verified' : 'Signature Invalid'}
                    tone={detailModal.signature_status === 'verified' ? 'pass' : 'fail'}
                  />
                  <StatusBadge
                    label={detailModal.integrity_status === 'verified' ? 'Integrity Verified' : 'Verification Failed'}
                    tone={detailModal.integrity_status === 'verified' ? 'pass' : 'fail'}
                  />
                  <StatusBadge label="Locked — Awaiting Authorized Release" tone="warn" />
                </div>
              </div>
              <button
                type="button"
                onClick={() => setDetailModal(null)}
                className="rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
                aria-label="Close package metadata modal"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4 space-y-5 text-xs">
              <dl className="grid grid-cols-1 gap-3 rounded-md border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2">
                <div>
                  <dt className="text-slate-500">Algorithms</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-slate-900">
                    {detailModal.algorithm} · {detailModal.kdf_algorithm} · {detailModal.signature_algorithm}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">Signing Key ID</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-slate-900">{detailModal.signing_key_id}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Questions Nonce (96-bit)</dt>
                  <dd className="mt-0.5 font-mono text-slate-800">{detailModal.questions_nonce_b64}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Answer Key Nonce (96-bit)</dt>
                  <dd className="mt-0.5 font-mono text-slate-800">{detailModal.answer_key_nonce_b64}</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-slate-500">Question-Set SHA-256</dt>
                  <dd className="mt-0.5 break-all font-mono text-slate-800">{detailModal.question_set_hash}</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-slate-500">Encrypted Questions Payload SHA-256</dt>
                  <dd className="mt-0.5 break-all font-mono text-slate-800">{detailModal.encrypted_questions_hash}</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-slate-500">Encrypted Answer-Key Payload SHA-256</dt>
                  <dd className="mt-0.5 break-all font-mono text-slate-800">{detailModal.encrypted_answer_key_hash}</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-slate-500">Final Package Archive SHA-256</dt>
                  <dd className="mt-0.5 break-all font-mono text-slate-800">{detailModal.package_hash}</dd>
                </div>
              </dl>

              <div>
                <h3 className="mb-1.5 font-semibold text-slate-900">Signed Canonical Manifest</h3>
                <pre className="max-h-52 overflow-auto rounded border border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
                  {JSON.stringify(detailModal.manifest_json, null, 2)}
                </pre>
              </div>

              <div>
                <h3 className="mb-1.5 font-semibold text-slate-900">Ed25519 Manifest Signature (Base64)</h3>
                <div className="break-all rounded border border-slate-200 bg-slate-50 p-2.5 font-mono text-[11px] text-slate-800">
                  {detailModal.manifest_signature_b64}
                </div>
              </div>

              <div>
                <h3 className="mb-1.5 font-semibold text-slate-900">Custody &amp; Integrity Audit Events</h3>
                <div className="overflow-hidden rounded border border-slate-200">
                  <table className="min-w-full divide-y divide-slate-200">
                    <thead className="bg-slate-50 text-slate-600">
                      <tr>
                        <th className="px-3 py-2 text-left">Event</th>
                        <th className="px-3 py-2 text-left">Outcome</th>
                        <th className="px-3 py-2 text-left">Timestamp</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 font-mono">
                      {detailModal.audit_logs.map((log) => (
                        <tr key={log.id}>
                          <td className="px-3 py-2 text-slate-800">{log.event_type}</td>
                          <td className="px-3 py-2">
                            <StatusBadge label={log.outcome} tone={log.outcome === 'success' ? 'pass' : 'fail'} />
                          </td>
                          <td className="px-3 py-2 text-slate-500">
                            {new Date(log.created_at).toLocaleString()}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Public Verification Key Modal */}
      {pubKeyModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-lg rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                Centre Public Verification Key ({pubKeyModal.signature_algorithm})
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
              Distribute this public Ed25519 key to examination centres to verify manifest authenticity.
              Private signing keys and HKDF master secrets never leave the secure backend key provider.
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
