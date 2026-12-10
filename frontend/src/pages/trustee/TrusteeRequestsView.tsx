import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, ExternalLink, RefreshCw, Search, ShieldCheck } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { trusteeApi } from '../../api/trusteeClient';
import type { TrusteeDisplayStatus, TrusteePortalRequest } from '../../types/trustee';

function statusTone(status: TrusteeDisplayStatus): 'pass' | 'warn' | 'fail' | 'neutral' {
  if (status === 'authorized' || status === 'quorum_reached') return 'pass';
  if (status === 'rejected' || status === 'revoked' || status === 'expired') return 'fail';
  if (status === 'awaiting_quorum' || status === 'pending') return 'warn';
  return 'neutral';
}

interface TrusteeRequestsViewProps {
  token: string;
}

export function TrusteeRequestsView({ token }: TrusteeRequestsViewProps) {
  const [requests, setRequests] = useState<TrusteePortalRequest[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await trusteeApi.listRequests(token, {
        status: statusFilter || undefined,
        search: search || undefined,
      });
      setRequests(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load release requests.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter, search, token]);

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Release Requests</h1>
          <p className="mt-1 text-sm text-slate-600">
            Inspect examination release windows, Merkle registry commitments, and trustee quorum status.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 rounded-lg border border-[#E2E8F0] bg-white p-3.5 sm:grid-cols-12">
        <div className="relative sm:col-span-8">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by Request ID, Exam ID, Merkle root, or initiator..."
            className="w-full rounded-md border border-slate-300 py-1.5 pr-3 pl-9 text-sm"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter release requests by status"
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm sm:col-span-4"
        >
          <option value="">All Statuses</option>
          <option value="pending">Pending</option>
          <option value="awaiting_quorum">Awaiting Quorum</option>
          <option value="quorum_reached">Quorum Reached</option>
          <option value="authorized">Authorized</option>
          <option value="rejected">Rejected</option>
          <option value="expired">Expired</option>
          <option value="revoked">Revoked</option>
        </select>
      </div>

      <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Release Request ID</th>
                <th className="px-4 py-3">Exam</th>
                <th className="px-4 py-3">Registry</th>
                <th className="px-4 py-3">Scope &amp; Centres</th>
                <th className="px-4 py-3">Release Window</th>
                <th className="px-4 py-3">Initiated By</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3">Quorum</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && requests.length === 0 ? (
                <tr>
                  <td colSpan={10} className="px-4 py-8 text-center text-slate-500">
                    Loading release requests...
                  </td>
                </tr>
              ) : requests.length === 0 ? (
                <tr>
                  <td colSpan={10} className="px-4 py-8 text-center text-slate-500">
                    No matching release requests found.
                  </td>
                </tr>
              ) : (
                requests.map((r) => (
                  <tr key={r.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-mono font-semibold text-slate-900">{r.request_code}</td>
                    <td className="px-4 py-3 font-mono text-slate-700">{r.exam_code}</td>
                    <td className="px-4 py-3 font-mono text-slate-700">v{r.registry_version}</td>
                    <td className="px-4 py-3 font-mono tabular-nums">
                      <div>{r.release_scope}</div>
                      <div className="text-[11px] text-slate-500">
                        {r.total_assigned_centres} centres ({r.online_centres} on / {r.offline_centres} off)
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-600">
                      <div>{new Date(r.window_start).toLocaleTimeString()}</div>
                      <div>to {new Date(r.expires_at).toLocaleString()}</div>
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-700">{r.initiated_by}</td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-500">
                      {new Date(r.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold tabular-nums">
                      {r.approval_count} / {r.quorum_required}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        label={r.display_status.replace('_', ' ').toUpperCase()}
                        tone={statusTone(r.display_status)}
                      />
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        to={`/trustee/requests/${r.id}`}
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
      </div>
    </div>
  );
}

export function TrusteeRequestDetailView({ token }: { token: string }) {
  const { requestId } = useParams<{ requestId: string }>();
  const [req, setReq] = useState<TrusteePortalRequest | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!requestId) return;
    setLoading(true);
    setError(null);
    trusteeApi
      .getRequestDetail(token, Number(requestId))
      .then(setReq)
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load request details.'))
      .finally(() => setLoading(false));
  }, [token, requestId]);

  if (loading) {
    return <div className="h-64 animate-pulse rounded-lg border border-slate-200 bg-white" />;
  }

  if (error || !req) {
    return (
      <div className="space-y-4">
        <Link to="/trustee/requests" className="inline-flex items-center gap-1.5 text-sm text-blue-700 hover:underline">
          <ArrowLeft className="h-4 w-4" />
          Back to Release Requests
        </Link>
        <div className="rounded-lg border border-red-200 bg-red-50 p-5 text-sm text-red-800">
          {error ?? 'Release request not found.'}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/trustee/requests" className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900">
            <ArrowLeft className="h-3.5 w-3.5" />
            Release Requests
          </Link>
          <h1 className="mt-1 font-mono text-2xl font-semibold text-slate-900">{req.request_code}</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge
            label={req.display_status.replace('_', ' ').toUpperCase()}
            tone={statusTone(req.display_status)}
          />
          <Link
            to={`/trustee/integrity?request_id=${req.id}`}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Verify Integrity
          </Link>
          <Link
            to={`/trustee/authorization?request_id=${req.id}`}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#192D45]"
          >
            Approve / Reject Console
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-7 space-y-4">
          <h2 className="border-b border-slate-100 pb-2.5 text-base font-semibold text-slate-900">
            Release Metadata &amp; Cryptographic Commitment
          </h2>
          <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
            <div>
              <dt className="text-slate-500">Examination</dt>
              <dd className="mt-0.5 font-mono font-semibold text-slate-900">
                {req.exam_code} — {req.exam_title}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Paper Blueprint</dt>
              <dd className="mt-0.5 font-mono text-slate-800">
                {req.exam_total_questions} questions · {req.exam_total_marks} marks
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Release Scope</dt>
              <dd className="mt-0.5 font-mono font-semibold text-slate-900">{req.release_scope}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Initiating Administrator</dt>
              <dd className="mt-0.5 font-mono text-slate-800">{req.initiated_by}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Request Created</dt>
              <dd className="mt-0.5 font-mono text-slate-800">{new Date(req.created_at).toLocaleString()}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Release Window</dt>
              <dd className="mt-0.5 font-mono text-slate-800">
                {new Date(req.window_start).toLocaleTimeString()} → {new Date(req.expires_at).toLocaleString()}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Merkle Registry</dt>
              <dd className="mt-0.5 font-mono font-semibold text-slate-900">
                {req.registry_code} (v{req.registry_version})
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Signed Root Status</dt>
              <dd className="mt-0.5">
                <StatusBadge
                  label={req.commitment_status.toUpperCase()}
                  tone={req.commitment_status === 'verified' ? 'pass' : 'fail'}
                />
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-slate-500">Committed Merkle Root (SHA-256)</dt>
              <dd className="mt-1 break-all rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-[11px] text-slate-900">
                {req.merkle_root}
              </dd>
            </div>
          </dl>
        </section>

        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-5 space-y-4">
          <h2 className="border-b border-slate-100 pb-2.5 text-base font-semibold text-slate-900">
            Assigned Centres &amp; Package Custody
          </h2>
          <div className="space-y-3 text-xs">
            <div className="flex items-center justify-between rounded border border-slate-200 p-3">
              <span className="text-slate-600">Total Assigned Centres</span>
              <span className="font-mono text-base font-semibold text-slate-900 tabular-nums">
                {req.total_assigned_centres}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded border border-slate-200 p-3">
                <div className="text-slate-500">Online Centres</div>
                <div className="mt-1 font-mono text-lg font-semibold text-slate-900 tabular-nums">
                  {req.online_centres}
                </div>
              </div>
              <div className="rounded border border-slate-200 p-3">
                <div className="text-slate-500">Offline Centres</div>
                <div className="mt-1 font-mono text-lg font-semibold text-slate-900 tabular-nums">
                  {req.offline_centres}
                </div>
              </div>
            </div>
            <div className="rounded border border-slate-200 bg-slate-50 p-3 font-mono text-[11px] text-slate-700 space-y-1">
              <div>Encrypted Packages: {req.package_summary.verified ?? 0} verified / {req.package_summary.total ?? 0} total</div>
              <div>Failed Integrity Packages: {req.package_summary.failed ?? 0}</div>
              <div className="text-slate-500">Plaintext questions, answer keys &amp; master secrets excluded by EXAM_TRUSTEE policy.</div>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
