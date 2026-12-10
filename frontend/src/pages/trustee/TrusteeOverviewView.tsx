import { Link } from 'react-router-dom';
import { ArrowRight, RefreshCw, ShieldAlert } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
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
        <div className="h-8 w-64 animate-pulse rounded bg-slate-200" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-lg border border-slate-200 bg-white" />
          ))}
        </div>
      </div>
    );
  }

  if (!overview) return null;

  const activeReq = overview.active_request;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Trustee Governance Overview
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Authenticated as <span className="font-mono font-semibold">{overview.trustee.code}</span> ({overview.trustee.name}). Inspect cryptographic commitments and authorize valid examination releases.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void onRefresh()}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh State
        </button>
      </div>

      {/* 4-Column KPI Strip */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Trustee KPI Metrics">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-xs font-medium text-slate-500">Pending / Awaiting Quorum</div>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
              {overview.pending_requests + overview.awaiting_quorum_requests}
            </span>
            <StatusBadge
              label={`${overview.pending_requests} Pending · ${overview.awaiting_quorum_requests} In Progress`}
              tone={overview.pending_requests + overview.awaiting_quorum_requests > 0 ? 'warn' : 'neutral'}
            />
          </div>
          <div className="mt-2 font-mono text-[11px] text-slate-500">
            Authorized: {overview.approved_releases} · Rejected: {overview.rejected_requests}
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-xs font-medium text-slate-500">Current Quorum Progress</div>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
              {activeReq ? `${activeReq.approval_count} / ${activeReq.quorum_required}` : '0 / 3'}
            </span>
            <StatusBadge
              label={activeReq ? activeReq.display_status.replace('_', ' ').toUpperCase() : 'NO REQUEST'}
              tone={
                activeReq?.display_status === 'authorized' || activeReq?.display_status === 'quorum_reached'
                  ? 'pass'
                  : activeReq?.display_status === 'rejected' || activeReq?.display_status === 'revoked'
                    ? 'fail'
                    : 'warn'
              }
            />
          </div>
          <div className="mt-2 truncate font-mono text-[11px] text-slate-500">
            {activeReq ? activeReq.request_code : 'Awaiting release request'}
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-xs font-medium text-slate-500">Assigned Examinations</div>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
              {overview.active_exams.length}
            </span>
            <span className="font-mono text-xs text-slate-600">
              {overview.active_exams[0]?.code ?? 'None'}
            </span>
          </div>
          <div className="mt-2 font-mono text-[11px] text-slate-500">
            {overview.active_exams[0]
              ? `${overview.active_exams[0].target_centres} centres · ${overview.active_exams[0].total_questions}Q`
              : 'No exams configured'}
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-xs font-medium text-slate-500">Security Alerts</div>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
              {overview.open_alerts_count}
            </span>
            <StatusBadge
              label={overview.open_alerts_count > 0 ? 'Requires Review' : 'Clear'}
              tone={overview.open_alerts_count > 0 ? 'fail' : 'pass'}
            />
          </div>
          <div className="mt-2 font-mono text-[11px] text-slate-500">
            Key {overview.trustee.key_id}
          </div>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Assigned Examinations & Active Request Summary */}
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-6 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <h2 className="text-base font-semibold text-slate-900">Assigned Examinations &amp; Release Scope</h2>
            {activeReq && (
              <Link
                to={`/trustee/requests/${activeReq.id}`}
                className="inline-flex items-center gap-1 text-xs font-medium text-blue-700 hover:text-blue-900"
              >
                Inspect Active Request
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            )}
          </div>

          <div className="divide-y divide-slate-100 text-xs">
            {overview.active_exams.map((ex) => (
              <div key={ex.id} className="py-2.5 flex items-center justify-between">
                <div>
                  <div className="font-mono font-semibold text-slate-900">{ex.code}</div>
                  <div className="text-slate-600">{ex.title}</div>
                </div>
                <div className="text-right font-mono text-slate-600 tabular-nums">
                  <div>{ex.target_centres} centres</div>
                  <div className="text-[11px] text-slate-400">
                    {ex.total_questions}Q · {ex.total_marks} marks
                  </div>
                </div>
              </div>
            ))}
          </div>

          {activeReq && (
            <div className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-mono font-semibold text-slate-900">{activeReq.request_code}</span>
                <span className="font-mono text-[11px] text-slate-600">
                  My Decision: <strong className="uppercase">{activeReq.my_decision}</strong>
                </span>
              </div>
              <div className="font-mono text-[11px] text-slate-600">
                Registry {activeReq.registry_code} (v{activeReq.registry_version}) ·{' '}
                {activeReq.online_centres} Online / {activeReq.offline_centres} Offline
              </div>
              <div className="flex flex-wrap gap-2 pt-1">
                <Link
                  to="/trustee/integrity"
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  Run Integrity Verification
                </Link>
                <Link
                  to="/trustee/authorization"
                  className="rounded bg-[#0D1B2A] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#192D45]"
                >
                  Open Authorization Console
                </Link>
              </div>
            </div>
          )}
        </section>

        {/* Recent Authorization Activity */}
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-6">
          <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-3">
            <h2 className="text-base font-semibold text-slate-900">Recent Authorization &amp; Audit Activity</h2>
            <Link to="/trustee/audit" className="text-xs font-medium text-blue-700 hover:text-blue-900">
              Full Audit Trail
            </Link>
          </div>
          {overview.recent_activity.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-500">No audit events recorded yet.</div>
          ) : (
            <div className="divide-y divide-slate-100 text-xs">
              {overview.recent_activity.slice(0, 8).map((ev) => (
                <div key={`${ev.source}-${ev.id}`} className="flex items-start justify-between gap-3 py-2">
                  <div>
                    <div className="flex items-center gap-2 font-mono font-medium text-slate-900">
                      {ev.verification_status === 'failed' && (
                        <ShieldAlert className="h-3.5 w-3.5 text-red-600" />
                      )}
                      <span>{ev.event_type}</span>
                    </div>
                    <div className="mt-0.5 font-mono text-[11px] text-slate-500">
                      Actor: {ev.actor} · Mode: {ev.mode}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <StatusBadge
                      label={ev.verification_status}
                      tone={ev.verification_status === 'verified' ? 'pass' : 'fail'}
                    />
                    <div className="mt-1 font-mono text-[10px] text-slate-400">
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
