import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, ExternalLink, RefreshCw, Search, ShieldCheck } from 'lucide-react';
import { StatusBadge, type StatusVariant } from '@/components/ui/status-badge';
import { trusteeApi } from '../../api/trusteeClient';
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
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { TrusteeDisplayStatus, TrusteePortalRequest } from '../../types/trustee';

function statusVariant(status: TrusteeDisplayStatus): StatusVariant {
  if (status === 'authorized' || status === 'quorum_reached') return 'success';
  if (status === 'awaiting_quorum') return 'in_progress';
  if (status === 'expired') return 'expired';
  if (status === 'rejected' || status === 'revoked') return 'failed';
  if (status === 'pending') return 'pending';
  return 'expired';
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
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between border-b border-border pb-4">
        <div>
          <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-[var(--chart-2)]">
            Release Request Ledger
          </p>
          <h1 className="mt-1 text-xl font-semibold tracking-tight text-foreground">Release Requests</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Inspect examination release windows, Merkle registry commitments, and trustee quorum status.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          {error}
        </div>
      )}

      <div className="gp-card grid grid-cols-1 gap-3 p-3.5 sm:grid-cols-12">
        <div className="relative sm:col-span-8">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-muted-foreground" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by Request ID, Exam ID, Merkle root, or initiator..."
            className="gp-input w-full py-1.5 pr-3 pl-9 text-sm"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter release requests by status"
          className="gp-input px-3 py-1.5 text-sm sm:col-span-4"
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

      <div className="gp-card overflow-hidden">
        <Table containerClassName="max-h-[560px] overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Release Request ID</TableHead>
              <TableHead>Exam</TableHead>
              <TableHead>Registry</TableHead>
              <TableHead>Scope &amp; Centres</TableHead>
              <TableHead>Release Window</TableHead>
              <TableHead>Initiated By</TableHead>
              <TableHead>Created</TableHead>
              <TableHead>Quorum</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Action</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading && requests.length === 0 ? (
              <TableRow>
                <TableCell colSpan={10} className="px-4 py-8 text-center text-muted-foreground">
                  Loading release requests...
                </TableCell>
              </TableRow>
            ) : requests.length === 0 ? (
              <TableRow>
                <TableCell colSpan={10} className="px-4 py-8 text-center text-muted-foreground">
                  No matching release requests found.
                </TableCell>
              </TableRow>
            ) : (
              requests.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="font-mono font-semibold text-foreground">{r.request_code}</TableCell>
                  <TableCell className="font-mono text-foreground/90">{r.exam_code}</TableCell>
                  <TableCell className="font-mono text-foreground/90">v{r.registry_version}</TableCell>
                  <TableCell className="font-mono tabular-nums text-foreground">
                    <div>{r.release_scope}</div>
                    <div className="text-[11px] text-muted-foreground">
                      {r.total_assigned_centres} centres ({r.online_centres} on / {r.offline_centres} off)
                    </div>
                  </TableCell>
                  <TableCell className="font-mono text-[11px] text-muted-foreground">
                    <div>{new Date(r.window_start).toLocaleTimeString()}</div>
                    <div>to {new Date(r.expires_at).toLocaleString()}</div>
                  </TableCell>
                  <TableCell className="font-mono text-foreground/90">{r.initiated_by}</TableCell>
                  <TableCell className="font-mono text-[11px] text-muted-foreground">
                    {new Date(r.created_at).toLocaleString()}
                  </TableCell>
                  <TableCell className="font-mono font-semibold text-foreground tabular-nums">
                    {r.approval_count} / {r.quorum_required}
                  </TableCell>
                  <TableCell>
                    <StatusBadge
                      size="sm"
                      status={statusVariant(r.display_status)}
                      label={r.display_status.replace('_', ' ').toUpperCase()}
                    />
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
                            <DialogTitle>Release Request {r.request_code}</DialogTitle>
                            <DialogDescription>
                              Exam {r.exam_code} · Merkle Registry v{r.registry_version}
                            </DialogDescription>
                          </DialogHeader>
                          <div className="grid grid-cols-2 gap-3 text-xs">
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Release Scope</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">{r.release_scope}</div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Quorum Progress</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {r.approval_count} / {r.quorum_required} approvals
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Assigned Centres</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {r.total_assigned_centres} ({r.online_centres} on / {r.offline_centres} off)
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Initiated By</div>
                              <div className="mt-1 font-mono text-foreground">{r.initiated_by}</div>
                            </div>
                            <div className="col-span-2 rounded-lg border border-border bg-muted/60 p-3 font-mono text-[11px]">
                              <div className="text-muted-foreground">Merkle Root Commitment</div>
                              <div className="mt-1 break-all text-foreground">{r.merkle_root}</div>
                            </div>
                          </div>
                        </DialogContent>
                      </Dialog>
                      <Link
                        to={`/trustee/requests/${r.id}`}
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
        </Table>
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
    return <div className="h-64 animate-pulse rounded-xl border border-border bg-card" />;
  }

  if (error || !req) {
    return (
      <div className="space-y-4">
        <Link to="/trustee/requests" className="inline-flex items-center gap-1.5 text-sm text-[var(--chart-2)] hover:underline">
          <ArrowLeft className="h-4 w-4" />
          Back to Release Requests
        </Link>
        <div className="rounded-xl border border-destructive/30 bg-destructive/10 p-5 text-sm text-destructive">
          {error ?? 'Release request not found.'}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div>
          <Link to="/trustee/requests" className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground">
            <ArrowLeft className="h-3.5 w-3.5" />
            Release Requests
          </Link>
          <h1 className="mt-1 font-mono text-xl font-semibold tracking-tight text-foreground">{req.request_code}</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge
            status={statusVariant(req.display_status)}
            label={req.display_status.replace('_', ' ').toUpperCase()}
          />
          <Link
            to={`/trustee/integrity?request_id=${req.id}`}
            className="gp-btn-secondary px-3 py-1.5 text-xs"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Verify Integrity
          </Link>
          <Link
            to={`/trustee/authorization?request_id=${req.id}`}
            className="gp-btn-primary px-3 py-1.5 text-xs"
          >
            Approve / Reject Console
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="gp-card p-5 lg:col-span-7 space-y-4">
          <h2 className="border-b border-border/70 pb-2.5 text-base font-semibold text-foreground">
            Release Metadata &amp; Cryptographic Commitment
          </h2>
          <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
            <div>
              <dt className="text-muted-foreground">Examination</dt>
              <dd className="mt-0.5 font-mono font-semibold text-foreground">
                {req.exam_code} — {req.exam_title}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Paper Blueprint</dt>
              <dd className="mt-0.5 font-mono text-foreground/90">
                {req.exam_total_questions} questions · {req.exam_total_marks} marks
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Release Scope</dt>
              <dd className="mt-0.5 font-mono font-semibold text-foreground">{req.release_scope}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Initiating Administrator</dt>
              <dd className="mt-0.5 font-mono text-foreground/90">{req.initiated_by}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Request Created</dt>
              <dd className="mt-0.5 font-mono text-foreground/90">{new Date(req.created_at).toLocaleString()}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Release Window</dt>
              <dd className="mt-0.5 font-mono text-foreground/90">
                {new Date(req.window_start).toLocaleTimeString()} → {new Date(req.expires_at).toLocaleString()}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Merkle Registry</dt>
              <dd className="mt-0.5 font-mono font-semibold text-foreground">
                {req.registry_code} (v{req.registry_version})
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Signed Root Status</dt>
              <dd className="mt-0.5">
                <StatusBadge
                  size="sm"
                  status={req.commitment_status === 'verified' ? 'success' : 'failed'}
                  label={req.commitment_status.toUpperCase()}
                />
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-muted-foreground">Committed Merkle Root (SHA-256)</dt>
              <dd className="mt-1 break-all rounded-lg border border-border bg-muted/60 px-2.5 py-1.5 font-mono text-[11px] text-foreground">
                {req.merkle_root}
              </dd>
            </div>
          </dl>
        </section>

        <section className="gp-card p-5 lg:col-span-5 space-y-4">
          <h2 className="border-b border-border/70 pb-2.5 text-base font-semibold text-foreground">
            Assigned Centres &amp; Package Custody
          </h2>
          <div className="space-y-3 text-xs">
            <div className="flex items-center justify-between rounded-lg border border-border p-3">
              <span className="text-muted-foreground">Total Assigned Centres</span>
              <span className="font-mono text-base font-semibold text-foreground tabular-nums">
                {req.total_assigned_centres}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-lg border border-border p-3">
                <div className="text-muted-foreground">Online Centres</div>
                <div className="mt-1 font-mono text-lg font-semibold text-foreground tabular-nums">
                  {req.online_centres}
                </div>
              </div>
              <div className="rounded-lg border border-border p-3">
                <div className="text-muted-foreground">Offline Centres</div>
                <div className="mt-1 font-mono text-lg font-semibold text-foreground tabular-nums">
                  {req.offline_centres}
                </div>
              </div>
            </div>
            <div className="rounded-lg border border-border bg-muted/60 p-3 font-mono text-[11px] text-foreground/90 space-y-1">
              <div>Encrypted Packages: {req.package_summary.verified ?? 0} verified / {req.package_summary.total ?? 0} total</div>
              <div>Failed Integrity Packages: {req.package_summary.failed ?? 0}</div>
              <div className="text-muted-foreground">Plaintext questions, answer keys &amp; master secrets excluded by EXAM_TRUSTEE policy.</div>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
