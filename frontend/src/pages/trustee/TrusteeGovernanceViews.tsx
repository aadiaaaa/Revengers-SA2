import { useCallback, useEffect, useState } from 'react';
import { KeyRound, RefreshCw, Search, ShieldOff } from 'lucide-react';
import { trusteeApi } from '../../api/trusteeClient';
import { ConfirmActionDialog } from '../../components/ConfirmActionDialog';
import { StatusBadge } from '@/components/ui/status-badge';
import { CorbelPageHeader, CorbelSegmentedControl } from '@/components/ui/corbel-kit';
import {
  NotificationsMenu,
  type NotificationMenuItem,
} from '@/components/ui/notifications-menu';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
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
      <CorbelPageHeader
        eyebrow="Append-Only Ledger"
        title="Cryptographic Audit Trail"
        description="Chronological, append-only ledger of release requests, trustee signatures, Merkle verifications, token issuance, and package checks."
        actions={
          <button
            type="button"
            onClick={() => void loadAudit()}
            className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Log
          </button>
        }
      />

      <div className="gp-card flex flex-wrap items-center justify-between gap-3 p-4">
        <CorbelSegmentedControl
          ariaLabel="Filter audit events by outcome"
          size="sm"
          value={outcome}
          onChange={setOutcome}
          items={[
            { id: 'all', label: 'All Events' },
            { id: 'verified', label: 'Verified' },
            { id: 'failed', label: 'Failed' },
          ]}
        />
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by actor, event type..."
            aria-label="Search audit events"
            className="gp-input w-64 py-1.5 pl-8 pr-3 text-xs"
          />
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {error}
        </div>
      )}

      <div className="gp-card overflow-hidden">
        <Table containerClassName="max-h-[560px] overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Event ID</TableHead>
              <TableHead>Actor</TableHead>
              <TableHead>Event Type</TableHead>
              <TableHead>Context / Mode</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Timestamp</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading && records.length === 0 ? (
              <TableRow>
                <TableCell colSpan={6} className="px-4 py-8 text-center text-muted-foreground">
                  Loading tamper-evident audit records...
                </TableCell>
              </TableRow>
            ) : records.length === 0 ? (
              <TableRow>
                <TableCell colSpan={6} className="px-4 py-8 text-center text-muted-foreground">
                  No matching audit records found.
                </TableCell>
              </TableRow>
            ) : (
              records.map((rec) => (
                <TableRow key={`${rec.source}-${rec.id}`}>
                  <TableCell className="font-mono text-foreground/90">{rec.event_id}</TableCell>
                  <TableCell className="font-mono text-muted-foreground">{rec.actor}</TableCell>
                  <TableCell className="font-mono font-medium text-foreground">
                    {rec.event_type}
                  </TableCell>
                  <TableCell className="font-mono text-[11px] text-muted-foreground">
                    {rec.mode}
                  </TableCell>
                  <TableCell>
                    <StatusBadge
                      size="sm"
                      status={rec.verification_status === 'verified' ? 'success' : 'failed'}
                      label={rec.verification_status.toUpperCase()}
                    />
                  </TableCell>
                  <TableCell className="font-mono text-[11px] text-muted-foreground">
                    {new Date(rec.timestamp).toLocaleString()}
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
      <CorbelPageHeader
        eyebrow="Anomaly & Telemetry Monitor"
        title="Security Alerts & Anomaly Monitor"
        description="Read-only cryptographic anomalies detected across signature checks, replay gates, Merkle commitments, and package digests."
        actions={
          <button
            type="button"
            onClick={() => void loadAlerts()}
            className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Alerts
          </button>
        }
      />

      <div className="gp-card flex items-center justify-between p-4">
        <CorbelSegmentedControl
          ariaLabel="Filter security alerts by severity"
          size="sm"
          value={severity}
          onChange={setSeverity}
          items={[
            { id: 'all', label: 'All Severities' },
            { id: 'critical', label: 'Critical' },
            { id: 'high', label: 'High' },
            { id: 'medium', label: 'Medium' },
          ]}
        />
      </div>

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {error}
        </div>
      )}

      {loading && alerts.length === 0 ? (
        <div className="h-36 animate-pulse rounded-xl border border-border bg-card" />
      ) : (
        <NotificationsMenu
          title={`Security Alerts & Anomaly Feed (${alerts.length})`}
          emptyText="No open cryptographic anomalies or unauthorized release attempts recorded."
          notifications={alerts.map<NotificationMenuItem>((alert) => ({
            id: alert.id,
            category: 'alert',
            user: {
              name: alert.alert_type,
              fallback: alert.severity.slice(0, 2).toUpperCase(),
            },
            action: alert.title,
            target: [
              alert.exam_id ? `Exam #${alert.exam_id}` : null,
              alert.release_request_id ? `Request #${alert.release_request_id}` : null,
              alert.centre_id ? `Centre #${alert.centre_id}` : null,
            ]
              .filter(Boolean)
              .join(' · ') || undefined,
            content: alert.description,
            timestamp: new Date(alert.timestamp).toLocaleString(),
            isRead: alert.investigation_status !== 'open',
            severity:
              alert.severity === 'critical' ||
              alert.severity === 'high' ||
              alert.severity === 'medium'
                ? alert.severity
                : 'info',
          }))}
        />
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
  const [confirmProfileAction, setConfirmProfileAction] = useState<'rotate' | 'revoke' | null>(null);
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
      <CorbelPageHeader
        eyebrow="Identity & Key Custody"
        title="My Security Profile"
        description="Personal trustee identity, registered Ed25519 public verification fingerprint, authentication posture, and credential lifecycle controls."
      />

      {message && (
        <div
          className={`rounded-lg border px-4 py-3 text-xs font-medium ${
            message.tone === 'pass'
              ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
              : 'border-destructive/30 bg-destructive/10 text-destructive'
          }`}
        >
          {message.text}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2 gp-card p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-border/70 pb-3">
            <div>
              <div className="font-mono text-base font-semibold text-foreground">
                {profile.code} · {profile.name}
              </div>
              <div className="text-xs text-muted-foreground">
                {profile.role} · {profile.email}
              </div>
            </div>
            <StatusBadge
              status={profile.status === 'active' ? 'success' : 'failed'}
              label={profile.status === 'active' ? 'ACTIVE TRUSTEE' : 'REVOKED'}
            />
          </div>

          <dl className="grid grid-cols-1 gap-4 text-xs sm:grid-cols-2">
            <div>
              <dt className="text-muted-foreground">Registered Signing Key ID</dt>
              <dd className="mt-0.5 font-mono font-semibold text-foreground">{profile.key_id}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Signing Key Status</dt>
              <dd className="mt-0.5 font-mono font-semibold text-foreground">
                {profile.signing_key_status}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-muted-foreground">Ed25519 Public Key Fingerprint (SHA-256)</dt>
              <dd className="mt-0.5 break-all font-mono text-foreground/90">{profile.key_fingerprint}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">MFA Posture</dt>
              <dd className="mt-0.5 font-mono text-foreground/90">{profile.mfa_status}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Last Authentication</dt>
              <dd className="mt-0.5 font-mono text-foreground/90">
                {profile.last_authenticated_at
                  ? new Date(profile.last_authenticated_at).toLocaleString()
                  : 'Current Session'}
              </dd>
            </div>
          </dl>

          <div className="border-t border-border/70 pt-3">
            <div className="text-xs font-semibold text-foreground">Assigned Examination Scope</div>
            <div className="mt-2 flex flex-wrap gap-2">
              {profile.assigned_exams.length === 0 ? (
                <span className="text-xs text-muted-foreground">No active examinations assigned.</span>
              ) : (
                profile.assigned_exams.map((ex) => (
                  <span
                    key={ex.id}
                    className="rounded-md border border-border bg-muted/60 px-2.5 py-1 font-mono text-xs text-foreground/90"
                  >
                    {ex.code} ({ex.target_centres} centres)
                  </span>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Key Lifecycle Actions */}
        <div className="gp-card p-5 space-y-4">
          <h2 className="text-sm font-semibold text-foreground">Signing Key Controls</h2>
          <p className="text-xs text-muted-foreground">
            Private Ed25519 keys remain in the hardware/local keystore and are never exported over API or UI.
          </p>

          <button
            type="button"
            disabled={profile.status !== 'active' || busy !== null}
            onClick={() => setConfirmProfileAction('rotate')}
            className="gp-btn-secondary w-full px-4 py-2 text-xs disabled:opacity-45 cursor-pointer"
          >
            <KeyRound className="h-4 w-4" />
            {busy === 'rotate' ? 'Rotating Key...' : 'Rotate My Ed25519 Key'}
          </button>

          <button
            type="button"
            disabled={profile.status !== 'active' || busy !== null}
            onClick={() => setConfirmProfileAction('revoke')}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-destructive/35 bg-destructive/10 px-4 py-2 text-xs font-semibold text-destructive hover:bg-red-100 disabled:opacity-45 cursor-pointer"
          >
            <ShieldOff className="h-4 w-4" />
            Revoke My Trustee Credential
          </button>
        </div>
      </div>

      <ConfirmActionDialog
        open={Boolean(confirmProfileAction)}
        onOpenChange={(open) => !open && setConfirmProfileAction(null)}
        title={
          confirmProfileAction === 'rotate'
            ? 'Rotate your Ed25519 signing key?'
            : 'Revoke your trustee signing credential?'
        }
        description={
          confirmProfileAction === 'rotate'
            ? `This generates a fresh Ed25519 key pair for ${profile.code} and updates your active verification Key ID.`
            : `Self-revocation permanently deactivates ${profile.code}. Further approvals or rejections using your credential will be blocked.`
        }
        confirmLabel={confirmProfileAction === 'rotate' ? 'Rotate Key' : 'Confirm Revoke'}
        tone={confirmProfileAction === 'revoke' ? 'destructive' : 'default'}
        busy={busy !== null}
        onConfirm={async () => {
          if (confirmProfileAction === 'rotate') {
            await handleRotateKey();
          } else if (confirmProfileAction === 'revoke') {
            await handleRevokeSelf();
          }
        }}
      />

      {/* Personal Approval & Rejection History */}
      <div className="gp-card p-5 space-y-3">
        <h2 className="text-sm font-semibold text-foreground">
          Personal Signing History ({profile.approval_history.length} Approvals ·{' '}
          {profile.rejection_history.length} Rejections)
        </h2>
        <Table containerClassName="max-h-80 overflow-y-auto rounded-lg border border-border" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Decision</TableHead>
              <TableHead>Request ID</TableHead>
              <TableHead>Key ID</TableHead>
              <TableHead>Signature Status</TableHead>
              <TableHead>Timestamp</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {profile.approval_history.length === 0 && profile.rejection_history.length === 0 ? (
              <TableRow>
                <TableCell colSpan={5} className="px-4 py-6 text-center text-muted-foreground">
                  No personal approval or rejection signatures recorded yet.
                </TableCell>
              </TableRow>
            ) : (
              <>
                {profile.approval_history.map((a) => (
                  <TableRow key={`app-${a.id}`}>
                    <TableCell>
                      <StatusBadge size="sm" status="success" label="APPROVED" />
                    </TableCell>
                    <TableCell className="font-mono text-foreground">
                      Request #{a.release_request_id}
                    </TableCell>
                    <TableCell className="font-mono text-muted-foreground">{a.key_id}</TableCell>
                    <TableCell className="font-mono text-emerald-700 dark:text-emerald-400">
                      {a.signature_verified ? 'Ed25519 Verified' : 'Unverified'}
                    </TableCell>
                    <TableCell className="font-mono text-[11px] text-muted-foreground">
                      {new Date(a.approved_at).toLocaleString()}
                    </TableCell>
                  </TableRow>
                ))}
                {profile.rejection_history.map((r) => (
                  <TableRow key={`rej-${r.id}`}>
                    <TableCell>
                      <StatusBadge size="sm" status="failed" label="REJECTED" />
                    </TableCell>
                    <TableCell className="font-mono text-foreground">
                      Request #{r.release_request_id}
                    </TableCell>
                    <TableCell className="font-mono text-muted-foreground">{r.key_id}</TableCell>
                    <TableCell className="text-foreground/90">{r.reason}</TableCell>
                    <TableCell className="font-mono text-[11px] text-muted-foreground">
                      {new Date(r.rejected_at).toLocaleString()}
                    </TableCell>
                  </TableRow>
                ))}
              </>
            )}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
