import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Search, Server, ShieldCheck } from 'lucide-react';
import { trusteeApi } from '../../api/trusteeClient';
import { StatusBadge } from '@/components/ui/status-badge';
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
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between border-b border-border pb-4">
        <div>
          <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-[var(--chart-2)]">
            Centre Verification Posture
          </p>
          <h1 className="mt-1 text-xl font-semibold tracking-tight text-foreground">
            Centre Readiness Inspection
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Read-only cryptographic readiness of assigned examination centres. Trustees inspect verification state and cannot alter assignments or manually unlock centres.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadCentres()}
          className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Readiness
        </button>
      </div>

      {/* Summary Bar */}
      {data && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-6">
          <div className="gp-card p-3.5">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Assigned Centres</div>
            <div className="mt-1 font-mono text-xl font-semibold text-foreground tabular-nums">
              {data.summary.total}
            </div>
          </div>
          <div className="gp-card p-3.5">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Online Mode</div>
            <div className="mt-1 font-mono text-xl font-semibold text-foreground tabular-nums">
              {data.summary.online}
            </div>
          </div>
          <div className="gp-card p-3.5">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Offline Mode</div>
            <div className="mt-1 font-mono text-xl font-semibold text-foreground tabular-nums">
              {data.summary.offline}
            </div>
          </div>
          <div className="gp-card p-3.5">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Ready</div>
            <div className="mt-1 font-mono text-xl font-semibold text-emerald-700 dark:text-emerald-400 tabular-nums">
              {data.summary.ready}
            </div>
          </div>
          <div className="gp-card p-3.5">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Not Ready</div>
            <div className="mt-1 font-mono text-xl font-semibold text-amber-700 dark:text-amber-400 tabular-nums">
              {data.summary.not_ready}
            </div>
          </div>
          <div className="gp-card p-3.5">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Verify Failed</div>
            <div className="mt-1 font-mono text-xl font-semibold text-destructive tabular-nums">
              {data.summary.verification_failed}
            </div>
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="gp-card flex flex-wrap items-center justify-between gap-3 p-4">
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
                className={`rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer transition-colors ${
                  active
                    ? 'bg-primary text-primary-foreground'
                    : 'border border-border bg-muted/60 text-muted-foreground hover:bg-muted'
                }`}
              >
                {btn.label}
              </button>
            );
          })}
        </div>

        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search centre, city, paper..."
            aria-label="Search centres"
            className="gp-input w-60 py-1.5 pl-8 pr-3 text-xs"
          />
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {error}
        </div>
      )}

      {/* Centres Table */}
      <div className="gp-card overflow-hidden">
        <Table containerClassName="max-h-[560px] overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Centre ID</TableHead>
              <TableHead>Mode</TableHead>
              <TableHead>Assigned Paper</TableHead>
              <TableHead>Package Hash Verification</TableHead>
              <TableHead>Pre-Staging &amp; Vault</TableHead>
              <TableHead>Last Sync</TableHead>
              <TableHead>Release Eligibility</TableHead>
              <TableHead className="text-right">Inspection</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading && !data ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-8 text-center text-muted-foreground">
                  Loading assigned centres...
                </TableCell>
              </TableRow>
            ) : !data || data.items.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-8 text-center text-muted-foreground">
                  No centres match the selected filter.
                </TableCell>
              </TableRow>
            ) : (
              data.items.map((row) => (
                <TableRow key={row.centre_id}>
                  <TableCell>
                    <div className="font-mono font-semibold text-foreground">{row.centre_code}</div>
                    <div className="text-[11px] text-muted-foreground">
                      {row.city}, {row.region}
                    </div>
                  </TableCell>
                  <TableCell>
                    <StatusBadge
                      size="sm"
                      status={row.connectivity_mode === 'offline' ? 'pending' : 'success'}
                      label={row.connectivity_mode.toUpperCase()}
                    />
                  </TableCell>
                  <TableCell className="font-mono text-foreground">
                    <div>{row.assigned_paper_code}</div>
                    <div className="text-[11px] text-muted-foreground">{row.package_code}</div>
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <StatusBadge
                        size="sm"
                        status={
                          row.package_verification_status === 'verified'
                            ? 'success'
                            : row.package_verification_status === 'failed'
                              ? 'failed'
                              : 'pending'
                        }
                        label={row.package_verification_status.toUpperCase()}
                      />
                      <span className="font-mono text-[11px] text-muted-foreground">
                        {row.package_sha256_prefix}
                      </span>
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="font-mono text-[11px] text-foreground/90">
                      {row.connectivity_mode === 'offline'
                        ? row.offline_vault_status === 'ready'
                          ? 'Vault Pre-Staged'
                          : 'Vault Pending'
                        : row.envelope_ready
                          ? 'Key Envelope Ready'
                          : 'Envelope Pending'}
                    </div>
                  </TableCell>
                  <TableCell className="font-mono text-[11px] text-muted-foreground">
                    {row.last_sync_at ? new Date(row.last_sync_at).toLocaleString() : '—'}
                  </TableCell>
                  <TableCell>
                    <StatusBadge
                      size="sm"
                      status={
                        row.release_eligible === 'ready'
                          ? 'success'
                          : row.release_eligible === 'verification_failed'
                            ? 'failed'
                            : 'pending'
                      }
                      label={
                        row.release_eligible === 'ready'
                          ? 'READY'
                          : row.release_eligible === 'verification_failed'
                            ? 'FAILED'
                            : 'NOT READY'
                      }
                    />
                  </TableCell>
                  <TableCell className="text-right">
                    <Dialog>
                      <DialogTrigger asChild>
                        <Button size="sm" variant="outline">
                          View Details
                        </Button>
                      </DialogTrigger>
                      <DialogContent className="max-w-md">
                        <DialogHeader>
                          <DialogTitle>Centre Readiness · {row.centre_code}</DialogTitle>
                          <DialogDescription>
                            {row.city}, {row.region} · Mode: {row.connectivity_mode.toUpperCase()}
                          </DialogDescription>
                        </DialogHeader>
                        <div className="grid grid-cols-2 gap-3 text-xs">
                          <div className="rounded-lg border border-border p-3">
                            <div className="text-muted-foreground">Assigned Paper</div>
                            <div className="mt-1 font-mono font-semibold text-foreground">
                              {row.assigned_paper_code}
                            </div>
                          </div>
                          <div className="rounded-lg border border-border p-3">
                            <div className="text-muted-foreground">Encrypted Package</div>
                            <div className="mt-1 font-mono text-foreground">{row.package_code}</div>
                          </div>
                          <div className="col-span-2 rounded-lg border border-border bg-muted/60 p-3 font-mono text-[11px]">
                            <div className="text-muted-foreground">Package SHA-256 Prefix</div>
                            <div className="mt-1 text-foreground">{row.package_sha256_prefix}</div>
                          </div>
                        </div>
                      </DialogContent>
                    </Dialog>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
          {data && data.total_pages > 1 && (
            <TableFooter>
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={8} className="px-4 py-3 text-xs font-normal text-muted-foreground">
                  <div className="flex items-center justify-between">
                    <span className="font-mono">
                      Page {data.page} of {data.total_pages} ({data.total} total)
                    </span>
                    <div className="flex items-center gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={page <= 1}
                        onClick={() => setPage((p) => Math.max(1, p - 1))}
                      >
                        Previous
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={page >= data.total_pages}
                        onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                      >
                        Next
                      </Button>
                    </div>
                  </div>
                </TableCell>
              </TableRow>
            </TableFooter>
          )}
        </Table>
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
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between border-b border-border pb-4">
        <div>
          <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-[var(--chart-2)]">
            Live Telemetry Stream
          </p>
          <h1 className="mt-1 text-xl font-semibold tracking-tight text-foreground">
            Release Telemetry &amp; Unlock Monitoring
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Live read-only view of quorum authorization, binary release token issuance, online/offline centre unlocks, and blocked attempts.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {requests.length > 0 && (
            <select
              value={activeId ?? ''}
              onChange={(e) => onSelectRequest(Number(e.target.value))}
              aria-label="Filter monitoring by release request"
              className="gp-input px-3 py-1.5 font-mono text-xs"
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
            className="gp-btn-secondary px-3 py-1.5 text-xs cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {error}
        </div>
      )}

      {loading && !monitoring ? (
        <div className="h-40 animate-pulse rounded-xl border border-border bg-card" />
      ) : monitoring ? (
        <>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Quorum Progress</div>
              <div className="mt-1 font-mono text-xl font-semibold text-[var(--chart-2)] tabular-nums">
                {monitoring.summary.approvals} / {monitoring.summary.quorum_required}
              </div>
            </div>
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Binary Tokens Issued</div>
              <div className="mt-1 font-mono text-xl font-semibold text-foreground tabular-nums">
                {monitoring.summary.tokens_issued}
              </div>
            </div>
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Online Unlocks</div>
              <div className="mt-1 font-mono text-xl font-semibold text-emerald-700 dark:text-emerald-400 tabular-nums">
                {monitoring.summary.online_unlocks}
              </div>
            </div>
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Offline Unlocks</div>
              <div className="mt-1 font-mono text-xl font-semibold text-emerald-700 dark:text-emerald-400 tabular-nums">
                {monitoring.summary.offline_unlocks}
              </div>
            </div>
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Failed Attempts</div>
              <div className="mt-1 font-mono text-xl font-semibold text-destructive tabular-nums">
                {monitoring.summary.failed_attempts}
              </div>
            </div>
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Expired Windows</div>
              <div className="mt-1 font-mono text-xl font-semibold text-amber-700 dark:text-amber-400 tabular-nums">
                {monitoring.summary.expired_windows}
              </div>
            </div>
          </div>

          {monitoring.active_request && (
            <div className="gp-card flex flex-wrap items-center justify-between gap-3 p-4 text-xs">
              <div className="flex items-center gap-2">
                <Server className="h-4 w-4 text-[var(--chart-2)]" />
                <span className="font-mono font-semibold text-foreground">
                  {monitoring.active_request.request_code}
                </span>
                <span className="text-muted-foreground">
                  · Authorization Status:{' '}
                  <strong className="uppercase text-foreground">
                    {monitoring.active_request.display_status.replace('_', ' ')}
                  </strong>
                </span>
              </div>
              <div className="flex items-center gap-2 font-mono text-muted-foreground">
                <ShieldCheck className="h-4 w-4 text-emerald-700 dark:text-emerald-400" />
                Certificate:{' '}
                {monitoring.active_request.certificate
                  ? `${monitoring.active_request.certificate.certificate_code} (Ed25519 Verified)`
                  : 'Pending 3-of-5 Quorum'}
              </div>
            </div>
          )}

          <div className="gp-card overflow-hidden">
            <div className="border-b border-border bg-muted/60 px-4 py-3 text-xs font-semibold text-foreground">
              Recent Release &amp; Unlock Events ({monitoring.events.length})
            </div>
            <Table containerClassName="max-h-96 overflow-y-auto" className="text-xs">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Event ID</TableHead>
                  <TableHead>Actor</TableHead>
                  <TableHead>Event Type</TableHead>
                  <TableHead>Mode</TableHead>
                  <TableHead>Verification</TableHead>
                  <TableHead>Timestamp</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {monitoring.events.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="px-4 py-8 text-center text-muted-foreground">
                      No centre release or token verification events recorded yet.
                    </TableCell>
                  </TableRow>
                ) : (
                  monitoring.events.map((ev) => (
                    <TableRow key={`${ev.source}-${ev.id}`}>
                      <TableCell className="font-mono text-foreground/90">{ev.event_id}</TableCell>
                      <TableCell className="font-mono text-muted-foreground">{ev.actor}</TableCell>
                      <TableCell className="font-mono font-medium text-foreground">
                        {ev.event_type}
                      </TableCell>
                      <TableCell className="font-mono uppercase text-muted-foreground">{ev.mode}</TableCell>
                      <TableCell>
                        <StatusBadge
                          size="sm"
                          status={ev.verification_status === 'verified' ? 'success' : 'failed'}
                          label={ev.verification_status.toUpperCase()}
                        />
                      </TableCell>
                      <TableCell className="font-mono text-[11px] text-muted-foreground">
                        {new Date(ev.timestamp).toLocaleString()}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        </>
      ) : null}
    </div>
  );
}
