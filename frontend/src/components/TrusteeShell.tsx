import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Building2,
  ClipboardCheck,
  FileCheck2,
  KeyRound,
  LogOut,
  Menu,
  Radio,
  ScrollText,
  ShieldCheck,
  UserCheck,
  X,
} from 'lucide-react';
import type { DatabaseHealthState } from '../types/api';
import type { TrusteePortalProfile } from '../types/trustee';

interface TrusteeShellProps {
  children: React.ReactNode;
  profile: TrusteePortalProfile;
  openAlertsCount: number;
  dbState: DatabaseHealthState;
  onLogout: () => void;
}

const TRUSTEE_NAV_ITEMS = [
  { to: '/trustee/overview', label: 'Overview', icon: Activity },
  { to: '/trustee/requests', label: 'Release Requests', icon: FileCheck2 },
  { to: '/trustee/integrity', label: 'Integrity Verification', icon: ShieldCheck },
  { to: '/trustee/authorization', label: 'Trustee Authorization', icon: KeyRound },
  { to: '/trustee/centres', label: 'Centre Readiness', icon: Building2 },
  { to: '/trustee/monitoring', label: 'Release Monitoring', icon: Radio },
  { to: '/trustee/audit', label: 'Audit Trail', icon: ScrollText },
  { to: '/trustee/alerts', label: 'Security Alerts', icon: AlertTriangle },
  { to: '/trustee/profile', label: 'My Security Profile', icon: UserCheck },
];

export function TrusteeShell({
  children,
  profile,
  openAlertsCount,
  dbState,
  onLogout,
}: TrusteeShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const railContent = (
    <div className="flex h-full flex-col bg-[#0D1B2A] text-slate-100">
      <div className="flex h-14 items-center justify-between border-b border-white/10 px-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded border border-emerald-400/35 bg-emerald-500/15 text-emerald-300">
            <ClipboardCheck className="h-4.5 w-4.5" aria-hidden="true" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-white">Trustee Portal</div>
            <div className="font-mono text-[11px] text-emerald-300">ROLE: EXAM_TRUSTEE</div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="rounded p-1.5 text-slate-400 hover:bg-white/10 hover:text-white lg:hidden cursor-pointer"
          aria-label="Close navigation menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4" aria-label="Trustee Navigation">
        <div className="px-3 pb-2 text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
          Release Governance
        </div>
        <ul className="space-y-1">
          {TRUSTEE_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center justify-between gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-400 ${
                      isActive
                        ? 'bg-white/12 text-white shadow-xs'
                        : 'text-slate-300 hover:bg-white/6 hover:text-white'
                    }`
                  }
                >
                  <span className="flex items-center gap-3">
                    <Icon className="h-4 w-4 shrink-0 opacity-85" aria-hidden="true" />
                    <span>{item.label}</span>
                  </span>
                  {item.to === '/trustee/alerts' && openAlertsCount > 0 && (
                    <span className="rounded bg-red-500/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-red-200 tabular-nums">
                      {openAlertsCount}
                    </span>
                  )}
                </NavLink>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="border-t border-white/10 p-4 text-xs text-slate-300 space-y-2.5">
        <div className="rounded border border-white/10 bg-white/5 p-2.5">
          <div className="flex items-center justify-between">
            <span className="font-mono font-semibold text-white">{profile.code}</span>
            <span
              className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                profile.status === 'active'
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'bg-red-500/20 text-red-300'
              }`}
            >
              {profile.status.toUpperCase()}
            </span>
          </div>
          <div className="mt-1 truncate text-xs text-slate-200">{profile.name}</div>
          <div className="mt-0.5 truncate font-mono text-[10px] text-slate-400">
            Key {profile.key_id}
          </div>
        </div>
        <div className="flex items-center justify-between text-[11px] text-slate-400">
          <span>PostgreSQL Store</span>
          <span className={dbState === 'online' ? 'font-mono text-emerald-400' : 'font-mono text-amber-300'}>
            {dbState === 'online' ? 'Connected' : dbState}
          </span>
        </div>
        <button
          type="button"
          onClick={onLogout}
          className="flex w-full items-center justify-center gap-1.5 rounded border border-white/15 bg-white/5 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-white/10 cursor-pointer"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign Out Trustee
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#F4F6F9] text-[#0F172A] lg:flex">
      <aside className="hidden w-64 shrink-0 lg:block lg:sticky lg:top-0 lg:h-screen">
        {railContent}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true">
          <div className="fixed inset-0 bg-slate-950/60" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10 w-64 max-w-[82vw]">{railContent}</div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-[#E2E8F0] bg-white px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-md border border-[#E2E8F0] p-1.5 text-slate-700 hover:bg-slate-50 lg:hidden cursor-pointer"
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <span className="font-semibold text-slate-900">Ghost Paper 2.0</span>
              <span className="text-slate-300">/</span>
              <span>Independent Trustee Portal</span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded border border-emerald-200 bg-emerald-50 px-2.5 py-1 font-mono text-[11px] font-medium text-emerald-800">
              <ShieldCheck className="h-3.5 w-3.5" />
              3-of-5 Ed25519 Quorum · Read-Only Paper Custody
            </span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6">
          {children}
        </main>
      </div>
    </div>
  );
}
