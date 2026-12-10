import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Activity,
  BookOpen,
  Cpu,
  FileCheck2,
  FileText,
  GitBranch,
  KeyRound,
  Layers,
  Lock,
  LogOut,
  Menu,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  UserCheck,
  Users,
  X,
} from 'lucide-react';
import type { DatabaseHealthState, Exam } from '../types/api';
import type { AuthenticatedUser } from '../types/rbac';

interface AppShellProps {
  children: React.ReactNode;
  activeExam: Exam | null;
  bankHealthy: boolean | null;
  totalQuestions: number | null;
  dbState: DatabaseHealthState;
  dbDetail?: string | null;
  user?: AuthenticatedUser | null;
  onLogout?: () => void;
}

const NAV_GROUPS = [
  {
    label: 'Command',
    items: [
      { to: '/admin', label: 'Overview', icon: Activity },
      { to: '/admin/users', label: 'Users & Roles', icon: Users },
      { to: '/admin/security', label: 'Security & Audit', icon: ShieldAlert },
    ],
  },
  {
    label: 'Question Bank',
    items: [
      { to: '/admin/questions', label: 'Question Bank', icon: BookOpen },
      { to: '/admin/topics', label: 'Topics', icon: Layers },
      { to: '/admin/setters', label: 'Setters', icon: Users },
    ],
  },
  {
    label: 'Paper Factory & Vault',
    items: [
      { to: '/admin/exams', label: 'Exam Config', icon: SlidersHorizontal },
      { to: '/admin/factory', label: 'Paper Factory', icon: Cpu },
      { to: '/admin/papers', label: 'Centre Papers', icon: FileText },
      { to: '/admin/packages', label: 'Encrypted Packages', icon: Lock },
      { to: '/admin/registry', label: 'Merkle Registry', icon: GitBranch },
      { to: '/admin/release', label: 'Release Control', icon: KeyRound },
      { to: '/admin/profile', label: 'Profile & Security', icon: UserCheck },
    ],
  },
];

export function AppShell({
  children,
  activeExam,
  bankHealthy,
  totalQuestions,
  dbState,
  dbDetail,
  user,
  onLogout,
}: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const dbStatusMeta: Record<
    DatabaseHealthState,
    { label: string; textClass: string; dotClass: string }
  > = {
    online: { label: 'Connected', textClass: 'text-emerald-400', dotClass: 'bg-emerald-400' },
    starting: {
      label: 'Starting…',
      textClass: 'text-amber-300',
      dotClass: 'bg-amber-300 animate-pulse',
    },
    migration_required: {
      label: 'Migration Required',
      textClass: 'text-amber-400',
      dotClass: 'bg-amber-400',
    },
    error: { label: 'Connection Error', textClass: 'text-red-400', dotClass: 'bg-red-400' },
    offline: { label: 'Offline', textClass: 'text-red-400', dotClass: 'bg-red-400' },
  };
  const dbBadge = dbStatusMeta[dbState];

  const railContent = (
    <div className="flex h-full flex-col bg-[#0D1B2A] text-slate-100">
      <div className="flex h-14 items-center justify-between border-b border-white/10 px-5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded border border-emerald-400/30 bg-emerald-500/15 text-emerald-300">
            <ShieldCheck className="h-4.5 w-4.5" aria-hidden="true" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-white">Ghost Paper 2.0</div>
            <div className="font-mono text-[11px] text-slate-400">Paper Factory v1</div>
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

      <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-5" aria-label="Primary Navigation">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <div className="px-3 pb-2 text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
              {group.label}
            </div>
            <ul className="space-y-1">
              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      end={item.to === '/admin'}
                      onClick={() => setMobileOpen(false)}
                      className={({ isActive }) =>
                        `flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-400 ${
                          isActive
                            ? 'bg-white/12 text-white shadow-xs'
                            : 'text-slate-300 hover:bg-white/6 hover:text-white'
                        }`
                      }
                    >
                      <Icon className="h-4 w-4 shrink-0 opacity-85" aria-hidden="true" />
                      <span>{item.label}</span>
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-white/10 p-4 text-xs text-slate-400">
        {user && (
          <div className="mb-3 rounded border border-white/10 bg-white/5 px-2.5 py-2">
            <div className="truncate font-medium text-white">{user.full_name}</div>
            <div className="truncate font-mono text-[10px] text-emerald-300">
              @{user.username} · {user.role_code}
            </div>
          </div>
        )}
        <div className="flex items-center justify-between" title={dbDetail ?? undefined}>
          <span>PostgreSQL Store</span>
          <span className={`inline-flex items-center gap-1.5 font-mono text-[11px] ${dbBadge.textClass}`}>
            <span className={`h-1.5 w-1.5 rounded-full ${dbBadge.dotClass}`} />
            {dbBadge.label}
          </span>
        </div>
        <div className="mt-1.5 flex items-center justify-between">
          <span>Bank Inventory</span>
          <span className="font-mono text-slate-200 tabular-nums">
            {totalQuestions !== null
              ? `${totalQuestions.toLocaleString()} items`
              : dbState === 'starting'
                ? 'Checking…'
                : 'Unavailable'}
          </span>
        </div>
        {onLogout && (
          <button
            type="button"
            onClick={onLogout}
            className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-md border border-white/15 bg-white/5 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-white/10 cursor-pointer"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        )}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#F4F6F9] text-[#0F172A] lg:flex">
      {/* Desktop Left Rail */}
      <aside className="hidden w-60 shrink-0 lg:block lg:sticky lg:top-0 lg:h-screen">
        {railContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-slate-950/60"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 w-64 max-w-[80vw]">{railContent}</div>
        </div>
      )}

      {/* Main Content Area */}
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
              <span className="font-medium text-slate-900">Examination Security Custody</span>
              <span className="hidden sm:inline text-slate-300">/</span>
              <span className="hidden sm:inline font-mono text-slate-600">Feature 01</span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {activeExam && (
              <div className="hidden md:flex items-center gap-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-xs">
                <FileCheck2 className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
                <span className="font-mono font-medium text-slate-800">{activeExam.code}</span>
                <span className="text-slate-300">|</span>
                <span className="tabular-nums text-slate-600">
                  {activeExam.total_questions}Q · {activeExam.total_marks}M · {activeExam.target_centres} Centres
                </span>
              </div>
            )}
            {bankHealthy !== null && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium ${
                  bankHealthy
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-amber-200 bg-amber-50 text-amber-800'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    bankHealthy ? 'bg-emerald-600' : 'bg-amber-600'
                  }`}
                />
                {bankHealthy ? 'Constraints Ready' : 'Bank Needs Setup'}
              </span>
            )}
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6">
          {children}
        </main>
      </div>
    </div>
  );
}
