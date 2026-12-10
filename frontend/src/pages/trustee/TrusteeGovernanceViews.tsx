import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, KeyRound, RefreshCw, Search, ShieldOff } from 'lucide-react';
import { trusteeApi } from '../../api/trusteeClient';
import { StatusBadge } from '../../components/StatusBadge';
import type {
  TrusteeAuditRecord,
  TrusteePortalProfile,
  TrusteeSecurityAlert,
} from '../../types/trustee';

interface TrusteeAuditViewProps {
  token: string;
}

export function TrusteeAuditView({ token }: TrusteeAuditViewProps) {
  const [records, setRecords] = useState<TrusteeAuditRecord[]>([]);
  const [search, setSearch] = useState('');
  const [outcome, setOutcome] = useState('all');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAudit = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await trusteeApi.getAudit(token, {
        search: search.trim() || undefined,
        outcome: outcome === 'all' ? undefined : outcome,
        limit: 150,
      });
      setRecords(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load audit trail.');
    } finally {
      setLoading(false);
    }
  }, [token, search, outcome]);

  useEffect(() => {
    void loadAudit();
  }, [loadAudit]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Cryptographic Audit Trail
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Chronological, append-only ledger of release requests, trustee signatures, Merkle verifications, token issuance, and package checks.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAudit()}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Log
        </button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4">
        <div className="flex items-center gap-2">
          {['all', 'verified', 'failed'].map((opt) => (
            <button
              key={opt}
              type="button"
              onClick={() => setOutcome(opt)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium capitalize cursor-pointer ${
                outcome === opt
                  ? 'bg-[#0D1B2A] text-white'
                  : 'border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
              }`}
            >
              {opt === 'all' ? 'All Events' : opt}
            </button>
          ))}
        </div>
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by actor, event type..."
            aria-label="Search audit events"
            className="w-64 rounded-md border border-slate-300 py-1.5 pl-8 pr-3 text-xs text-slate-800 focus:border-[#0D1B2A] focus:outline-none"
          />
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
          {error}
        </div>
      )}

      <div className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Event ID</th>
                <th className="px-4 py-3">Actor</th>
                <th className="px-4 py-3">Event Type</th>
                <th className="px-4 py-3">Context / Mode</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && records.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    Loading tamper-evident audit records...
                  </td>
                </tr>
              ) : records.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    No matching audit records found.
                  </td>
                </tr>
              ) : (
                records.map((rec) => (
                  <tr key={`${rec.source}-${rec.id}`} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5 font-mono text-slate-800">{rec.event_id}</td>
                    <td className="px-4 py-2.5 font-mono text-slate-700">{rec.actor}</td>
                    <td className="px-4 py-2.5 font-mono font-medium text-slate-900">
                      {rec.event_type}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-600">
                      {rec.mode}
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge
                        label={rec.verification_status.toUpperCase()}
                        tone={rec.verification_status === 'verified' ? 'pass' : 'fail'}
                      />
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                      {new Date(rec.timestamp).toLocaleString()}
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

interface TrusteeAlertsViewProps {
  token: string;
}

export function TrusteeAlertsView({ token }: TrusteeAlertsViewProps) {
  const [alerts, setAlerts] = useState<TrusteeSecurityAlert[]>([]);
  const [severity, setSeverity] = useState('all');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAlerts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await trusteeApi.getAlerts(token, severity === 'all' ? undefined : severity);
      setAlerts(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load security alerts.');
    } finally {
      setLoading(false);
    }
  }, [token, severity]);

  useEffect(() => {
    void loadAlerts();
  }, [loadAlerts]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Security Alerts & Anomaly Monitor
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Read-only cryptographic anomalies detected across signature checks, replay gates, Merkle commitments, and package digests.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAlerts()}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Alerts
        </button>
      </div>

      <div className="flex items-center gap-2 rounded-lg border border-[#E2E8F0] bg-white p-4">
        {['all', 'critical', 'high', 'medium'].map((sev) => (
          <button
            key={sev}
            type="button"
            onClick={() => setSeverity(sev)}
            className={`rounded-md px-3 py-1.5 text-xs font-medium capitalize cursor-pointer ${
              severity === sev
                ? 'bg-[#0D1B2A] text-white'
                : 'border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
            }`}
          >
            {sev === 'all' ? 'All Severities' : sev}
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
          {error}
        </div>
      )}

      {loading && alerts.length === 0 ? (
        <div className="h-36 animate-pulse rounded-lg border border-slate-200 bg-white" />
      ) : alerts.length === 0 ? (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 p-8 text-center text-sm text-emerald-900">
          No open cryptographic anomalies or unauthorized release attempts recorded.
        </div>
      ) : (
        <div className="space-y-3">
          {alerts.map((alert) => (
            <div
              key={alert.id}
              className="rounded-lg border border-[#E2E8F0] bg-white p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <AlertTriangle
                    className={`h-4 w-4 ${
                      alert.severity === 'critical'
                        ? 'text-red-700'
                        : alert.severity === 'high'
                          ? 'text-amber-700'
                          : 'text-slate-600'
                    }`}
                  />
                  <span className="text-sm font-semibold text-slate-900">{alert.title}</span>
                  <StatusBadge
                    label={alert.severity.toUpperCase()}
                    tone={alert.severity === 'critical' ? 'fail' : 'warn'}
                  />
                  <StatusBadge
                    label={alert.investigation_status.toUpperCase()}
                    tone={alert.investigation_status === 'open' ? 'warn' : 'pass'}
                  />
                </div>
                <span className="font-mono text-[11px] text-slate-500">
                  {new Date(alert.timestamp).toLocaleString()}
                </span>
              </div>
              <p className="mt-2 text-xs text-slate-700">{alert.description}</p>
              <div className="mt-2 font-mono text-[11px] text-slate-500">
                Type: {alert.alert_type}
                {alert.exam_id ? ` · Exam #${alert.exam_id}` : ''}
                {alert.release_request_id ? ` · Request #${alert.release_request_id}` : ''}
                {alert.centre_id ? ` · Centre #${alert.centre_id}` : ''}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

interface TrusteeProfileViewProps {
  token: string;
  profile: TrusteePortalProfile;
  onProfileUpdated: (profile: TrusteePortalProfile) => void;
}

export function TrusteeProfileView({
  token,
  profile,
  onProfileUpdated,
}: TrusteeProfileViewProps) {
  const [busy, setBusy] = useState<'rotate' | 'revoke' | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  const [message, setMessage] = useState<{ tone: 'pass' | 'fail'; text: string } | null>(null);

  async function handleRotateKey() {
    setBusy('rotate');
    setMessage(null);
    try {
      const updated = await trusteeApi.rotateKey(token);
      onProfileUpdated(updated);
      setMessage({
        tone: 'pass',
        text: `Ed25519 signing key rotated. New Key ID: ${updated.key_id}`,
      });
    } catch (err) {
      setMessage({
        tone: 'fail',
        text: err instanceof Error ? err.message : 'Key rotation failed.',
      });
    } finally {
      setBusy(null);
    }
  }

  async function handleRevokeSelf() {
    setBusy('revoke');
    setMessage(null);
    try {
      const updated = await trusteeApi.revokeSelf(token);
      onProfileUpdated(updated);
      setConfirmRevoke(false);
      setMessage({
        tone: 'pass',
        text: 'Trustee signing credential has been revoked. Further approvals are permanently blocked.',
      });
    } catch (err) {
      setMessage({
        tone: 'fail',
        text: err instanceof Error ? err.message : 'Self-revocation failed.',
      });
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
          My Security Profile
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Personal trustee identity, registered Ed25519 public verification fingerprint, authentication posture, and credential lifecycle controls.
        </p>
      </div>

      {message && (
        <div
          className={`rounded-md border px-4 py-3 text-xs font-medium ${
            message.tone === 'pass'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
              : 'border-red-200 bg-red-50 text-red-800'
          }`}
        >
          {message.text}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2 rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <div>
              <div className="font-mono text-base font-semibold text-slate-900">
                {profile.code} · {profile.name}
              </div>
              <div className="text-xs text-slate-500">
                {profile.role} · {profile.email}
              </div>
            </div>
            <StatusBadge
              label={profile.status === 'active' ? 'ACTIVE TRUSTEE' : 'REVOKED'}
              tone={profile.status === 'active' ? 'pass' : 'fail'}
            />
          </div>

          <dl className="grid grid-cols-1 gap-4 text-xs sm:grid-cols-2">
            <div>
              <dt className="text-slate-500">Registered Signing Key ID</dt>
              <dd className="mt-0.5 font-mono font-semibold text-slate-900">{profile.key_id}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Signing Key Status</dt>
              <dd className="mt-0.5 font-mono font-semibold text-slate-900">
                {profile.signing_key_status}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-slate-500">Ed25519 Public Key Fingerprint (SHA-256)</dt>
              <dd className="mt-0.5 break-all font-mono text-slate-800">{profile.key_fingerprint}</dd>
            </div>
            <div>
              <dt className="text-slate-500">MFA Posture</dt>
              <dd className="mt-0.5 font-mono text-slate-800">{profile.mfa_status}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Last Authentication</dt>
              <dd className="mt-0.5 font-mono text-slate-800">
                {profile.last_authenticated_at
                  ? new Date(profile.last_authenticated_at).toLocaleString()
                  : 'Current Session'}
              </dd>
            </div>
          </dl>

          <div className="border-t border-slate-100 pt-3">
            <div className="text-xs font-semibold text-slate-800">Assigned Examination Scope</div>
            <div className="mt-2 flex flex-wrap gap-2">
              {profile.assigned_exams.length === 0 ? (
                <span className="text-xs text-slate-500">No active examinations assigned.</span>
              ) : (
                profile.assigned_exams.map((ex) => (
                  <span
                    key={ex.id}
                    className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono text-xs text-slate-800"
                  >
                    {ex.code} ({ex.target_centres} centres)
                  </span>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Key Lifecycle Actions */}
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-4">
          <h2 className="text-sm font-semibold text-slate-900">Signing Key Controls</h2>
          <p className="text-xs text-slate-600">
            Private Ed25519 keys remain in the hardware/local keystore and are never exported over API or UI.
          </p>

          <button
            type="button"
            disabled={profile.status !== 'active' || busy !== null}
            onClick={() => void handleRotateKey()}
            className="inline-flex w-full items-center justify-center gap-2 rounded-md border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-45 cursor-pointer"
          >
            <KeyRound className="h-4 w-4" />
            {busy === 'rotate' ? 'Rotating Key...' : 'Rotate My Ed25519 Key'}
          </button>

          {!confirmRevoke ? (
            <button
              type="button"
              disabled={profile.status !== 'active' || busy !== null}
              onClick={() => setConfirmRevoke(true)}
              className="inline-flex w-full items-center justify-center gap-2 rounded-md border border-red-300 bg-red-50 px-4 py-2 text-xs font-semibold text-red-800 hover:bg-red-100 disabled:opacity-45 cursor-pointer"
            >
              <ShieldOff className="h-4 w-4" />
              Revoke My Trustee Credential
            </button>
          ) : (
            <div className="rounded-md border border-red-200 bg-red-50 p-3 space-y-2 text-xs text-red-900">
              <div className="font-semibold">Confirm permanent self-revocation?</div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={busy !== null}
                  onClick={() => void handleRevokeSelf()}
                  className="rounded bg-red-700 px-3 py-1.5 font-semibold text-white hover:bg-red-800 cursor-pointer"
                >
                  {busy === 'revoke' ? 'Revoking...' : 'Confirm Revoke'}
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmRevoke(false)}
                  className="rounded border border-slate-300 bg-white px-3 py-1.5 text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Personal Approval & Rejection History */}
      <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3">
        <h2 className="text-sm font-semibold text-slate-900">
          Personal Signing History ({profile.approval_history.length} Approvals ·{' '}
          {profile.rejection_history.length} Rejections)
        </h2>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-2.5">Decision</th>
                <th className="px-4 py-2.5">Request ID</th>
                <th className="px-4 py-2.5">Key ID</th>
                <th className="px-4 py-2.5">Signature Status</th>
                <th className="px-4 py-2.5">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {profile.approval_history.length === 0 && profile.rejection_history.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                    No personal approval or rejection signatures recorded yet.
                  </td>
                </tr>
              ) : (
                <>
                  {profile.approval_history.map((a) => (
                    <tr key={`app-${a.id}`}>
                      <td className="px-4 py-2.5">
                        <StatusBadge label="APPROVED" tone="pass" />
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-800">
                        Request #{a.release_request_id}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-600">{a.key_id}</td>
                      <td className="px-4 py-2.5 font-mono text-emerald-700">
                        {a.signature_verified ? 'Ed25519 Verified' : 'Unverified'}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                        {new Date(a.approved_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                  {profile.rejection_history.map((r) => (
                    <tr key={`rej-${r.id}`}>
                      <td className="px-4 py-2.5">
                        <StatusBadge label="REJECTED" tone="fail" />
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-800">
                        Request #{r.release_request_id}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-600">{r.key_id}</td>
                      <td className="px-4 py-2.5 text-slate-700">{r.reason}</td>
                      <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                        {new Date(r.rejected_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
