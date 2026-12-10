import { useState } from 'react';
import { KeyRound, Lock, RefreshCw, ShieldCheck } from 'lucide-react';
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

  return (
    <div className="min-h-screen bg-[#0D1B2A] text-slate-100 lg:grid lg:grid-cols-12">
      {/* Left institutional architecture summary */}
      <div className="hidden lg:col-span-5 lg:flex lg:flex-col lg:justify-between lg:border-r lg:border-white/10 lg:p-10">
        <div>
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-emerald-400/35 bg-emerald-500/15 text-emerald-300">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <div className="text-lg font-semibold tracking-tight text-white">Ghost Paper 2.0</div>
              <div className="font-mono text-xs text-emerald-300">EXAMINATION SECURITY PLATFORM</div>
            </div>
          </div>

          <h1 className="mt-10 text-2xl font-semibold leading-snug text-white">
            Zero-Trust Multi-Portal Access Control
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-slate-300">
            Single authentication entry point with server-enforced role resolution, centre isolation, setter question ownership, and independent 3-of-5 trustee release governance.
          </p>

          <dl className="mt-8 space-y-3 border-t border-white/10 pt-6 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-400">Role Enforcement</dt>
              <dd className="font-mono text-emerald-300">Server-Side Default Deny</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-400">Portal Routing</dt>
              <dd className="font-mono text-slate-200">Automatic Post-Auth Redirect</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-400">Public Registration</dt>
              <dd className="font-mono text-amber-300">Disabled (Provisioned Only)</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-400">Cryptographic Custody</dt>
              <dd className="font-mono text-slate-200">AES-256-GCM · HKDF · Ed25519</dd>
            </div>
          </dl>
        </div>

        <div className="rounded-lg border border-white/10 bg-white/5 p-4 text-xs text-slate-300">
          <div className="font-semibold text-white">Local Development Credentials</div>
          <p className="mt-1 text-slate-400">
            Development portal demo accounts are written exclusively to the Git-ignored local inventory at{' '}
            <code className="font-mono text-emerald-300">backend/secrets/dev_portal_accounts.txt</code>.
          </p>
        </div>
      </div>

      {/* Right login card */}
      <div className="flex items-center justify-center px-4 py-10 lg:col-span-7">
        <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-7 text-slate-900 shadow-2xl">
          <div className="flex items-center gap-2.5 border-b border-slate-100 pb-4">
            <div className="flex h-9 w-9 items-center justify-center rounded-md bg-[#0D1B2A] text-emerald-300">
              <Lock className="h-4.5 w-4.5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                {resetMode ? 'Account Password Reset' : 'Sign In to Ghost Paper 2.0'}
              </h2>
              <p className="font-mono text-[11px] text-slate-500">
                ROLE ASSIGNED AUTOMATICALLY BY SERVER SESSION
              </p>
            </div>
          </div>

          {resetMessage && (
            <div className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-xs text-emerald-900 break-all">
              {resetMessage}
            </div>
          )}

          {error && (
            <div className="mt-4 rounded-md border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-800">
              {error}
            </div>
          )}

          {!resetMode ? (
            <form onSubmit={(e) => void handleLogin(e)} className="mt-5 space-y-4">
              <div>
                <label htmlFor="login-identifier" className="block text-xs font-medium text-slate-700">
                  Username or Email Address
                </label>
                <input
                  id="login-identifier"
                  type="text"
                  autoComplete="username"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="username or email@ghostpaper.exam"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-[#0D1B2A] focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="login-password" className="block text-xs font-medium text-slate-700">
                  Password
                </label>
                <input
                  id="login-password"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your account password"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-[#0D1B2A] focus:outline-none"
                />
              </div>

              {mfaRequired && (
                <div>
                  <label htmlFor="login-totp" className="block text-xs font-medium text-slate-700">
                    6-Digit Authenticator Code (MFA)
                  </label>
                  <input
                    id="login-totp"
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value)}
                    placeholder="000000"
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm tracking-widest text-slate-900 focus:border-[#0D1B2A] focus:outline-none"
                  />
                </div>
              )}

              <button
                type="submit"
                disabled={loading}
                className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#0D1B2A] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#192E47] disabled:opacity-50 cursor-pointer"
              >
                <KeyRound className="h-4 w-4" />
                {loading ? 'Authenticating...' : 'Authenticate & Enter Assigned Portal'}
              </button>

              <div className="flex items-center justify-between border-t border-slate-100 pt-3 text-xs">
                <span className="text-slate-500">Public sign-up is disabled.</span>
                <button
                  type="button"
                  onClick={() => {
                    setResetMode(true);
                    setError(null);
                    setResetMessage(null);
                  }}
                  className="font-medium text-[#0D1B2A] hover:underline cursor-pointer"
                >
                  Reset Password
                </button>
              </div>
            </form>
          ) : resetStep === 'request' ? (
            <form onSubmit={(e) => void handleRequestReset(e)} className="mt-5 space-y-4">
              <div>
                <label htmlFor="reset-identifier" className="block text-xs font-medium text-slate-700">
                  Account Username or Email
                </label>
                <input
                  id="reset-identifier"
                  type="text"
                  value={resetIdentifier}
                  onChange={(e) => setResetIdentifier(e.target.value)}
                  placeholder="username or email@ghostpaper.exam"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-[#0D1B2A] focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#0D1B2A] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#192E47] cursor-pointer"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Request Password Reset Token
              </button>
              <button
                type="button"
                onClick={() => setResetMode(false)}
                className="w-full text-center text-xs font-medium text-slate-600 hover:underline cursor-pointer"
              >
                Back to Login
              </button>
            </form>
          ) : (
            <form onSubmit={(e) => void handleConfirmReset(e)} className="mt-5 space-y-4">
              <div>
                <label htmlFor="reset-token" className="block text-xs font-medium text-slate-700">
                  Reset Token
                </label>
                <input
                  id="reset-token"
                  type="text"
                  value={resetToken}
                  onChange={(e) => setResetToken(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#0D1B2A] focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="reset-new-pw" className="block text-xs font-medium text-slate-700">
                  New Password (minimum 8 characters)
                </label>
                <input
                  id="reset-new-pw"
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-[#0D1B2A] focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-emerald-700 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-800 cursor-pointer"
              >
                Confirm Password Update
              </button>
              <button
                type="button"
                onClick={() => {
                  setResetMode(false);
                  setResetStep('request');
                }}
                className="w-full text-center text-xs font-medium text-slate-600 hover:underline cursor-pointer"
              >
                Cancel
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
