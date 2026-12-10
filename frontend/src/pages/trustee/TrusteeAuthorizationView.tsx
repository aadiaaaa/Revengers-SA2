import { useState } from 'react';
import { CheckCircle2, Lock, ShieldCheck, ShieldX, XCircle } from 'lucide-react';
import { Link } from 'react-router-dom';
import { trusteeApi } from '../../api/trusteeClient';
import { StatusBadge } from '../../components/StatusBadge';
import type {
  TrusteeIntegrityReport,
  TrusteePortalProfile,
  TrusteePortalRequest,
} from '../../types/trustee';

interface TrusteeAuthorizationViewProps {
  token: string;
  profile: TrusteePortalProfile;
  requests: TrusteePortalRequest[];
  selectedRequestId: number | null;
  integrityReports: Record<number, TrusteeIntegrityReport>;
  onSelectRequest: (requestId: number) => void;
  onRequestUpdated: (updated: TrusteePortalRequest) => Promise<void>;
  onRunIntegrity: (requestId: number) => Promise<void>;
}

export function TrusteeAuthorizationView({
  token,
  profile,
  requests,
  selectedRequestId,
  integrityReports,
  onSelectRequest,
  onRequestUpdated,
  onRunIntegrity,
}: TrusteeAuthorizationViewProps) {
  const activeId = selectedRequestId ?? requests[0]?.id ?? null;
  const activeRequest = requests.find((r) => r.id === activeId) ?? null;
  const report = activeRequest ? integrityReports[activeRequest.id] ?? null : null;

  const [confirmChecked, setConfirmChecked] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  const [submitting, setSubmitting] = useState<'approve' | 'reject' | 'verify' | null>(null);
  const [feedback, setFeedback] = useState<{ tone: 'pass' | 'fail'; message: string } | null>(null);

  const isIntegrityPassed = report?.overall_status === 'verified';
  const myExistingApproval = activeRequest?.approvals.find((a) => a.trustee_id === profile.id) ?? null;
  const myExistingRejection = activeRequest?.rejections.find((r) => r.trustee_id === profile.id) ?? null;
  const requestClosed = activeRequest
    ? ['authorized', 'rejected', 'expired', 'revoked'].includes(activeRequest.display_status)
    : true;
  const isTrusteeRevoked = profile.status !== 'active';

  const approveDisabledReason = !activeRequest
    ? 'Select a release request first.'
    : isTrusteeRevoked
      ? 'Your trustee signing credential is revoked.'
      : requestClosed
        ? `Release request is already ${activeRequest.display_status}.`
        : myExistingApproval
          ? 'You have already recorded an Ed25519 approval for this release request.'
          : myExistingRejection
            ? 'You have already recorded a rejection for this release request.'
            : !report
              ? 'Run live integrity verification before submitting cryptographic approval.'
              : !isIntegrityPassed
                ? 'Integrity verification failed. Approval is blocked until cryptographic checks pass.'
                : null;

  async function handleRunVerify() {
    if (!activeRequest) return;
    setSubmitting('verify');
    setFeedback(null);
    try {
      await onRunIntegrity(activeRequest.id);
    } catch (err) {
      setFeedback({
        tone: 'fail',
        message: err instanceof Error ? err.message : 'Verification failed.',
      });
    } finally {
      setSubmitting(null);
    }
  }

  async function handleApprove() {
    if (!activeRequest || approveDisabledReason || !confirmChecked) return;
    setSubmitting('approve');
    setFeedback(null);
    try {
      const updated = await trusteeApi.approveRequest(token, activeRequest.id, {
        trustee_id: profile.id,
        confirm_verification: true,
      });
      setConfirmChecked(false);
      await onRequestUpdated(updated);
      setFeedback({
        tone: 'pass',
        message: `Ed25519 approval recorded for ${profile.code}. Quorum is now ${updated.approval_count}/${updated.quorum_required}.`,
      });
    } catch (err) {
      setFeedback({
        tone: 'fail',
        message: err instanceof Error ? err.message : 'Approval submission failed.',
      });
    } finally {
      setSubmitting(null);
    }
  }

  async function handleReject() {
    if (!activeRequest || requestClosed || myExistingApproval || myExistingRejection || isTrusteeRevoked) return;
    const cleaned = rejectReason.trim();
    if (cleaned.length < 5) {
      setFeedback({
        tone: 'fail',
        message: 'Enter a rejection reason of at least 5 characters.',
      });
      return;
    }
    setSubmitting('reject');
    setFeedback(null);
    try {
      const updated = await trusteeApi.rejectRequest(token, activeRequest.id, {
        trustee_id: profile.id,
        reason: cleaned,
      });
      setRejectReason('');
      await onRequestUpdated(updated);
      setFeedback({
        tone: 'pass',
        message: `Signed rejection recorded by ${profile.code}.`,
      });
    } catch (err) {
      setFeedback({
        tone: 'fail',
        message: err instanceof Error ? err.message : 'Rejection submission failed.',
      });
    } finally {
      setSubmitting(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Trustee Authorization (3-of-5 Quorum)
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Each trustee independently approves or rejects using their own Ed25519 identity ({profile.code}). Cross-trustee signing is strictly blocked.
          </p>
        </div>
        {requests.length > 0 && (
          <div className="flex items-center gap-2">
            <label htmlFor="auth-req-select" className="text-xs font-medium text-slate-600">
              Release Request
            </label>
            <select
              id="auth-req-select"
              value={activeId ?? ''}
              onChange={(e) => {
                setConfirmChecked(false);
                setFeedback(null);
                onSelectRequest(Number(e.target.value));
              }}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs text-slate-800 focus:border-[#0D1B2A] focus:outline-none"
            >
              {requests.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.request_code} · {r.approval_count}/{r.quorum_required} ({r.display_status})
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {!activeRequest ? (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-8 text-center text-sm text-slate-500">
          No release requests are available for authorization.
        </div>
      ) : (
        <>
          {feedback && (
            <div
              className={`rounded-md border px-4 py-3 text-xs font-medium ${
                feedback.tone === 'pass'
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                  : 'border-red-200 bg-red-50 text-red-800'
              }`}
            >
              {feedback.message}
            </div>
          )}

          {/* Quorum & 5-Trustee Board */}
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-base font-semibold text-slate-900">
                    {activeRequest.request_code}
                  </span>
                  <StatusBadge
                    label={`${activeRequest.approval_count} / 5 Approvals (${activeRequest.approval_count}/${activeRequest.quorum_required} Quorum)`}
                    tone={
                      activeRequest.approval_count >= activeRequest.quorum_required
                        ? 'pass'
                        : activeRequest.rejection_count > 0
                          ? 'warn'
                          : 'neutral'
                    }
                  />
                  <StatusBadge
                    label={activeRequest.display_status.replace('_', ' ').toUpperCase()}
                    tone={
                      activeRequest.display_status === 'authorized' || activeRequest.display_status === 'quorum_reached'
                        ? 'pass'
                        : activeRequest.display_status === 'rejected' || activeRequest.display_status === 'revoked' || activeRequest.display_status === 'expired'
                          ? 'fail'
                          : 'warn'
                    }
                  />
                </div>
                <div className="mt-1 font-mono text-xs text-slate-500">
                  Exam {activeRequest.exam_code} · Registry v{activeRequest.registry_version} · Root{' '}
                  {activeRequest.merkle_root.slice(0, 18)}... · Scope {activeRequest.release_scope.toUpperCase()}
                </div>
              </div>
              <div className="font-mono text-xs text-slate-600">
                Window: {new Date(activeRequest.window_start).toLocaleString()} —{' '}
                {new Date(activeRequest.window_end).toLocaleString()}
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-5">
              {activeRequest.trustees.map((t) => {
                const app = activeRequest.approvals.find((a) => a.trustee_id === t.id);
                const rej = activeRequest.rejections.find((r) => r.trustee_id === t.id);
                const isSelf = t.id === profile.id;

                return (
                  <div
                    key={t.id}
                    className={`rounded-lg border p-3.5 ${
                      isSelf ? 'border-[#0D1B2A] bg-slate-50' : 'border-slate-200 bg-white'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-mono text-xs font-semibold text-slate-900">
                        {t.code}
                      </span>
                      {isSelf && (
                        <span className="rounded bg-[#0D1B2A] px-1.5 py-0.5 text-[10px] font-medium text-white">
                          YOU
                        </span>
                      )}
                    </div>
                    <div className="mt-1 truncate text-xs font-medium text-slate-800">{t.name}</div>
                    <div className="truncate text-[11px] text-slate-500">{t.role}</div>
                    <div className="mt-3 flex items-center gap-1.5">
                      {app ? (
                        <StatusBadge label="Approved" tone="pass" />
                      ) : rej ? (
                        <StatusBadge label="Rejected" tone="fail" />
                      ) : t.status === 'revoked' ? (
                        <StatusBadge label="Revoked" tone="fail" />
                      ) : (
                        <StatusBadge label="Pending" tone="warn" />
                      )}
                    </div>
                    <div className="mt-2 font-mono text-[10px] text-slate-500">
                      {app
                        ? `Sig OK · ${new Date(app.approved_at).toLocaleTimeString()}`
                        : rej
                          ? `Rejected · ${new Date(rej.rejected_at).toLocaleTimeString()}`
                          : `Key: ${t.key_id}`}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Two-Column Action Workspace: Approve vs Reject */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {/* Approve Panel */}
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <ShieldCheck className="h-4 w-4 text-emerald-700" />
                  Approve Release ({profile.code})
                </h2>
                <StatusBadge
                  label={
                    !report
                      ? 'Integrity Pending'
                      : isIntegrityPassed
                        ? 'Integrity Verified'
                        : 'Integrity Failed'
                  }
                  tone={!report ? 'warn' : isIntegrityPassed ? 'pass' : 'fail'}
                />
              </div>

              <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700 space-y-1">
                <div>
                  Signature binds to Request <span className="font-mono font-semibold">{activeRequest.request_code}</span>, Exam{' '}
                  <span className="font-mono font-semibold">{activeRequest.exam_code}</span>, and Registry{' '}
                  <span className="font-mono font-semibold">v{activeRequest.registry_version}</span>.
                </div>
                <div className="font-mono text-[11px] text-slate-500">
                  Key ID: {profile.key_id} · Fingerprint: {profile.key_fingerprint.slice(0, 20)}...
                </div>
              </div>

              {!isIntegrityPassed && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                  <span>
                    {!report
                      ? 'Integrity verification must pass before approval.'
                      : 'Integrity verification reported failures. Cannot approve.'}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={submitting === 'verify'}
                      onClick={() => void handleRunVerify()}
                      className="rounded border border-amber-400 bg-white px-2.5 py-1 text-xs font-medium text-amber-900 hover:bg-amber-100 cursor-pointer"
                    >
                      {submitting === 'verify' ? 'Verifying...' : 'Run Integrity Check'}
                    </button>
                    <Link
                      to="/trustee/integrity"
                      className="text-xs font-medium text-[#0D1B2A] underline"
                    >
                      Inspect
                    </Link>
                  </div>
                </div>
              )}

              {approveDisabledReason && isIntegrityPassed && (
                <div className="flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                  <Lock className="h-4 w-4 text-slate-500 shrink-0" />
                  <span>{approveDisabledReason}</span>
                </div>
              )}

              <label className="flex items-start gap-2.5 text-xs text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={confirmChecked}
                  disabled={Boolean(approveDisabledReason)}
                  onChange={(e) => setConfirmChecked(e.target.checked)}
                  className="mt-0.5 rounded border-slate-300"
                />
                <span>
                  I confirm that I inspected the release window, Merkle root commitment, and cryptographic integrity report, and authorize signing as{' '}
                  <strong className="font-mono">{profile.code}</strong>.
                </span>
              </label>

              <button
                type="button"
                disabled={Boolean(approveDisabledReason) || !confirmChecked || submitting !== null}
                onClick={() => void handleApprove()}
                className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-emerald-700 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-45 cursor-pointer"
              >
                <CheckCircle2 className="h-4 w-4" />
                {submitting === 'approve' ? 'Signing & Verifying...' : 'Sign & Submit Trustee Approval'}
              </button>
            </div>

            {/* Reject Panel */}
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <ShieldX className="h-4 w-4 text-red-700" />
                  Reject Release Request
                </h2>
                <StatusBadge
                  label={`${activeRequest.rejection_count} Rejection(s)`}
                  tone={activeRequest.rejection_count > 0 ? 'fail' : 'neutral'}
                />
              </div>

              <p className="text-xs text-slate-600">
                Record a signed objection if an integrity check, schedule window, or scope assignment violates security policy. Rejections never count toward quorum; 3 rejections block release.
              </p>

              <div>
                <label htmlFor="reject-reason" className="block text-xs font-medium text-slate-700">
                  Mandatory Rejection Reason
                </label>
                <textarea
                  id="reject-reason"
                  rows={3}
                  value={rejectReason}
                  disabled={requestClosed || Boolean(myExistingApproval) || Boolean(myExistingRejection) || isTrusteeRevoked}
                  onChange={(e) => setRejectReason(e.target.value)}
                  placeholder="Describe the cryptographic, scope, or policy violation..."
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:border-[#0D1B2A] focus:outline-none disabled:bg-slate-50"
                />
              </div>

              <button
                type="button"
                disabled={
                  requestClosed ||
                  Boolean(myExistingApproval) ||
                  Boolean(myExistingRejection) ||
                  isTrusteeRevoked ||
                  submitting !== null
                }
                onClick={() => void handleReject()}
                className="inline-flex w-full items-center justify-center gap-2 rounded-md border border-red-300 bg-red-50 px-4 py-2.5 text-xs font-semibold text-red-800 hover:bg-red-100 disabled:cursor-not-allowed disabled:opacity-45 cursor-pointer"
              >
                <XCircle className="h-4 w-4" />
                {submitting === 'reject' ? 'Recording Signed Rejection...' : 'Submit Signed Rejection'}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
