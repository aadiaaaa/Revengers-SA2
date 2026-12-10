import { useState } from 'react';
import { KeyRound, ShieldCheck, ShieldOff } from 'lucide-react';
import { authApi } from '../api/authClient';
import { StatusBadge } from '@/components/ui/status-badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { AuthenticatedUser } from '../types/rbac';

interface AccountProfileViewProps {
  user: AuthenticatedUser;
  onUserUpdated: () => Promise<void>;
}

export function AccountProfileView({ user, onUserUpdated }: AccountProfileViewProps) {
  const [currentPw, setCurrentPw] = useState('');
  const [newPw, setNewPw] = useState('');
  const [pwMsg, setPwMsg] = useState<{ tone: 'pass' | 'fail'; text: string } | null>(null);

  const [mfaSetup, setMfaSetup] = useState<{
    secret_b32: string;
    provisioning_uri: string;
    dev_sample_code?: string | null;
  } | null>(null);
  const [totpCode, setTotpCode] = useState('');
  const [mfaMsg, setMfaMsg] = useState<{ tone: 'pass' | 'fail'; text: string } | null>(null);

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwMsg(null);
    try {
      await authApi.changePassword(currentPw, newPw);
      setCurrentPw('');
      setNewPw('');
      setPwMsg({ tone: 'pass', text: 'Password updated cleanly across your account.' });
      await onUserUpdated();
    } catch (err) {
      setPwMsg({
        tone: 'fail',
        text: err instanceof Error ? err.message : 'Failed to update password.',
      });
    }
  }

  async function handleSetupMfa() {
    setMfaMsg(null);
    try {
      const setup = await authApi.setupMfa();
      setMfaSetup(setup);
      if (setup.dev_sample_code) {
        setTotpCode(setup.dev_sample_code);
      }
    } catch (err) {
      setMfaMsg({ tone: 'fail', text: err instanceof Error ? err.message : 'MFA setup failed.' });
    }
  }

  async function handleEnableMfa() {
    setMfaMsg(null);
    try {
      await authApi.enableMfa(totpCode.trim());
      setMfaSetup(null);
      setTotpCode('');
      setMfaMsg({ tone: 'pass', text: 'TOTP Multi-Factor Authentication is now active.' });
      await onUserUpdated();
    } catch (err) {
      setMfaMsg({ tone: 'fail', text: err instanceof Error ? err.message : 'MFA activation failed.' });
    }
  }

  async function handleDisableMfa() {
    setMfaMsg(null);
    try {
      await authApi.disableMfa();
      setMfaMsg({ tone: 'pass', text: 'MFA disabled for this account.' });
      await onUserUpdated();
    } catch (err) {
      setMfaMsg({ tone: 'fail', text: err instanceof Error ? err.message : 'Failed to disable MFA.' });
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-foreground">
          Profile &amp; Security Settings
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Inspect your assigned role, effective default-deny permissions, password controls, and TOTP MFA status.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="gp-card p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div>
              <div className="text-base font-semibold text-foreground">{user.full_name}</div>
              <div className="font-mono text-xs text-muted-foreground">
                @{user.username} · {user.email}
              </div>
            </div>
            <StatusBadge
              status={user.status === 'active' ? 'success' : 'failed'}
              label={user.status.toUpperCase()}
            />
          </div>

          <dl className="grid grid-cols-2 gap-3 text-xs">
            <div>
              <dt className="text-muted-foreground">Assigned Role</dt>
              <dd className="mt-0.5 font-mono font-semibold text-foreground">{user.role_code}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Portal Scope</dt>
              <dd className="mt-0.5 font-mono text-foreground">
                {user.centre_code ?? user.setter_code ?? user.trustee_code ?? user.portal_prefix}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">MFA Posture</dt>
              <dd className="mt-0.5 font-mono text-foreground">
                {user.mfa_enabled ? 'TOTP Enabled' : 'Disabled'}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Last Login</dt>
              <dd className="mt-0.5 font-mono text-muted-foreground">
                {user.last_login_at ? new Date(user.last_login_at).toLocaleString() : 'Current Session'}
              </dd>
            </div>
          </dl>

          <div>
            <div className="text-xs font-medium text-muted-foreground">
              Effective Permissions ({user.permissions.length})
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {user.permissions.map((perm) => (
                <span
                  key={perm}
                  className="rounded-md border border-border bg-muted/60 px-2 py-0.5 font-mono text-[11px] text-foreground"
                >
                  {perm}
                </span>
              ))}
            </div>
          </div>
        </div>

        <div className="space-y-6">
          {/* Password Update */}
          <form
            onSubmit={(e) => void handleChangePassword(e)}
            className="gp-card p-5 space-y-3"
          >
            <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <KeyRound className="h-4 w-4 text-foreground" />
              Update Account Password
            </h2>
            {pwMsg && (
              <div
                className={`rounded-lg border px-3 py-2 text-xs ${
                  pwMsg.tone === 'pass'
                    ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                    : 'border-destructive/30 bg-destructive/10 text-destructive'
                }`}
              >
                {pwMsg.text}
              </div>
            )}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <input
                type="password"
                value={currentPw}
                onChange={(e) => setCurrentPw(e.target.value)}
                placeholder="Current password"
                className="gp-input px-3 py-2 text-xs"
              />
              <input
                type="password"
                value={newPw}
                onChange={(e) => setNewPw(e.target.value)}
                placeholder="New password (min 8 chars)"
                className="gp-input px-3 py-2 text-xs"
              />
            </div>
            <button
              type="submit"
              className="gp-btn-primary px-4 py-2 text-xs cursor-pointer"
            >
              Update Password
            </button>
          </form>

          {/* TOTP MFA */}
          <div className="gp-card p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
                <ShieldCheck className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                Multi-Factor Authentication (TOTP)
              </h2>
              <StatusBadge
                size="sm"
                status={user.mfa_enabled ? 'success' : 'pending'}
                label={user.mfa_enabled ? 'ENABLED' : 'OPTIONAL'}
              />
            </div>

            {mfaMsg && (
              <div
                className={`rounded border px-3 py-2 text-xs ${
                  mfaMsg.tone === 'pass'
                    ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                    : 'border-destructive/30 bg-destructive/10 text-destructive'
                }`}
              >
                {mfaMsg.text}
              </div>
            )}

            {user.mfa_enabled ? (
              <button
                type="button"
                onClick={() => void handleDisableMfa()}
                className="inline-flex items-center gap-1.5 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive hover:bg-destructive/20 cursor-pointer"
              >
                <ShieldOff className="h-3.5 w-3.5" />
                Disable MFA
              </button>
            ) : mfaSetup ? (
              <div className="space-y-2 rounded-lg border border-border bg-muted/60 p-3 text-xs">
                <div className="font-mono text-foreground">Secret Key: {mfaSetup.secret_b32}</div>
                {mfaSetup.dev_sample_code && (
                  <div className="font-mono text-emerald-700 dark:text-emerald-400">
                    Current Dev TOTP Code: {mfaSetup.dev_sample_code}
                  </div>
                )}
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value)}
                    placeholder="Enter 6-digit code"
                    className="gp-input w-36 px-2.5 py-1.5 font-mono text-xs"
                  />
                  <button
                    type="button"
                    onClick={() => void handleEnableMfa()}
                    className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 cursor-pointer"
                  >
                    Verify &amp; Enable
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => void handleSetupMfa()}
                className="gp-btn-secondary px-4 py-2 text-xs cursor-pointer"
              >
                Configure TOTP Authenticator
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Personal Activity History */}
      {user.activity && user.activity.length > 0 && (
        <div className="gp-card p-5 space-y-3">
          <h2 className="text-sm font-semibold text-foreground">Recent Account Activity</h2>
          <Table containerClassName="max-h-72 overflow-y-auto rounded-lg border border-border" className="text-xs">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="h-9 px-3 py-2">Action</TableHead>
                <TableHead className="h-9 px-3 py-2">Resource</TableHead>
                <TableHead className="h-9 px-3 py-2">Outcome</TableHead>
                <TableHead className="h-9 px-3 py-2">Timestamp</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {user.activity.map((act) => (
                <TableRow key={act.id}>
                  <TableCell className="px-3 py-2 font-mono text-foreground">{act.action}</TableCell>
                  <TableCell className="px-3 py-2 font-mono text-muted-foreground">{act.resource_type}</TableCell>
                  <TableCell className="px-3 py-2">
                    <StatusBadge
                      size="sm"
                      status={act.outcome === 'success' ? 'success' : 'failed'}
                      label={act.outcome.toUpperCase()}
                    />
                  </TableCell>
                  <TableCell className="px-3 py-2 font-mono text-[11px] text-muted-foreground">
                    {new Date(act.created_at).toLocaleString()}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
