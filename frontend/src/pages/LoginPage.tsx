import { useState } from 'react';
import { RefreshCw, ShieldCheck } from 'lucide-react';
import { Link } from 'react-router-dom';
import { CleanMinimalSignIn } from '@/components/ui/clean-minimal-sign-in';
import { ThemeToggle } from '@/components/ui/theme-toggle';
import { authApi } from '../api/authClient';
import type { AuthSessionState } from '../types/rbac';

interface LoginPageProps {
  onAuthenticated: (session: AuthSessionState, portalPrefix: string) => void;
}

export function LoginPage({ onAuthenticated }: LoginPageProps) {
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [totpCode, setTotpCode] = useState('');
  const [mfaRequired, setMfaRequired] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Password reset workflow
  const [resetMode, setResetMode] = useState(false);
  const [resetIdentifier, setResetIdentifier] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [resetStep, setResetStep] = useState<'request' | 'confirm'>('request');
  const [resetMessage, setResetMessage] = useState<string | null>(null);

  const showDevNotice =
    Boolean((import.meta as ImportMeta & { env?: { DEV?: boolean } }).env?.DEV) ||
    (typeof window !== 'undefined' &&
      (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1'));

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    if (!identifier.trim() || !password) {
      setError('Enter your username or email and password.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await authApi.login(
        identifier.trim(),
        password,
        mfaRequired ? totpCode.trim() : undefined,
      );
      onAuthenticated(
        {
          accessToken: res.access_token,
          expiresAt: res.expires_at,
          user: res.user,
        },
        res.portal_prefix,
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Authentication failed.';
      if (msg.startsWith('MFA_REQUIRED')) {
        setMfaRequired(true);
        setError('Multi-factor authentication is enabled on this account. Enter your 6-digit TOTP code.');
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  }

  async function handleRequestReset(e: React.FormEvent) {
    e.preventDefault();
    if (!resetIdentifier.trim()) return;
    setLoading(true);
    setError(null);
    setResetMessage(null);
    try {
      const res = await authApi.requestPasswordReset(resetIdentifier.trim());
      setResetMessage(
        res.dev_reset_token
          ? `${res.message} Development reset token: ${res.dev_reset_token}`
          : res.message,
      );
      if (res.dev_reset_token) {
        setResetToken(res.dev_reset_token);
      }
      setResetStep('confirm');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Reset request failed.');
    } finally {
      setLoading(false);
    }
  }

  async function handleConfirmReset(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await authApi.confirmPasswordReset(resetToken.trim(), newPassword);
      setResetMessage(`Password updated for ${res.username}. Sign in with your new password.`);
      setResetMode(false);
      setResetStep('request');
      setIdentifier(res.username);
      setPassword('');
      setNewPassword('');
      setResetToken('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to confirm password reset.');
    } finally {
      setLoading(false);
    }
  }

  const resetBody = resetMode ? (
    resetStep === 'request' ? (
      <form onSubmit={(e) => void handleRequestReset(e)} className="mt-6 space-y-4">
        <div>
          <label htmlFor="reset-identifier" className="block text-xs font-medium text-foreground">
            Account Username or Email
          </label>
          <input
            id="reset-identifier"
            type="text"
            value={resetIdentifier}
            onChange={(e) => setResetIdentifier(e.target.value)}
            placeholder="username or email@ghostpaper.exam"
            className="gp-input mt-1.5 w-full px-3 py-2.5 text-sm"
          />
        </div>
        <button
          type="submit"
          disabled={loading}
          className="gp-btn-primary w-full py-2.5 px-4 text-xs font-medium cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          {loading ? 'Requesting Token...' : 'Request Password Reset Token'}
        </button>
        <button
          type="button"
          onClick={() => {
            setResetMode(false);
            setError(null);
          }}
          className="w-full text-center text-xs font-medium text-muted-foreground hover:text-foreground hover:underline cursor-pointer"
        >
          Back to Sign In
        </button>
      </form>
    ) : (
      <form onSubmit={(e) => void handleConfirmReset(e)} className="mt-6 space-y-4">
        <div>
          <label htmlFor="reset-token" className="block text-xs font-medium text-foreground">
            Reset Token
          </label>
          <input
            id="reset-token"
            type="text"
            value={resetToken}
            onChange={(e) => setResetToken(e.target.value)}
            className="gp-input mt-1.5 w-full px-3 py-2.5 font-mono text-xs"
          />
        </div>
        <div>
          <label htmlFor="reset-new-pw" className="block text-xs font-medium text-foreground">
            New Password (minimum 8 characters)
          </label>
          <input
            id="reset-new-pw"
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            className="gp-input mt-1.5 w-full px-3 py-2.5 text-sm"
          />
        </div>
        <button
          type="submit"
          disabled={loading}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-700 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-55 cursor-pointer"
        >
          {loading ? 'Updating Password...' : 'Confirm Password Update'}
        </button>
        <button
          type="button"
          onClick={() => {
            setResetMode(false);
            setResetStep('request');
            setError(null);
          }}
          className="w-full text-center text-xs font-medium text-muted-foreground hover:text-foreground hover:underline cursor-pointer"
        >
          Cancel
        </button>
      </form>
    )
  ) : undefined;

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col lg:grid lg:grid-cols-12">
      {/* Left institutional architecture panel */}
      <aside className="flex flex-col justify-between border-b border-border bg-card px-6 py-8 sm:px-10 lg:col-span-5 lg:border-b-0 lg:border-r lg:p-12">
        <div>
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-border bg-muted text-foreground">
                <ShieldCheck className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <div className="text-base font-semibold tracking-tight text-foreground">
                  Ghost Paper 2.0
                </div>
                <div className="font-mono text-[11px] font-medium tracking-wide text-muted-foreground">
                  EXAMINATION SECURITY PLATFORM
                </div>
              </div>
            </div>
            <ThemeToggle />
          </div>

          <h1 className="mt-8 text-2xl font-semibold tracking-tight leading-snug text-foreground lg:mt-12">
            Zero-Trust Multi-Portal Access Control
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
            Unified authentication gateway with server-enforced role resolution, centre isolation, setter question ownership, and independent 3-of-5 trustee release governance.
          </p>

          <dl className="mt-8 space-y-3 border-t border-border pt-6 text-xs">
            <div className="flex items-center justify-between gap-4">
              <dt className="text-muted-foreground">Role Enforcement</dt>
              <dd className="font-mono font-medium text-foreground text-right">
                Server-Side Default Deny
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-muted-foreground">Portal Routing</dt>
              <dd className="font-mono text-foreground text-right">
                Automatic Post-Auth Redirect
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-muted-foreground">Public Registration</dt>
              <dd className="font-mono text-amber-700 dark:text-amber-400 text-right">
                Disabled (Provisioned Only)
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-muted-foreground">Cryptographic Custody</dt>
              <dd className="font-mono text-foreground text-right">
                AES-256-GCM · HKDF · Ed25519
              </dd>
            </div>
          </dl>
        </div>

        {showDevNotice && (
          <div className="mt-8 rounded-xl border border-border bg-muted/60 p-4 text-xs text-muted-foreground">
            <div className="font-semibold text-foreground">Local Development Credentials</div>
            <p className="mt-1 leading-relaxed text-muted-foreground">
              Development portal demo accounts are written exclusively to the Git-ignored local inventory at{' '}
              <code className="font-mono text-foreground">backend/secrets/dev_portal_accounts.txt</code>.
            </p>
          </div>
        )}
      </aside>

      {/* Right clean-minimal sign-in card */}
      <main className="flex flex-1 flex-col items-center justify-center gap-4 px-4 py-10 sm:px-8 lg:col-span-7">
        <CleanMinimalSignIn
          title={resetMode ? 'Account Password Reset' : 'Sign in to Ghost Paper 2.0'}
          subtitle={
            resetMode
              ? 'Request a reset token or confirm a new password for your provisioned account.'
              : 'Your assigned portal is determined automatically after authentication.'
          }
          identifier={identifier}
          onIdentifierChange={setIdentifier}
          password={password}
          onPasswordChange={setPassword}
          totpCode={totpCode}
          onTotpCodeChange={setTotpCode}
          mfaRequired={mfaRequired}
          loading={loading}
          error={error}
          notice={resetMessage}
          onSubmit={(e) => void handleLogin(e)}
          onForgotPassword={() => {
            setResetMode(true);
            setError(null);
            setResetMessage(null);
          }}
          forgotPasswordLabel="Forgot password?"
          customBody={resetBody}
        />
        <Link
          to="/whistleblower"
          className="text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
        >
          Report a suspected leak anonymously (Whistleblower Portal)
        </Link>
      </main>
    </div>
  );
}
