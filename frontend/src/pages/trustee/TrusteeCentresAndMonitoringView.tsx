import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Search, Server, ShieldCheck } from 'lucide-react';
import { trusteeApi } from '../../api/trusteeClient';
import { StatusBadge } from '../../components/StatusBadge';
import type {
  TrusteeCentreReadinessResponse,
  TrusteeMonitoring,
  TrusteePortalRequest,
} from '../../types/trustee';

interface TrusteeCentresViewProps {
  token: string;
  requests: TrusteePortalRequest[];
  selectedRequestId: number | null;
}

export function TrusteeCentresView({
  token,
  requests,
  selectedRequestId,
}: TrusteeCentresViewProps) {
  const activeReq =
    requests.find((r) => r.id === selectedRequestId) ?? requests[0] ?? null;

  const [modeFilter, setModeFilter] = useState<string>('all');
  const [readinessFilter, setReadinessFilter] = useState<string>('all');
  const [search, setSearch] = useState<string>('');
  const [page, setPage] = useState<number>(1);
  const [data, setData] = useState<TrusteeCentreReadinessResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadCentres = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await trusteeApi.listCentres(token, {
        registry_id: activeReq?.registry_id,
        connectivity_mode: modeFilter === 'all' ? undefined : modeFilter,
        readiness: readinessFilter === 'all' ? undefined : readinessFilter,
        search: search.trim() || undefined,
        page,
        page_size: 25,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load centre readiness.');
    } finally {
      setLoading(false);
    }
  }, [token, activeReq?.registry_id, modeFilter, readinessFilter, search, page]);

  useEffect(() => {
    void loadCentres();
  }, [loadCentres]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Centre Readiness Inspection
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Read-only cryptographic readiness of assigned examination centres. Trustees inspect verification state and cannot alter assignments or manually unlock centres.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadCentres()}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Readiness
        </button>
      </div>

      {/* Summary Bar */}
      {data && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-6">
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] font-medium text-slate-500">Assigned Centres</div>
            <div className="mt-1 font-mono text-xl font-semibold text-slate-900 tabular-nums">
              {data.summary.total}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] font-medium text-slate-500">Online Mode</div>
            <div className="mt-1 font-mono text-xl font-semibold text-slate-900 tabular-nums">
              {data.summary.online}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] font-medium text-slate-500">Offline Mode</div>
            <div className="mt-1 font-mono text-xl font-semibold text-slate-900 tabular-nums">
              {data.summary.offline}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] font-medium text-slate-500">Ready</div>
            <div className="mt-1 font-mono text-xl font-semibold text-emerald-700 tabular-nums">
              {data.summary.ready}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] font-medium text-slate-500">Not Ready</div>
            <div className="mt-1 font-mono text-xl font-semibold text-amber-700 tabular-nums">
              {data.summary.not_ready}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] font-medium text-slate-500">Verify Failed</div>
            <div className="mt-1 font-mono text-xl font-semibold text-red-700 tabular-nums">
              {data.summary.verification_failed}
            </div>
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4">
        <div className="flex flex-wrap items-center gap-2">
          {[
            { id: 'all', label: 'All Centres', mode: 'all', ready: 'all' },
            { id: 'online', label: 'Online', mode: 'online', ready: 'all' },
            { id: 'offline', label: 'Offline', mode: 'offline', ready: 'all' },
            { id: 'ready', label: 'Ready', mode: 'all', ready: 'ready' },
            { id: 'not_ready', label: 'Not Ready', mode: 'all', ready: 'not_ready' },
            { id: 'failed', label: 'Verification Failed', mode: 'all', ready: 'verification_failed' },
          ].map((btn) => {
            const active = modeFilter === btn.mode && readinessFilter === btn.ready;
            return (
              <button
                key={btn.id}
                type="button"
                onClick={() => {
                  setModeFilter(btn.mode);
                  setReadinessFilter(btn.ready);
                  setPage(1);
                }}
                className={`rounded-md px-3 py-1.5 text-xs font-medium cursor-pointer ${
                  active
                    ? 'bg-[#0D1B2A] text-white'
                    : 'border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
                }`}
              >
                {btn.label}
              </button>
            );
          })}
        </div>

        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search centre, city, paper..."
            aria-label="Search centres"
            className="w-60 rounded-md border border-slate-300 py-1.5 pl-8 pr-3 text-xs text-slate-800 focus:border-[#0D1B2A] focus:outline-none"
          />
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
          {error}
        </div>
      )}

      {/* Centres Table */}
      <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Centre ID</th>
                <th className="px-4 py-3">Mode</th>
                <th className="px-4 py-3">Assigned Paper</th>
                <th className="px-4 py-3">Package Hash Verification</th>
                <th className="px-4 py-3">Pre-Staging & Vault</th>
                <th className="px-4 py-3">Last Sync</th>
                <th className="px-4 py-3">Release Eligibility</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && !data ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                    Loading assigned centres...
                  </td>
                </tr>
              ) : !data || data.items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                    No centres match the selected filter.
                  </td>
                </tr>
              ) : (
                data.items.map((row) => (
                  <tr key={row.centre_id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <div className="font-mono font-semibold text-slate-900">{row.centre_code}</div>
                      <div className="text-[11px] text-slate-500">
                        {row.city}, {row.region}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        label={row.connectivity_mode.toUpperCase()}
                        tone={row.connectivity_mode === 'offline' ? 'warn' : 'neutral'}
                      />
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-800">
                      <div>{row.assigned_paper_code}</div>
                      <div className="text-[11px] text-slate-500">{row.package_code}</div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <StatusBadge
                          label={row.package_verification_status.toUpperCase()}
                          tone={
                            row.package_verification_status === 'verified'
                              ? 'pass'
                              : row.package_verification_status === 'failed'
                                ? 'fail'
                                : 'warn'
                          }
                        />
                        <span className="font-mono text-[11px] text-slate-500">
                          {row.package_sha256_prefix}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-mono text-[11px] text-slate-700">
                        {row.connectivity_mode === 'offline'
                          ? row.offline_vault_status === 'ready'
                            ? 'Vault Pre-Staged'
                            : 'Vault Pending'
                          : row.envelope_ready
                            ? 'Key Envelope Ready'
                            : 'Envelope Pending'}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-500">
                      {row.last_sync_at ? new Date(row.last_sync_at).toLocaleString() : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        label={
                          row.release_eligible === 'ready'
                            ? 'READY'
                            : row.release_eligible === 'verification_failed'
                              ? 'FAILED'
                              : 'NOT READY'
                        }
                        tone={
                          row.release_eligible === 'ready'
                            ? 'pass'
                            : row.release_eligible === 'verification_failed'
                              ? 'fail'
                              : 'warn'
                        }
                      />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {data && data.total_pages > 1 && (
          <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
            <span className="font-mono">
              Page {data.page} of {data.total_pages} ({data.total} total)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="rounded border border-slate-300 bg-white px-2.5 py-1 hover:bg-slate-100 disabled:opacity-45 cursor-pointer"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= data.total_pages}
                onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                className="rounded border border-slate-300 bg-white px-2.5 py-1 hover:bg-slate-100 disabled:opacity-45 cursor-pointer"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

interface TrusteeMonitoringViewProps {
  token: string;
  requests: TrusteePortalRequest[];
  selectedRequestId: number | null;
  onSelectRequest: (requestId: number) => void;
}

export function TrusteeMonitoringView({
  token,
  requests,
  selectedRequestId,
  onSelectRequest,
}: TrusteeMonitoringViewProps) {
  const activeId = selectedRequestId ?? requests[0]?.id ?? null;
  const [monitoring, setMonitoring] = useState<TrusteeMonitoring | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadMonitoring = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await trusteeApi.getMonitoring(token, activeId ?? undefined);
      setMonitoring(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load release monitoring.');
    } finally {
      setLoading(false);
    }
  }, [token, activeId]);

  useEffect(() => {
    void loadMonitoring();
  }, [loadMonitoring]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Release Telemetry & Unlock Monitoring
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Live read-only view of quorum authorization, binary release token issuance, online/offline centre unlocks, and blocked attempts.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {requests.length > 0 && (
            <select
              value={activeId ?? ''}
              onChange={(e) => onSelectRequest(Number(e.target.value))}
              aria-label="Filter monitoring by release request"
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs text-slate-800 focus:border-[#0D1B2A] focus:outline-none"
            >
              {requests.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.request_code}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            onClick={() => void loadMonitoring()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
          {error}
        </div>
      )}

      {loading && !monitoring ? (
        <div className="h-40 animate-pulse rounded-lg border border-slate-200 bg-white" />
      ) : monitoring ? (
        <>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">Quorum Progress</div>
              <div className="mt-1 font-mono text-xl font-semibold text-slate-900 tabular-nums">
                {monitoring.summary.approvals} / {monitoring.summary.quorum_required}
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">Binary Tokens Issued</div>
              <div className="mt-1 font-mono text-xl font-semibold text-slate-900 tabular-nums">
                {monitoring.summary.tokens_issued}
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">Online Unlocks</div>
              <div className="mt-1 font-mono text-xl font-semibold text-emerald-700 tabular-nums">
                {monitoring.summary.online_unlocks}
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">Offline Unlocks</div>
              <div className="mt-1 font-mono text-xl font-semibold text-emerald-700 tabular-nums">
                {monitoring.summary.offline_unlocks}
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">Failed Attempts</div>
              <div className="mt-1 font-mono text-xl font-semibold text-red-700 tabular-nums">
                {monitoring.summary.failed_attempts}
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">Expired Windows</div>
              <div className="mt-1 font-mono text-xl font-semibold text-amber-700 tabular-nums">
                {monitoring.summary.expired_windows}
              </div>
            </div>
          </div>

          {monitoring.active_request && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 text-xs">
              <div className="flex items-center gap-2">
                <Server className="h-4 w-4 text-slate-600" />
                <span className="font-mono font-semibold text-slate-900">
                  {monitoring.active_request.request_code}
                </span>
                <span className="text-slate-500">
                  · Authorization Status:{' '}
                  <strong className="uppercase text-slate-900">
                    {monitoring.active_request.display_status.replace('_', ' ')}
                  </strong>
                </span>
              </div>
              <div className="flex items-center gap-2 font-mono text-slate-600">
                <ShieldCheck className="h-4 w-4 text-emerald-700" />
                Certificate:{' '}
                {monitoring.active_request.certificate
                  ? `${monitoring.active_request.certificate.certificate_code} (Ed25519 Verified)`
                  : 'Pending 3-of-5 Quorum'}
              </div>
            </div>
          )}

          <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
            <div className="border-b border-slate-200 bg-slate-50 px-4 py-3 text-xs font-semibold text-slate-700">
              Recent Release & Unlock Events ({monitoring.events.length})
            </div>
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-2.5">Event ID</th>
                    <th className="px-4 py-2.5">Actor</th>
                    <th className="px-4 py-2.5">Event Type</th>
                    <th className="px-4 py-2.5">Mode</th>
                    <th className="px-4 py-2.5">Verification</th>
                    <th className="px-4 py-2.5">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {monitoring.events.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                        No centre release or token verification events recorded yet.
                      </td>
                    </tr>
                  ) : (
                    monitoring.events.map((ev) => (
                      <tr key={`${ev.source}-${ev.id}`} className="hover:bg-slate-50/60">
                        <td className="px-4 py-2.5 font-mono text-slate-800">{ev.event_id}</td>
                        <td className="px-4 py-2.5 font-mono text-slate-700">{ev.actor}</td>
                        <td className="px-4 py-2.5 font-mono font-medium text-slate-900">
                          {ev.event_type}
                        </td>
                        <td className="px-4 py-2.5 font-mono uppercase text-slate-600">{ev.mode}</td>
                        <td className="px-4 py-2.5">
                          <StatusBadge
                            label={ev.verification_status.toUpperCase()}
                            tone={ev.verification_status === 'verified' ? 'pass' : 'fail'}
                          />
                        </td>
                        <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                          {new Date(ev.timestamp).toLocaleString()}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
