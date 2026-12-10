"use client";

import * as React from "react";
import { Eye, EyeOff, KeyRound, Lock, ShieldCheck, User } from "lucide-react";
import { cn } from "@/lib/utils";

export interface CleanMinimalSignInProps {
  title?: string;
  subtitle?: string;
  identifier: string;
  onIdentifierChange: (value: string) => void;
  password: string;
  onPasswordChange: (value: string) => void;
  totpCode?: string;
  onTotpCodeChange?: (value: string) => void;
  mfaRequired?: boolean;
  loading?: boolean;
  error?: string | null;
  notice?: string | null;
  submitLabel?: string;
  loadingLabel?: string;
  onSubmit: (e: React.FormEvent) => void;
  onForgotPassword?: () => void;
  forgotPasswordLabel?: string;
  footerText?: string;
  customBody?: React.ReactNode;
  className?: string;
}

export function CleanMinimalSignIn({
  title = "Sign in to Ghost Paper 2.0",
  subtitle = "Your assigned portal is determined automatically after authentication.",
  identifier,
  onIdentifierChange,
  password,
  onPasswordChange,
  totpCode = "",
  onTotpCodeChange,
  mfaRequired = false,
  loading = false,
  error = null,
  notice = null,
  submitLabel = "Authenticate & Enter Assigned Portal",
  loadingLabel = "Authenticating...",
  onSubmit,
  onForgotPassword,
  forgotPasswordLabel = "Forgot password?",
  footerText = "Public sign-up is disabled. Provisioned accounts only.",
  customBody,
  className,
}: CleanMinimalSignInProps) {
  const [showPassword, setShowPassword] = React.useState(false);

  return (
    <div
      className={cn(
        "w-full max-w-[420px] rounded-xl border border-border bg-card p-7 sm:p-8 text-card-foreground shadow-sm",
        className,
      )}
    >
      <div className="flex flex-col items-center text-center">
        <div className="mb-4 flex h-11 w-11 items-center justify-center rounded-lg border border-border bg-muted text-foreground">
          <Lock className="h-5 w-5" aria-hidden="true" />
        </div>
        <h2 className="text-xl font-semibold tracking-tight text-foreground">
          {title}
        </h2>
        <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
          {subtitle}
        </p>
      </div>

      {notice && (
        <div className="mt-5 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-700 dark:text-emerald-300 break-all">
          {notice}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mt-5 rounded-lg border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive"
        >
          {error}
        </div>
      )}

      {customBody ? (
        customBody
      ) : (
        <form onSubmit={onSubmit} className="mt-6 space-y-4">
          <div>
            <label
              htmlFor="login-identifier"
              className="block text-xs font-medium text-foreground"
            >
              Username or Email Address
            </label>
            <div className="relative mt-1.5">
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground">
                <User className="h-4 w-4" aria-hidden="true" />
              </span>
              <input
                id="login-identifier"
                type="text"
                autoComplete="username"
                value={identifier}
                onChange={(e) => onIdentifierChange(e.target.value)}
                placeholder="username or email@ghostpaper.exam"
                className="gp-input w-full py-2.5 pl-9 pr-3 text-sm"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label
                htmlFor="login-password"
                className="block text-xs font-medium text-foreground"
              >
                Password
              </label>
              {onForgotPassword && (
                <button
                  type="button"
                  onClick={onForgotPassword}
                  className="text-xs font-medium text-foreground/80 hover:text-foreground hover:underline cursor-pointer"
                >
                  {forgotPasswordLabel}
                </button>
              )}
            </div>
            <div className="relative mt-1.5">
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground">
                <Lock className="h-4 w-4" aria-hidden="true" />
              </span>
              <input
                id="login-password"
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                value={password}
                onChange={(e) => onPasswordChange(e.target.value)}
                placeholder="Enter your account password"
                className="gp-input w-full py-2.5 pl-9 pr-10 text-sm"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-accent-foreground cursor-pointer"
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" />
                ) : (
                  <Eye className="h-4 w-4" />
                )}
              </button>
            </div>
          </div>

          {mfaRequired && onTotpCodeChange && (
            <div>
              <label
                htmlFor="login-totp"
                className="block text-xs font-medium text-foreground"
              >
                6-Digit Authenticator Code (MFA)
              </label>
              <div className="relative mt-1.5">
                <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground">
                  <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                </span>
                <input
                  id="login-totp"
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  value={totpCode}
                  onChange={(e) => onTotpCodeChange(e.target.value)}
                  placeholder="000000"
                  className="gp-input w-full py-2.5 pl-9 pr-3 font-mono text-sm tracking-widest"
                />
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="gp-btn-primary mt-2 w-full py-2.5 px-4 text-xs font-medium shadow-xs cursor-pointer"
          >
            <KeyRound className="h-4 w-4" aria-hidden="true" />
            {loading ? loadingLabel : submitLabel}
          </button>

          {footerText && (
            <div className="border-t border-border pt-4 text-center text-[11px] text-muted-foreground">
              {footerText}
            </div>
          )}
        </form>
      )}
    </div>
  );
}
