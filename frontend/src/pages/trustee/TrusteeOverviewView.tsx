import { Link } from 'react-router-dom';
import { ArrowRight, RefreshCw, ShieldAlert } from 'lucide-react';
import { StatusBadge } from '@/components/ui/status-badge';
import { CorbelMetricCard, CorbelPageHeader } from '@/components/ui/corbel-kit';
import type { TrusteeOverview } from '../../types/trustee';

interface TrusteeOverviewViewProps {
  overview: TrusteeOverview | null;
  loading: boolean;
  onRefresh: () => Promise<void>;
}

export function TrusteeOverviewView({
  overview,
  loading,
  onRefresh,
}: TrusteeOverviewViewProps) {
  if (loading && !overview) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-64 animate-pulse rounded bg-muted" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-xl border border-border bg-card" />
          ))}
        </div>
      </div>
    );
  }

  if (!overview) return null;

  const activeReq = overview.active_request;

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Independent Quorum Governance"
        title="Trustee Governance Overview"
        description={
          <>
            Authenticated as <span className="font-mono font-semibold text-foreground">{overview.trustee.code}</span> ({overview.trustee.name}). Inspect cryptographic commitments and authorize valid examination releases.
          </>
        }
        actions={
          <button
            type="button"
            onClick={() => void onRefresh()}
            className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh State
          </button>
        }
      />

      {/* 4-Column KPI Strip */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Trustee KPI Metrics">
        <CorbelMetricCard
          label="Pending / Awaiting Quorum"
          value={overview.pending_requests + overview.awaiting_quorum_requests}
          badge={
            <StatusBadge
              size="sm"
              status={
                overview.pending_requests + overview.awaiting_quorum_requests === 0
                  ? 'expired'
                  : overview.awaiting_quorum_requests > 0
                    ? 'in_progress'
                    : 'pending'
              }
              label={`${overview.pending_requests} Pending · ${overview.awaiting_quorum_requests} In Progress`}
            />
          }
          footer={
            <span className="font-mono text-[11px] text-muted-foreground">
              Authorized: {overview.approved_releases} · Rejected: {overview.rejected_requests}
            </span>
          }
        />

        <CorbelMetricCard
          surface="accent"
          label="Current Quorum Progress"
          value={
            <span className="text-[var(--chart-2)]">
              {activeReq ? `${activeReq.approval_count} / ${activeReq.quorum_required}` : '0 / 3'}
            </span>
          }
          badge={
            <StatusBadge
              size="sm"
              status={
                !activeReq
                  ? 'expired'
                  : activeReq.display_status === 'authorized' || activeReq.display_status === 'quorum_reached'
                    ? 'success'
                    : activeReq.display_status === 'awaiting_quorum'
                      ? 'in_progress'
                      : activeReq.display_status === 'expired'
                        ? 'expired'
                        : activeReq.display_status === 'rejected' || activeReq.display_status === 'revoked'
                          ? 'failed'
                          : 'pending'
              }
              label={activeReq ? activeReq.display_status.replace('_', ' ').toUpperCase() : 'NO REQUEST'}
            />
          }
          footer={
            <span className="block truncate font-mono text-[11px] text-muted-foreground">
              {activeReq ? activeReq.request_code : 'Awaiting release request'}
            </span>
          }
        />

        <CorbelMetricCard
          label="Assigned Examinations"
          value={overview.active_exams.length}
          secondary={overview.active_exams[0]?.code ?? 'None'}
          footer={
            <span className="font-mono text-[11px] text-muted-foreground">
              {overview.active_exams[0]
                ? `${overview.active_exams[0].target_centres} centres · ${overview.active_exams[0].total_questions}Q`
                : 'No exams configured'}
            </span>
          }
        />

        <CorbelMetricCard
          label="Security Alerts"
          value={overview.open_alerts_count}
          badge={
            <StatusBadge
              size="sm"
              status={overview.open_alerts_count > 0 ? 'failed' : 'success'}
              label={overview.open_alerts_count > 0 ? 'Requires Review' : 'Clear'}
            />
          }
          footer={
            <span className="font-mono text-[11px] text-muted-foreground">
              Key {overview.trustee.key_id}
            </span>
          }
        />
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Assigned Examinations & Active Request Summary */}
        <section className="gp-card p-5 lg:col-span-6 space-y-4">
          <div className="flex items-center justify-between border-b border-border/70 pb-3">
            <h2 className="text-base font-semibold text-foreground">Assigned Examinations &amp; Release Scope</h2>
            {activeReq && (
              <Link
                to={`/trustee/requests/${activeReq.id}`}
                className="inline-flex items-center gap-1 text-xs font-medium text-[var(--chart-2)] hover:opacity-80"
              >
                Inspect Active Request
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            )}
          </div>

          <div className="divide-y divide-[#F4F4F5] text-xs">
            {overview.active_exams.map((ex) => (
              <div key={ex.id} className="py-2.5 flex items-center justify-between">
                <div>
                  <div className="font-mono font-semibold text-foreground">{ex.code}</div>
                  <div className="text-muted-foreground">{ex.title}</div>
                </div>
                <div className="text-right font-mono text-muted-foreground tabular-nums">
                  <div>{ex.target_centres} centres</div>
                  <div className="text-[11px] text-muted-foreground">
                    {ex.total_questions}Q · {ex.total_marks} marks
                  </div>
                </div>
              </div>
            ))}
          </div>

          {activeReq && (
            <div className="rounded-lg border border-border bg-muted/60 p-3.5 text-xs space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-mono font-semibold text-foreground">{activeReq.request_code}</span>
                <span className="font-mono text-[11px] text-muted-foreground">
                  My Decision: <strong className="uppercase text-foreground">{activeReq.my_decision}</strong>
                </span>
              </div>
              <div className="font-mono text-[11px] text-muted-foreground">
                Registry {activeReq.registry_code} (v{activeReq.registry_version}) ·{' '}
                {activeReq.online_centres} Online / {activeReq.offline_centres} Offline
              </div>
              <div className="flex flex-wrap gap-2 pt-1">
                <Link
                  to="/trustee/integrity"
                  className="gp-btn-secondary px-2.5 py-1 text-xs"
                >
                  Run Integrity Verification
                </Link>
                <Link
                  to="/trustee/authorization"
                  className="gp-btn-primary px-2.5 py-1 text-xs"
                >
                  Open Authorization Console
                </Link>
              </div>
            </div>
          )}
        </section>

        {/* Recent Authorization Activity */}
        <section className="gp-card p-5 lg:col-span-6">
          <div className="mb-3 flex items-center justify-between border-b border-border/70 pb-3">
            <h2 className="text-base font-semibold text-foreground">Recent Authorization &amp; Audit Activity</h2>
            <Link to="/trustee/audit" className="text-xs font-medium text-[var(--chart-2)] hover:opacity-80">
              Full Audit Trail
            </Link>
          </div>
          {overview.recent_activity.length === 0 ? (
            <div className="py-8 text-center text-xs text-muted-foreground">No audit events recorded yet.</div>
          ) : (
            <div className="divide-y divide-[#F4F4F5] text-xs">
              {overview.recent_activity.slice(0, 8).map((ev) => (
                <div key={`${ev.source}-${ev.id}`} className="flex items-start justify-between gap-3 py-2">
                  <div>
                    <div className="flex items-center gap-2 font-mono font-medium text-foreground">
                      {ev.verification_status === 'failed' && (
                        <ShieldAlert className="h-3.5 w-3.5 text-destructive" />
                      )}
                      <span>{ev.event_type}</span>
                    </div>
                    <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                      Actor: {ev.actor} · Mode: {ev.mode}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <StatusBadge
                      size="sm"
                      status={ev.verification_status === 'verified' ? 'success' : 'failed'}
                      label={ev.verification_status}
                    />
                    <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                      {new Date(ev.timestamp).toLocaleTimeString()}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
