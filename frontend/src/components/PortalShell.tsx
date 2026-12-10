import React, { useState } from 'react';
import { Bell, LogOut, Menu, ShieldCheck, X } from 'lucide-react';
import { NavLink } from 'react-router-dom';
import type { DatabaseHealthState } from '../types/api';
import type { AuthenticatedUser } from '../types/rbac';

export interface PortalNavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  end?: boolean;
}

interface PortalShellProps {
  portalTitle: string;
  roleLabel: string;
  scopeBadge: string;
  navItems: PortalNavItem[];
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  notificationsCount?: number;
  onLogout: () => void;
  children: React.ReactNode;
}

export function PortalShell({
  portalTitle,
  roleLabel,
  scopeBadge,
  navItems,
  user,
  dbState,
  notificationsCount = 0,
  onLogout,
  children,
}: PortalShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const rail = (
    <div className="flex h-full flex-col bg-[#0D1B2A] text-slate-100">
      <div className="flex h-14 items-center justify-between border-b border-white/10 px-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded border border-emerald-400/30 bg-emerald-500/15 text-emerald-300">
            <ShieldCheck className="h-4.5 w-4.5" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold tracking-tight text-white">
              {portalTitle}
            </div>
            <div className="truncate font-mono text-[10px] text-emerald-300">{roleLabel}</div>
          </div>
        </div>
        <button
          type="button"
          className="rounded p-1 text-slate-300 hover:bg-white/10 lg:hidden cursor-pointer"
          onClick={() => setMobileOpen(false)}
          aria-label="Close navigation"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <div className="border-b border-white/10 px-4 py-3 text-xs">
        <div className="font-medium text-white truncate">{user.full_name}</div>
        <div className="mt-0.5 font-mono text-[11px] text-slate-400 truncate">
          @{user.username} · {scopeBadge}
        </div>
      </div>

      <nav className="flex-1 space-y-0.5 overflow-y-auto px-2.5 py-3" aria-label={portalTitle}>
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium transition-colors ${
                  isActive
                    ? 'bg-white/15 text-white'
                    : 'text-slate-300 hover:bg-white/8 hover:text-white'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-white/10 p-4 space-y-3 text-xs text-slate-400">
        <div className="flex items-center justify-between">
          <span>PostgreSQL Store</span>
          <span
            className={`font-mono font-semibold ${
              dbState === 'online'
                ? 'text-emerald-400'
                : dbState === 'starting'
                  ? 'text-amber-300'
                  : 'text-red-400'
            }`}
          >
            {dbState.toUpperCase()}
          </span>
        </div>
        <button
          type="button"
          onClick={onLogout}
          className="inline-flex w-full items-center justify-center gap-2 rounded-md border border-white/15 bg-white/5 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-white/10 cursor-pointer"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign Out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#F4F6F9] text-slate-900">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 lg:block">{rail}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="fixed inset-0 bg-slate-950/60" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-50 h-full w-64">{rail}</aside>
        </div>
      )}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-[#E2E8F0] bg-white px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded border border-slate-200 p-1.5 text-slate-700 hover:bg-slate-50 lg:hidden cursor-pointer"
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="text-sm font-semibold text-slate-900">
              Ghost Paper 2.0 · {portalTitle}
            </div>
          </div>

          <div className="flex items-center gap-3 text-xs">
            <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono text-slate-700">
              <Bell className="h-3 w-3 text-emerald-700" />
              {notificationsCount} Notice{notificationsCount === 1 ? '' : 's'}
            </span>
            <span className="hidden sm:inline-block rounded bg-[#0D1B2A] px-2.5 py-1 font-mono text-[11px] font-medium text-white">
              {user.role_code}
            </span>
          </div>
        </header>

        <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">{children}</main>
      </div>
    </div>
  );
}
