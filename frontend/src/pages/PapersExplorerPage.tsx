import { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ChevronLeft, ChevronRight, ExternalLink, Lock, Search, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge, mapStatusVariant } from '@/components/ui/status-badge';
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
  const [lifecycleFilter, setLifecycleFilter] = useState('');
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
          lifecycle_status: lifecycleFilter || undefined,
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
  }, [jobId, search, region, lifecycleFilter, sortBy, sortDir, page]);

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
      <CorbelPageHeader
        eyebrow="Examination Paper Registry"
        title="Centre-Wise Paper Explorer"
        description={
          <span className="tabular-nums">
            {total.toLocaleString()} centre-assigned examination paper(s) persisted in PostgreSQL.
          </span>
        }
        actions={
          jobs.length > 0 ? (
            <div className="flex items-center gap-2">
              <label htmlFor="exp-job" className="text-xs font-medium text-muted-foreground">
                Generation Run:
              </label>
              <select
                id="exp-job"
                value={jobId}
                onChange={(e) => {
                  setJobId(e.target.value);
                  setPage(1);
                }}
                className="gp-input px-3 py-1.5 font-mono text-xs"
              >
                {jobs.map((j) => (
                  <option key={j.id} value={j.id}>
                    Job #{j.id} ({j.exam_code} · {j.generated_papers} papers)
                  </option>
                ))}
              </select>
            </div>
          ) : undefined
        }
      />

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          {error}
        </div>
      )}

      {cryptoStatus && cryptoStatus.total_papers > 0 && (
        <div className="gp-card flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <span className="inline-flex items-center gap-1.5 font-semibold text-foreground">
              <Lock className="h-3.5 w-3.5 text-[var(--chart-2)]" aria-hidden="true" />
              Cryptographic Custody:
            </span>
            <span className="font-mono text-muted-foreground tabular-nums">
              {cryptoStatus.encrypted_count}/{cryptoStatus.total_papers} Encrypted ·{' '}
              {cryptoStatus.integrity_verified_count} Integrity Verified
            </span>
            <StatusBadge
              size="sm"
              status={
                cryptoStatus.encrypted_count === cryptoStatus.total_papers
                  ? 'pending'
                  : cryptoStatus.encrypted_count === 0
                    ? 'expired'
                    : 'in_progress'
              }
              label={
                cryptoStatus.encrypted_count === cryptoStatus.total_papers
                  ? 'Locked — Awaiting Authorized Release'
                  : cryptoStatus.encrypted_count === 0
                    ? 'Not Generated'
                    : 'Partial Encryption'
              }
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {cryptoStatus.encrypted_count < cryptoStatus.total_papers && (
              <button
                type="button"
                disabled={encryptingAll}
                onClick={() => void handleEncryptAll()}
                className="gp-btn-primary px-3 py-1.5 text-xs cursor-pointer"
              >
                <Lock className="h-3.5 w-3.5" />
                {encryptingAll ? 'Encrypting...' : 'Encrypt All Centres'}
              </button>
            )}
            <Link
              to={`/admin/packages${jobId ? `?job_id=${jobId}` : ''}`}
              className="gp-btn-secondary px-3 py-1.5 text-xs"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              Open Package Vault
            </Link>
          </div>
        </div>
      )}

      {/* Search & Filter Strip */}
      <div className="gp-card grid grid-cols-1 gap-3 p-3.5 sm:grid-cols-12">
        <div className="relative sm:col-span-5">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-muted-foreground" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by centre code (CTR-001), city, centre name, paper code, or hash..."
            className="gp-input w-full py-1.5 pr-3 pl-9 text-sm"
          />
        </div>
        <select
          value={region}
          onChange={(e) => {
            setRegion(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by region"
          className="gp-input px-3 py-1.5 text-sm sm:col-span-3"
        >
          <option value="">All Regions</option>
          <option value="North">North</option>
          <option value="South">South</option>
          <option value="East">East</option>
          <option value="West">West</option>
          <option value="Central">Central</option>
          <option value="North-East">North-East</option>
        </select>
        <select
          value={lifecycleFilter}
          onChange={(e) => {
            setLifecycleFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by lifecycle stage"
          className="gp-input px-3 py-1.5 text-sm sm:col-span-2"
        >
          <option value="">All Lifecycle Stages</option>
          <option value="GENERATED">GENERATED</option>
          <option value="MERKLE_REGISTERED">MERKLE_REGISTERED</option>
          <option value="AWAITING_AUTHORIZATION">AWAITING_AUTHORIZATION</option>
          <option value="AUTHORIZED">AUTHORIZED</option>
          <option value="RELEASED">RELEASED</option>
        </select>
        <div className="flex items-center justify-end font-mono text-xs text-muted-foreground sm:col-span-2">
          Sort: {sortBy} ({sortDir})
        </div>
      </div>

      <div className="gp-card overflow-hidden">
        <Table containerClassName="max-h-[600px] overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>
                <button
                  type="button"
                  onClick={() => toggleSort('centre_code')}
                  className="hover:text-foreground cursor-pointer"
                >
                  Centre Code
                </button>
              </TableHead>
              <TableHead>Centre &amp; City</TableHead>
              <TableHead>Paper Code</TableHead>
              <TableHead className="text-right">Q / Marks</TableHead>
              <TableHead className="text-right">E / M / H</TableHead>
              <TableHead className="text-right">
                <button
                  type="button"
                  onClick={() => toggleSort('max_setter')}
                  className="hover:text-foreground cursor-pointer"
                >
                  Max Setter
                </button>
              </TableHead>
              <TableHead className="text-right">
                <button
                  type="button"
                  onClick={() => toggleSort('max_overlap')}
                  className="hover:text-foreground cursor-pointer"
                >
                  Max / Mean Overlap
                </button>
              </TableHead>
              <TableHead>Fingerprint</TableHead>
              <TableHead>Lifecycle &amp; Merkle</TableHead>
              <TableHead className="text-right">Detail</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={10} className="px-4 py-10 text-center text-muted-foreground">
                  Loading centre papers...
                </TableCell>
              </TableRow>
            ) : papers.length === 0 ? (
              <TableRow>
                <TableCell colSpan={10} className="px-4 py-10 text-center text-muted-foreground">
                  No generated papers found. Run the Paper Factory to generate centre-specific papers.
                </TableCell>
              </TableRow>
            ) : (
              papers.map((p) => (
                <TableRow key={p.id}>
                  <TableCell className="font-mono font-semibold text-foreground">
                    {p.centre_code}
                  </TableCell>
                  <TableCell>
                    <div className="font-medium text-foreground">{p.centre_name}</div>
                    <div className="text-[11px] text-muted-foreground">
                      {p.centre_city} · {p.centre_region}
                    </div>
                  </TableCell>
                  <TableCell className="font-mono text-foreground/90">{p.paper_code}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {p.total_questions} / {p.total_marks}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums text-muted-foreground">
                    {p.easy_count}/{p.medium_count}/{p.hard_count}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {p.max_setter_count} ({p.distinct_setters} setters)
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    <span className="font-semibold text-foreground">{p.max_overlap_with_other}</span>
                    <span className="text-muted-foreground"> / {p.mean_overlap_with_other}</span>
                  </TableCell>
                  <TableCell className="font-mono text-[11px] text-muted-foreground">
                    <div>{p.question_set_hash.slice(0, 12)}</div>
                    {p.bank_version && (
                      <div className="text-[10px] text-muted-foreground/70">{p.bank_version} · {p.creator_username ?? 'admin'}</div>
                    )}
                  </TableCell>
                  <TableCell>
                    <StatusBadge
                      size="sm"
                      status={
                        p.lifecycle_status
                          ? mapStatusVariant(p.lifecycle_status)
                          : p.is_valid
                            ? 'in_progress'
                            : 'failed'
                      }
                      label={p.lifecycle_status ?? (p.is_valid ? 'GENERATED' : 'Invalid')}
                    />
                    {p.merkle_leaf_hash && (
                      <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                        Leaf {p.merkle_leaf_hash.slice(0, 10)}
                      </div>
                    )}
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
                            <DialogTitle>Paper {p.paper_code}</DialogTitle>
                            <DialogDescription>
                              Centre {p.centre_code} — {p.centre_name} ({p.centre_city}, {p.centre_region})
                            </DialogDescription>
                          </DialogHeader>
                          <div className="grid grid-cols-2 gap-3 text-xs">
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Questions / Marks</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {p.total_questions} / {p.total_marks}
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Difficulty Mix (E / M / H)</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {p.easy_count} / {p.medium_count} / {p.hard_count}
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Setter Spread</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                Max {p.max_setter_count} · {p.distinct_setters} setters
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Max / Mean Overlap</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {p.max_overlap_with_other} / {p.mean_overlap_with_other}
                              </div>
                            </div>
                            <div className="col-span-2 rounded-lg border border-border bg-muted/60 p-3 font-mono text-[11px] space-y-1">
                              <div className="text-muted-foreground">Question Set SHA-256</div>
                              <div className="break-all text-foreground">{p.question_set_hash}</div>
                              {p.merkle_leaf_hash && (
                                <>
                                  <div className="pt-1 text-muted-foreground">Merkle Leaf Hash</div>
                                  <div className="break-all text-foreground">{p.merkle_leaf_hash}</div>
                                </>
                              )}
                            </div>
                          </div>
                        </DialogContent>
                      </Dialog>
                      <Link
                        to={`/admin/papers/${p.id}`}
                        className="inline-flex items-center gap-1 font-medium text-[var(--chart-2)] hover:opacity-80"
                      >
                        Inspect
                        <ExternalLink className="h-3.5 w-3.5" />
                      </Link>
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
          <TableFooter>
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={10} className="px-4 py-3 text-xs font-normal text-muted-foreground">
                <div className="flex items-center justify-between">
                  <div className="tabular-nums">
                    Page <span className="font-mono font-semibold text-foreground">{page}</span> of{' '}
                    <span className="font-mono font-semibold text-foreground">{totalPages}</span> ({total.toLocaleString()} papers)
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
    </div>
  );
}
