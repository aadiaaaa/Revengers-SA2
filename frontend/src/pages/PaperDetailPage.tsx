import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Eye, EyeOff, Lock, Search, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import { DifficultyBadge, StatusBadge } from '../components/StatusBadge';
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
        <div className="h-8 w-64 animate-pulse rounded bg-slate-200" />
        <div className="h-44 animate-pulse rounded-lg border border-slate-200 bg-white" />
        <div className="h-96 animate-pulse rounded-lg border border-slate-200 bg-white" />
      </div>
    );
  }

  if (error || !paper) {
    return (
      <div className="space-y-4">
        <Link to="/admin/papers" className="inline-flex items-center gap-1.5 text-sm text-blue-700 hover:underline">
          <ArrowLeft className="h-4 w-4" />
          Back to Centre Papers
        </Link>
        <div className="rounded-lg border border-red-200 bg-red-50 p-6 text-sm text-red-800">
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
          to={`/papers?job_id=${paper.job_id}`}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Centre Paper Explorer
        </Link>
        <button
          type="button"
          onClick={() => setShowKeys((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          {showKeys ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
          {showKeys ? 'Hide Answer Keys' : 'Reveal Answer Keys'}
        </button>
      </div>

      {/* Paper Identity & Custody Header */}
      <section className="rounded-lg border border-[#E2E8F0] bg-white p-6">
        <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="font-mono text-xs font-semibold text-blue-800">{paper.centre_code}</span>
              <span className="text-slate-300">·</span>
              <span className="text-xs text-slate-600">
                {paper.centre_city}, {paper.centre_region}
              </span>
              <StatusBadge label={paper.is_valid ? 'All Constraints Verified' : 'Validation Error'} tone={paper.is_valid ? 'pass' : 'fail'} />
            </div>
            <h1 className="mt-1.5 text-xl font-semibold text-slate-900">{paper.centre_name}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 font-mono text-xs text-slate-600">
              <span>Paper Code: <strong className="text-slate-900">{paper.paper_code}</strong></span>
              <span>SHA-256 Set Hash: <strong className="text-slate-900">{paper.question_set_hash}</strong></span>
            </div>
          </div>

          <dl className="grid grid-cols-3 gap-4 rounded-md border border-slate-200 bg-slate-50 px-4 py-3 text-center font-mono tabular-nums">
            <div>
              <dt className="text-[11px] text-slate-500">Questions</dt>
              <dd className="text-lg font-semibold text-slate-900">{paper.total_questions}</dd>
            </div>
            <div>
              <dt className="text-[11px] text-slate-500">Total Marks</dt>
              <dd className="text-lg font-semibold text-slate-900">{paper.total_marks}</dd>
            </div>
            <div>
              <dt className="text-[11px] text-slate-500">Max Overlap</dt>
              <dd className="text-lg font-semibold text-slate-900">{paper.max_overlap_with_other}</dd>
            </div>
          </dl>
        </div>

        {/* Hard Constraint Checks */}
        {checks.length > 0 && (
          <div className="mt-5 grid grid-cols-2 gap-2 border-t border-slate-100 pt-4 sm:grid-cols-3 lg:grid-cols-6">
            {checks.map(([key, passed]) => (
              <div
                key={key}
                className={`flex items-center gap-1.5 rounded border px-2.5 py-1.5 text-[11px] font-medium ${
                  passed
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                    : 'border-red-200 bg-red-50 text-red-900'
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
      <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Lock className="h-4 w-4 text-slate-700" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-slate-900">
                Cryptographic Package Protection
              </h2>
              {pkgDetail ? (
                <>
                  <StatusBadge label="Encrypted" tone="pass" />
                  <StatusBadge
                    label={
                      pkgDetail.signature_status === 'verified'
                        ? 'Signature Verified'
                        : 'Verification Failed'
                    }
                    tone={pkgDetail.signature_status === 'verified' ? 'pass' : 'fail'}
                  />
                  <StatusBadge
                    label={
                      pkgDetail.integrity_status === 'verified'
                        ? 'Integrity Verified'
                        : 'Verification Failed'
                    }
                    tone={pkgDetail.integrity_status === 'verified' ? 'pass' : 'fail'}
                  />
                  <StatusBadge label="Locked — Awaiting Authorized Release" tone="warn" />
                </>
              ) : (
                <StatusBadge label={pkgRow ? 'Not Generated' : 'Checking...'} tone="neutral" />
              )}
            </div>
            {pkgDetail ? (
              <p className="mt-1.5 font-mono text-xs text-slate-600">
                {pkgDetail.package_code} · v{pkgDetail.package_version} · {pkgDetail.algorithm} /{' '}
                {pkgDetail.kdf_algorithm} · Signed by {pkgDetail.signing_key_id} · Created{' '}
                {new Date(pkgDetail.created_at).toLocaleString()}
              </p>
            ) : (
              <p className="mt-1 text-xs text-slate-500">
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
                className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-50 cursor-pointer"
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
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {pkgBusy ? 'Verifying...' : 'Verify Package Integrity'}
                </button>
                <Link
                  to={`/packages?job_id=${paper.job_id}`}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  View in Vault
                </Link>
              </>
            )}
          </div>
        </div>

        {pkgMsg && (
          <div className="mt-3 rounded border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
            {pkgMsg}
          </div>
        )}

        {pkgDetail && (
          <dl className="mt-4 grid grid-cols-1 gap-2 border-t border-slate-100 pt-3 font-mono text-[11px] text-slate-600 md:grid-cols-3">
            <div className="truncate">
              <dt className="text-slate-400">Encrypted Questions SHA-256</dt>
              <dd className="truncate text-slate-800">{pkgDetail.encrypted_questions_hash}</dd>
            </div>
            <div className="truncate">
              <dt className="text-slate-400">Encrypted Answer Key SHA-256</dt>
              <dd className="truncate text-slate-800">{pkgDetail.encrypted_answer_key_hash}</dd>
            </div>
            <div className="truncate">
              <dt className="text-slate-400">Package Archive SHA-256</dt>
              <dd className="truncate text-slate-800">{pkgDetail.package_hash}</dd>
            </div>
          </dl>
        )}
      </section>

      {/* Breakdown Grid: Topics, Setters, Nearest Neighbors */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-5">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">
            Topic Quota Matrix ({paper.topic_breakdown.length} Topics)
          </h2>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-2.5 py-2 text-left">Topic</th>
                  <th className="px-2.5 py-2 text-right">Count</th>
                  <th className="px-2.5 py-2 text-right">E / M / H</th>
                  <th className="px-2.5 py-2 text-right">Marks</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                {paper.topic_breakdown.map((tb) => (
                  <tr key={tb.topic_id}>
                    <td className="px-2.5 py-1.5 font-sans text-slate-800">
                      <span className="font-mono font-semibold">{tb.topic_code}</span> {tb.topic_name}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-semibold">{tb.count}</td>
                    <td className="px-2.5 py-1.5 text-right text-slate-600">
                      {tb.easy}/{tb.medium}/{tb.hard}
                    </td>
                    <td className="px-2.5 py-1.5 text-right">{tb.marks}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-4">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">
            Setter Cap Audit (Max {paper.max_setter_count} / paper · {paper.distinct_setters} setters)
          </h2>
          <div className="max-h-72 overflow-y-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-2.5 py-2 text-left">Setter</th>
                  <th className="px-2.5 py-2 text-right">Items</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {paper.setter_breakdown.map((sb) => (
                  <tr key={sb.setter_id}>
                    <td className="px-2.5 py-1.5">
                      <span className="font-mono font-semibold text-slate-800">{sb.setter_code}</span>{' '}
                      <span className="text-slate-600">{sb.setter_name}</span>
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono font-semibold text-slate-900">
                      {sb.count}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-3">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Nearest Overlap Peers</h2>
          <div className="space-y-2">
            {paper.nearest_neighbors.length === 0 ? (
              <p className="text-xs text-slate-500">No overlapping peer papers.</p>
            ) : (
              paper.nearest_neighbors.map((nb) => (
                <Link
                  key={nb.paper_id}
                  to={`/papers/${nb.paper_id}`}
                  className="flex items-center justify-between rounded border border-slate-200 px-3 py-2 text-xs hover:border-blue-300 hover:bg-blue-50/40"
                >
                  <div>
                    <div className="font-mono font-semibold text-slate-900">{nb.centre_code}</div>
                    <div className="max-w-[140px] truncate text-[11px] text-slate-500">{nb.centre_name}</div>
                  </div>
                  <div className="text-right font-mono tabular-nums">
                    <div className="font-semibold text-slate-900">{nb.shared_questions} Q</div>
                    <div className="text-[11px] text-slate-500">{nb.overlap_pct}%</div>
                  </div>
                </Link>
              ))
            )}
          </div>
        </section>
      </div>

      {/* 90-Question Ordered Audit Ledger */}
      <section className="rounded-lg border border-[#E2E8F0] bg-white">
        <div className="flex flex-col gap-3 border-b border-slate-200 p-4 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="text-base font-semibold text-slate-900">
            Ordered Question Sequence ({filteredQuestions.length} / {paper.questions.length})
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search stem or code..."
                className="rounded-md border border-slate-300 py-1 pr-2.5 pl-8 text-xs"
              />
            </div>
            <select
              value={topicFilter}
              onChange={(e) => setTopicFilter(e.target.value)}
              aria-label="Filter paper questions by topic"
              className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs"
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
              className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs"
            >
              <option value="">All Difficulties</option>
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </select>
          </div>
        </div>

        <div className="divide-y divide-slate-200">
          {filteredQuestions.map((item) => (
            <article key={item.question_id} className="p-4 sm:px-6">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-slate-900 px-2 py-0.5 font-mono font-semibold text-white tabular-nums">
                    #{String(item.position).padStart(2, '0')}
                  </span>
                  <span className="font-mono font-semibold text-slate-900">{item.question_code}</span>
                  <span className="font-mono text-slate-500">{item.topic_code}</span>
                  <span className="font-mono text-slate-500">{item.setter_code}</span>
                  <DifficultyBadge difficulty={item.difficulty} />
                </div>
                <div className="font-mono text-[11px] text-slate-500 tabular-nums">
                  {item.marks} mark · Global usage: {item.global_usage_count}
                </div>
              </div>
              <p className="mt-2 text-sm text-slate-900">{item.stem}</p>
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
                      className={`rounded border px-3 py-1.5 text-xs ${
                        isCorrect
                          ? 'border-emerald-300 bg-emerald-50 font-medium text-emerald-950'
                          : 'border-slate-200 bg-slate-50/50 text-slate-700'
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
