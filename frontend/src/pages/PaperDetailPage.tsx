import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Eye, EyeOff, Lock, Search, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import { DifficultyBadge, StatusBadge } from '@/components/ui/status-badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { CentrePackageRow, EncryptedPackageDetail, PaperDetail } from '../types/api';

export function PaperDetailPage() {
  const { paperId } = useParams<{ paperId: string }>();
  const [paper, setPaper] = useState<PaperDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [showKeys, setShowKeys] = useState(false);
  const [topicFilter, setTopicFilter] = useState('');
  const [diffFilter, setDiffFilter] = useState('');
  const [search, setSearch] = useState('');

  const [pkgRow, setPkgRow] = useState<CentrePackageRow | null>(null);
  const [pkgDetail, setPkgDetail] = useState<EncryptedPackageDetail | null>(null);
  const [pkgBusy, setPkgBusy] = useState(false);
  const [pkgMsg, setPkgMsg] = useState<string | null>(null);

  const loadPackageStatus = useCallback(async (p: PaperDetail) => {
    try {
      const list = await api.listCentrePackages({
        job_id: p.job_id,
        search: p.centre_code,
        page: 1,
        page_size: 20,
      });
      const match = list.items.find((r) => r.paper_id === p.id) ?? null;
      setPkgRow(match);
      if (match?.package_id) {
        const detail = await api.getPackageDetail(match.package_id);
        setPkgDetail(detail);
      } else {
        setPkgDetail(null);
      }
    } catch {
      // non-blocking
    }
  }, []);

  useEffect(() => {
    if (!paperId) return;
    setLoading(true);
    setError(null);
    api
      .getPaperDetail(Number(paperId))
      .then((p) => {
        setPaper(p);
        return loadPackageStatus(p);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load paper detail.'))
      .finally(() => setLoading(false));
  }, [paperId, loadPackageStatus]);

  const handleEncryptPaper = async () => {
    if (!paper) return;
    setPkgBusy(true);
    setPkgMsg(null);
    try {
      const created = await api.generatePackageForPaper(paper.id, false);
      setPkgDetail(created);
      await loadPackageStatus(paper);
      setPkgMsg(`Encrypted package ${created.package_code} generated and signed.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to encrypt paper.');
    } finally {
      setPkgBusy(false);
    }
  };

  const handleVerifyPaperPackage = async () => {
    if (!paper || !pkgDetail) return;
    setPkgBusy(true);
    setPkgMsg(null);
    try {
      const res = await api.verifyPackage(pkgDetail.id);
      await loadPackageStatus(paper);
      setPkgMsg(
        res.is_valid
          ? `Package ${res.package_code}: Signature Verified & Integrity Verified.`
          : `Verification failed: ${res.failure_reasons.join(' ')}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Package verification failed.');
    } finally {
      setPkgBusy(false);
    }
  };

  const filteredQuestions = useMemo(() => {
    if (!paper) return [];
    const q = search.trim().toLowerCase();
    return paper.questions.filter((item) => {
      if (topicFilter && item.topic_code !== topicFilter) return false;
      if (diffFilter && item.difficulty !== diffFilter) return false;
      if (!q) return true;
      return (
        item.question_code.toLowerCase().includes(q) ||
        item.stem.toLowerCase().includes(q) ||
        item.setter_code.toLowerCase().includes(q)
      );
    });
  }, [paper, topicFilter, diffFilter, search]);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-64 animate-pulse rounded bg-muted" />
        <div className="h-44 animate-pulse rounded-xl border border-border bg-card" />
        <div className="h-96 animate-pulse rounded-xl border border-border bg-card" />
      </div>
    );
  }

  if (error || !paper) {
    return (
      <div className="space-y-4">
        <Link to="/admin/papers" className="inline-flex items-center gap-1.5 text-sm text-[var(--chart-2)] hover:underline">
          <ArrowLeft className="h-4 w-4" />
          Back to Centre Papers
        </Link>
        <div className="rounded-xl border border-destructive/30 bg-destructive/10 p-6 text-sm text-destructive">
          {error ?? 'Paper not found.'}
        </div>
      </div>
    );
  }

  const checks = Object.entries(paper.validation_details.checks ?? {});

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to={`/admin/papers?job_id=${paper.job_id}`}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Centre Paper Explorer
        </Link>
        <button
          type="button"
          onClick={() => setShowKeys((v) => !v)}
          className="gp-btn-secondary px-3 py-1.5 text-xs cursor-pointer"
        >
          {showKeys ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
          {showKeys ? 'Hide Answer Keys' : 'Reveal Answer Keys'}
        </button>
      </div>

      {/* Paper Identity & Custody Header */}
      <section className="gp-card p-6">
        <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="font-mono text-xs font-semibold text-[var(--chart-2)]">{paper.centre_code}</span>
              <span className="text-border">·</span>
              <span className="text-xs text-muted-foreground">
                {paper.centre_city}, {paper.centre_region}
              </span>
              <StatusBadge
                size="sm"
                status={paper.is_valid ? 'success' : 'failed'}
                label={paper.is_valid ? 'All Constraints Verified' : 'Validation Error'}
              />
            </div>
            <h1 className="mt-1.5 text-xl font-semibold tracking-tight text-foreground">{paper.centre_name}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 font-mono text-xs text-muted-foreground">
              <span>Paper Code: <strong className="text-foreground">{paper.paper_code}</strong></span>
              <span>SHA-256 Set Hash: <strong className="text-foreground">{paper.question_set_hash}</strong></span>
            </div>
          </div>

          <dl className="grid grid-cols-3 gap-4 rounded-xl border border-border bg-muted/60 px-4 py-3 text-center font-mono tabular-nums">
            <div>
              <dt className="text-[11px] text-muted-foreground">Questions</dt>
              <dd className="text-lg font-semibold text-foreground">{paper.total_questions}</dd>
            </div>
            <div>
              <dt className="text-[11px] text-muted-foreground">Total Marks</dt>
              <dd className="text-lg font-semibold text-foreground">{paper.total_marks}</dd>
            </div>
            <div>
              <dt className="text-[11px] text-muted-foreground">Max Overlap</dt>
              <dd className="text-lg font-semibold text-foreground">{paper.max_overlap_with_other}</dd>
            </div>
          </dl>
        </div>

        {/* Hard Constraint Checks */}
        {checks.length > 0 && (
          <div className="mt-5 grid grid-cols-2 gap-2 border-t border-border/70 pt-4 sm:grid-cols-3 lg:grid-cols-6">
            {checks.map(([key, passed]) => (
              <div
                key={key}
                className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium ${
                  passed
                    ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                    : 'border-destructive/30 bg-destructive/10 text-destructive'
                }`}
              >
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">{key.replace(/_/g, ' ')}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Feature 2: Cryptographic Package Protection Panel */}
      <section className="gp-card p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Lock className="h-4 w-4 text-[var(--chart-2)]" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-foreground">
                Cryptographic Package Protection
              </h2>
              {pkgDetail ? (
                <>
                  <StatusBadge size="sm" status="success" label="Encrypted" />
                  <StatusBadge
                    size="sm"
                    status={pkgDetail.signature_status === 'verified' ? 'success' : 'failed'}
                    label={
                      pkgDetail.signature_status === 'verified'
                        ? 'Signature Verified'
                        : 'Verification Failed'
                    }
                  />
                  <StatusBadge
                    size="sm"
                    status={pkgDetail.integrity_status === 'verified' ? 'success' : 'failed'}
                    label={
                      pkgDetail.integrity_status === 'verified'
                        ? 'Integrity Verified'
                        : 'Verification Failed'
                    }
                  />
                  <StatusBadge size="sm" status="pending" label="Locked — Awaiting Authorized Release" />
                </>
              ) : (
                <StatusBadge
                  size="sm"
                  status={pkgRow ? 'expired' : 'in_progress'}
                  spin={!pkgRow}
                  label={pkgRow ? 'Not Generated' : 'Checking...'}
                />
              )}
            </div>
            {pkgDetail ? (
              <p className="mt-1.5 font-mono text-xs text-muted-foreground">
                {pkgDetail.package_code} · v{pkgDetail.package_version} · {pkgDetail.algorithm} /{' '}
                {pkgDetail.kdf_algorithm} · Signed by {pkgDetail.signing_key_id} · Created{' '}
                {new Date(pkgDetail.created_at).toLocaleString()}
              </p>
            ) : (
              <p className="mt-1 text-xs text-muted-foreground">
                Generate an independent AES-256-GCM encrypted package (with separated answer key and Ed25519 manifest) for {paper.centre_code}.
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!pkgDetail ? (
              <button
                type="button"
                disabled={pkgBusy}
                onClick={() => void handleEncryptPaper()}
                className="gp-btn-primary px-3.5 py-2 text-xs cursor-pointer"
              >
                <Lock className="h-3.5 w-3.5" />
                {pkgBusy ? 'Encrypting...' : 'Generate Encrypted Package'}
              </button>
            ) : (
              <>
                <button
                  type="button"
                  disabled={pkgBusy}
                  onClick={() => void handleVerifyPaperPackage()}
                  className="gp-btn-secondary px-3 py-1.5 text-xs cursor-pointer"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {pkgBusy ? 'Verifying...' : 'Verify Package Integrity'}
                </button>
                <Link
                  to={`/admin/packages?job_id=${paper.job_id}`}
                  className="gp-btn-secondary px-3 py-1.5 text-xs"
                >
                  View in Vault
                </Link>
              </>
            )}
          </div>
        </div>

        {pkgMsg && (
          <div className="mt-3 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300">
            {pkgMsg}
          </div>
        )}

        {pkgDetail && (
          <dl className="mt-4 grid grid-cols-1 gap-2 border-t border-border/70 pt-3 font-mono text-[11px] text-muted-foreground md:grid-cols-3">
            <div className="truncate">
              <dt className="text-muted-foreground">Encrypted Questions SHA-256</dt>
              <dd className="truncate text-foreground">{pkgDetail.encrypted_questions_hash}</dd>
            </div>
            <div className="truncate">
              <dt className="text-muted-foreground">Encrypted Answer Key SHA-256</dt>
              <dd className="truncate text-foreground">{pkgDetail.encrypted_answer_key_hash}</dd>
            </div>
            <div className="truncate">
              <dt className="text-muted-foreground">Package Archive SHA-256</dt>
              <dd className="truncate text-foreground">{pkgDetail.package_hash}</dd>
            </div>
          </dl>
        )}
      </section>

      {/* Breakdown Grid: Topics, Setters, Nearest Neighbors */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="gp-card p-5 lg:col-span-5">
          <h2 className="mb-3 text-sm font-semibold text-foreground">
            Topic Quota Matrix ({paper.topic_breakdown.length} Topics)
          </h2>
          <Table containerClassName="max-h-72 overflow-y-auto rounded-lg border border-border" className="text-xs">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="h-9 px-2.5 py-2">Topic</TableHead>
                <TableHead className="h-9 px-2.5 py-2 text-right">Count</TableHead>
                <TableHead className="h-9 px-2.5 py-2 text-right">E / M / H</TableHead>
                <TableHead className="h-9 px-2.5 py-2 text-right">Marks</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody className="font-mono tabular-nums">
              {paper.topic_breakdown.map((tb) => (
                <TableRow key={tb.topic_id}>
                  <TableCell className="px-2.5 py-1.5 font-sans text-foreground">
                    <span className="font-mono font-semibold">{tb.topic_code}</span> {tb.topic_name}
                  </TableCell>
                  <TableCell className="px-2.5 py-1.5 text-right font-semibold">{tb.count}</TableCell>
                  <TableCell className="px-2.5 py-1.5 text-right text-muted-foreground">
                    {tb.easy}/{tb.medium}/{tb.hard}
                  </TableCell>
                  <TableCell className="px-2.5 py-1.5 text-right">{tb.marks}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </section>

        <section className="gp-card p-5 lg:col-span-4">
          <h2 className="mb-3 text-sm font-semibold text-foreground">
            Setter Cap Audit (Max {paper.max_setter_count} / paper · {paper.distinct_setters} setters)
          </h2>
          <Table containerClassName="max-h-72 overflow-y-auto rounded-lg border border-border" className="text-xs">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="h-9 px-2.5 py-2">Setter</TableHead>
                <TableHead className="h-9 px-2.5 py-2 text-right">Items</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody className="tabular-nums">
              {paper.setter_breakdown.map((sb) => (
                <TableRow key={sb.setter_id}>
                  <TableCell className="px-2.5 py-1.5">
                    <span className="font-mono font-semibold text-foreground">{sb.setter_code}</span>{' '}
                    <span className="text-muted-foreground">{sb.setter_name}</span>
                  </TableCell>
                  <TableCell className="px-2.5 py-1.5 text-right font-mono font-semibold text-foreground">
                    {sb.count}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </section>

        <section className="gp-card p-5 lg:col-span-3">
          <h2 className="mb-3 text-sm font-semibold text-foreground">Nearest Overlap Peers</h2>
          <div className="space-y-2">
            {paper.nearest_neighbors.length === 0 ? (
              <p className="text-xs text-muted-foreground">No overlapping peer papers.</p>
            ) : (
              paper.nearest_neighbors.map((nb) => (
                <Link
                  key={nb.paper_id}
                  to={`/admin/papers/${nb.paper_id}`}
                  className="flex items-center justify-between rounded-lg border border-border px-3 py-2 text-xs hover:border-border hover:bg-accent/50"
                >
                  <div>
                    <div className="font-mono font-semibold text-foreground">{nb.centre_code}</div>
                    <div className="max-w-[140px] truncate text-[11px] text-muted-foreground">{nb.centre_name}</div>
                  </div>
                  <div className="text-right font-mono tabular-nums">
                    <div className="font-semibold text-foreground">{nb.shared_questions} Q</div>
                    <div className="text-[11px] text-muted-foreground">{nb.overlap_pct}%</div>
                  </div>
                </Link>
              ))
            )}
          </div>
        </section>
      </div>

      {/* 90-Question Ordered Audit Ledger */}
      <section className="gp-card">
        <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="text-base font-semibold text-foreground">
            Ordered Question Sequence ({filteredQuestions.length} / {paper.questions.length})
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search stem or code..."
                className="gp-input py-1 pr-2.5 pl-8 text-xs"
              />
            </div>
            <select
              value={topicFilter}
              onChange={(e) => setTopicFilter(e.target.value)}
              aria-label="Filter paper questions by topic"
              className="gp-input px-2.5 py-1 text-xs"
            >
              <option value="">All Topics</option>
              {paper.topic_breakdown.map((tb) => (
                <option key={tb.topic_code} value={tb.topic_code}>
                  {tb.topic_code}
                </option>
              ))}
            </select>
            <select
              value={diffFilter}
              onChange={(e) => setDiffFilter(e.target.value)}
              aria-label="Filter paper questions by difficulty"
              className="gp-input px-2.5 py-1 text-xs"
            >
              <option value="">All Difficulties</option>
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </select>
          </div>
        </div>

        <div className="divide-y divide-[#E4E4E7]">
          {filteredQuestions.map((item) => (
            <article key={item.question_id} className="p-4 sm:px-6">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-md bg-primary px-2 py-0.5 font-mono font-semibold text-primary-foreground tabular-nums">
                    #{String(item.position).padStart(2, '0')}
                  </span>
                  <span className="font-mono font-semibold text-foreground">{item.question_code}</span>
                  <span className="font-mono text-muted-foreground">{item.topic_code}</span>
                  <span className="font-mono text-muted-foreground">{item.setter_code}</span>
                  <DifficultyBadge difficulty={item.difficulty} />
                </div>
                <div className="font-mono text-[11px] text-muted-foreground tabular-nums">
                  {item.marks} mark · Global usage: {item.global_usage_count}
                </div>
              </div>
              <p className="mt-2 text-sm text-foreground">{item.stem}</p>
              <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {(['A', 'B', 'C', 'D'] as const).map((opt) => {
                  const text =
                    opt === 'A'
                      ? item.option_a
                      : opt === 'B'
                        ? item.option_b
                        : opt === 'C'
                          ? item.option_c
                          : item.option_d;
                  const isCorrect = showKeys && item.correct_option === opt;
                  return (
                    <div
                      key={opt}
                      className={`rounded-lg border px-3 py-1.5 text-xs ${
                        isCorrect
                          ? 'border-emerald-300 bg-emerald-500/10 font-medium text-emerald-800 dark:text-emerald-300'
                          : 'border-border bg-muted/60 text-foreground/90'
                      }`}
                    >
                      <span className="font-mono font-semibold">{opt}.</span> {text}
                    </div>
                  );
                })}
              </div>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
