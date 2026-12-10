import { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ChevronLeft, ChevronRight, ExternalLink, Lock, Search, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { CryptoStatus, GenerationJob, PaperSummary } from '../types/api';

export function PapersExplorerPage() {
  const [searchParams] = useSearchParams();
  const initialJobId = searchParams.get('job_id') ?? '';

  const [jobs, setJobs] = useState<GenerationJob[]>([]);
  const [jobId, setJobId] = useState(initialJobId);
  const [papers, setPapers] = useState<PaperSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [search, setSearch] = useState('');
  const [region, setRegion] = useState('');
  const [sortBy, setSortBy] = useState('centre_code');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cryptoStatus, setCryptoStatus] = useState<CryptoStatus | null>(null);
  const [encryptingAll, setEncryptingAll] = useState(false);

  useEffect(() => {
    void api.listJobs().then((list) => {
      const completed = list.filter((j) => j.status === 'completed');
      setJobs(completed);
      if (!jobId && completed.length > 0) {
        setJobId(String(completed[0].id));
      }
    });
  }, [jobId]);

  const loadPapers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [papersResult, cryptoResult] = await Promise.allSettled([
        api.listPapers({
          job_id: jobId || undefined,
          search: search || undefined,
          region: region || undefined,
          sort_by: sortBy,
          sort_dir: sortDir,
          page,
          page_size: 25,
        }),
        api.getCryptoStatus({ job_id: jobId ? Number(jobId) : undefined }),
      ]);

      if (papersResult.status === 'fulfilled') {
        setPapers(papersResult.value.items);
        setTotal(papersResult.value.total);
        setTotalPages(papersResult.value.total_pages);
      } else {
        throw papersResult.reason;
      }

      if (cryptoResult.status === 'fulfilled') {
        setCryptoStatus(cryptoResult.value);
      } else {
        // Non-blocking: crypto custody banner should never hide persisted centre papers
        setCryptoStatus(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load centre papers.');
    } finally {
      setLoading(false);
    }
  }, [jobId, search, region, sortBy, sortDir, page]);

  const handleEncryptAll = async () => {
    setEncryptingAll(true);
    setError(null);
    try {
      await api.generatePackagesBulk({ job_id: jobId ? Number(jobId) : undefined });
      await loadPapers();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Bulk encryption failed.');
    } finally {
      setEncryptingAll(false);
    }
  };

  useEffect(() => {
    void loadPapers();
  }, [loadPapers]);

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(col);
      setSortDir(col === 'centre_code' ? 'asc' : 'desc');
    }
    setPage(1);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Centre-Wise Paper Explorer
          </h1>
          <p className="mt-1 text-sm text-slate-600 tabular-nums">
            {total.toLocaleString()} centre-assigned examination paper(s) persisted in PostgreSQL.
          </p>
        </div>
        {jobs.length > 0 && (
          <div className="flex items-center gap-2">
            <label htmlFor="exp-job" className="text-xs font-medium text-slate-600">
              Generation Run:
            </label>
            <select
              id="exp-job"
              value={jobId}
              onChange={(e) => {
                setJobId(e.target.value);
                setPage(1);
              }}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs"
            >
              {jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  Job #{j.id} ({j.exam_code} · {j.generated_papers} papers)
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {cryptoStatus && cryptoStatus.total_papers > 0 && (
        <div className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-white px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-900">
              <Lock className="h-3.5 w-3.5 text-slate-700" aria-hidden="true" />
              Cryptographic Custody:
            </span>
            <span className="font-mono text-slate-700 tabular-nums">
              {cryptoStatus.encrypted_count}/{cryptoStatus.total_papers} Encrypted ·{' '}
              {cryptoStatus.integrity_verified_count} Integrity Verified
            </span>
            <StatusBadge
              label={
                cryptoStatus.encrypted_count === cryptoStatus.total_papers
                  ? 'Locked — Awaiting Authorized Release'
                  : cryptoStatus.encrypted_count === 0
                    ? 'Not Generated'
                    : 'Partial Encryption'
              }
              tone={
                cryptoStatus.encrypted_count === cryptoStatus.total_papers
                  ? 'warn'
                  : 'neutral'
              }
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {cryptoStatus.encrypted_count < cryptoStatus.total_papers && (
              <button
                type="button"
                disabled={encryptingAll}
                onClick={() => void handleEncryptAll()}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-50 cursor-pointer"
              >
                <Lock className="h-3.5 w-3.5" />
                {encryptingAll ? 'Encrypting...' : 'Encrypt All Centres'}
              </button>
            )}
            <Link
              to={`/packages${jobId ? `?job_id=${jobId}` : ''}`}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              Open Package Vault
            </Link>
          </div>
        </div>
      )}

      {/* Search & Filter Strip */}
      <div className="grid grid-cols-1 gap-3 rounded-lg border border-[#E2E8F0] bg-white p-3.5 sm:grid-cols-12">
        <div className="relative sm:col-span-7">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by centre code (CTR-001), city, centre name, paper code, or hash..."
            className="w-full rounded-md border border-slate-300 py-1.5 pr-3 pl-9 text-sm focus:border-blue-600 focus:outline-none"
          />
        </div>
        <select
          value={region}
          onChange={(e) => {
            setRegion(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by region"
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm sm:col-span-3"
        >
          <option value="">All Regions</option>
          <option value="North">North</option>
          <option value="South">South</option>
          <option value="East">East</option>
          <option value="West">West</option>
          <option value="Central">Central</option>
          <option value="North-East">North-East</option>
        </select>
        <div className="flex items-center justify-end font-mono text-xs text-slate-500 sm:col-span-2">
          Sort: {sortBy} ({sortDir})
        </div>
      </div>

      <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort('centre_code')}
                    className="hover:text-slate-900 cursor-pointer"
                  >
                    Centre Code
                  </button>
                </th>
                <th className="px-4 py-3">Centre &amp; City</th>
                <th className="px-4 py-3">Paper Code</th>
                <th className="px-4 py-3 text-right">Q / Marks</th>
                <th className="px-4 py-3 text-right">E / M / H</th>
                <th className="px-4 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => toggleSort('max_setter')}
                    className="hover:text-slate-900 cursor-pointer"
                  >
                    Max Setter
                  </button>
                </th>
                <th className="px-4 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => toggleSort('max_overlap')}
                    className="hover:text-slate-900 cursor-pointer"
                  >
                    Max / Mean Overlap
                  </button>
                </th>
                <th className="px-4 py-3">Fingerprint</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Detail</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={10} className="px-4 py-10 text-center text-slate-500">
                    Loading centre papers...
                  </td>
                </tr>
              ) : papers.length === 0 ? (
                <tr>
                  <td colSpan={10} className="px-4 py-10 text-center text-slate-500">
                    No generated papers found. Run the Paper Factory to generate centre-specific papers.
                  </td>
                </tr>
              ) : (
                papers.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-mono font-semibold text-slate-900">
                      {p.centre_code}
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{p.centre_name}</div>
                      <div className="text-[11px] text-slate-500">
                        {p.centre_city} · {p.centre_region}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-800">{p.paper_code}</td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">
                      {p.total_questions} / {p.total_marks}
                    </td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums text-slate-700">
                      {p.easy_count}/{p.medium_count}/{p.hard_count}
                    </td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">
                      {p.max_setter_count} ({p.distinct_setters} setters)
                    </td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">
                      <span className="font-semibold text-slate-900">{p.max_overlap_with_other}</span>
                      <span className="text-slate-400"> / {p.mean_overlap_with_other}</span>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-500">
                      {p.question_set_hash.slice(0, 12)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge label={p.is_valid ? 'Valid' : 'Invalid'} tone={p.is_valid ? 'pass' : 'fail'} />
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        to={`/admin/papers/${p.id}`}
                        className="inline-flex items-center gap-1 font-medium text-blue-700 hover:text-blue-900"
                      >
                        Inspect
                        <ExternalLink className="h-3.5 w-3.5" />
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
          <div className="tabular-nums">
            Page <span className="font-mono font-semibold">{page}</span> of{' '}
            <span className="font-mono font-semibold">{totalPages}</span> ({total.toLocaleString()} papers)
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
    </div>
  );
}
