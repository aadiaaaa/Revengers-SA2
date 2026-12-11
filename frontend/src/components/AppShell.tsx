import React, { useState } from 'react';
import { VayronMark } from './VayronLogo';
import { motion } from 'motion/react';
import { matchPath, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  BookOpen,
  Cpu,
  FileBarChart2,
  FileCheck2,
  FileSearch,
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
import {
  Sidebar,
  SidebarFooter,
  SidebarHeader,
  SidebarItem,
  SidebarNav,
  SidebarSection,
  SidebarToggle,
  useSidebar,
} from '@/components/ui/sidebar';
import {
  DropdownNavigation,
  type DropdownNavItem,
} from '@/components/ui/dorpdown-navigation';
import { ThemeToggle } from '@/components/ui/theme-toggle';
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
      { to: '/admin/operations', label: 'Operations Monitor', icon: Activity },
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
      { to: '/admin/results', label: 'Results & Reports', icon: FileBarChart2 },
      { to: '/admin/sentinel', label: 'VAYRON Sentinel', icon: ShieldCheck },
      { to: '/admin/forensics', label: 'VAYRON Forensics', icon: FileSearch },
      { to: '/admin/traceability', label: 'Paper Traceability', icon: FileCheck2 },
      { to: '/admin/pulse', label: 'VAYRON Pulse', icon: Activity },
      { to: '/admin/radar', label: 'Radar & Watermark', icon: ShieldAlert },
      { to: '/admin/profile', label: 'Profile & Security', icon: UserCheck },
    ],
  },
];

const TOP_NAV_ITEMS: DropdownNavItem[] = [
  {
    id: 1,
    label: 'Command',
    subMenus: [
      {
        title: 'Governance',
        items: [
          {
            label: 'Overview',
            description: 'Platform status & constraint readiness',
            icon: Activity,
            to: '/admin',
          },
          {
            label: 'Users & Roles',
            description: 'Manage accounts, portals & MFA sessions',
            icon: Users,
            to: '/admin/users',
          },
          {
            label: 'Security & Audit',
            description: 'RBAC denials & platform audit trail',
            icon: ShieldAlert,
            to: '/admin/security',
          },
        ],
      },
    ],
  },
  {
    id: 2,
    label: 'Bank & Papers',
    subMenus: [
      {
        title: 'Question Bank',
        items: [
          {
            label: 'Question Bank',
            description: '3,000-item pool & difficulty balance',
            icon: BookOpen,
            to: '/admin/questions',
          },
          {
            label: 'Topics',
            description: '10 syllabus domains & quota targets',
            icon: Layers,
            to: '/admin/topics',
          },
          {
            label: 'Setters',
            description: '40 faculty authors & caps',
            icon: Users,
            to: '/admin/setters',
          },
        ],
      },
      {
        title: 'Paper Factory',
        items: [
          {
            label: 'Exam Config',
            description: 'Targets & bank validation rules',
            icon: SlidersHorizontal,
            to: '/admin/exams',
          },
          {
            label: 'Paper Factory',
            description: 'Deterministic 500-centre generation',
            icon: Cpu,
            to: '/admin/factory',
          },
          {
            label: 'Centre Papers',
            description: 'Browse generated sets & overlap',
            icon: FileText,
            to: '/admin/papers',
          },
        ],
      },
    ],
  },
  {
    id: 3,
    label: 'Custody & Release',
    subMenus: [
      {
        title: 'Cryptography & Release',
        items: [
          {
            label: 'Encrypted Packages',
            description: 'AES-256-GCM vaults & Ed25519 manifests',
            icon: Lock,
            to: '/admin/packages',
          },
          {
            label: 'Merkle Registry',
            description: 'Assignment root & inclusion proofs',
            icon: GitBranch,
            to: '/admin/registry',
          },
          {
            label: 'Release Control',
            description: '3-of-5 quorum & compact tokens',
            icon: KeyRound,
            to: '/admin/release',
          },
          {
            label: 'Results & Reports',
            description: 'Evaluation, publication & candidate reports',
            icon: FileBarChart2,
            to: '/admin/results',
          },
          {
            label: 'Operations Monitor',
            description: 'Live devices, logins, exam sessions & offline centres',
            icon: Activity,
            to: '/admin/operations',
          },
          {
            label: 'VAYRON Sentinel',
            description: 'Centre storage monitoring, incidents & hash-chain logs',
            icon: ShieldCheck,
            to: '/admin/sentinel',
          },
          {
            label: 'VAYRON Forensics',
            description: 'Custody chains, timeline correlation & reports',
            icon: FileSearch,
            to: '/admin/forensics',
          },
        ],
      },
    ],
  },
  {
    id: 4,
    label: 'My Profile',
    link: '/admin/profile',
  },
];

function AppSidebarBrand({
  isMobile,
  onCloseMobile,
}: {
  isMobile: boolean;
  onCloseMobile: () => void;
}) {
  const { collapsed } = useSidebar();
  return (
    <SidebarHeader className="border-b border-[var(--sidebar-border)]">
      <div className="flex min-w-0 items-center gap-2.5">
        <VayronMark className="h-8 w-8" />
        {!collapsed && (
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold tracking-tight text-sidebar-foreground">
              VAYRON
            </div>
            <div className="truncate font-mono text-[11px] text-muted-foreground">
              Super Admin Console
            </div>
          </div>
        )}
      </div>
      {isMobile ? (
        <button
          type="button"
          onClick={onCloseMobile}
          className="ml-auto rounded-lg p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground cursor-pointer"
          aria-label="Close navigation menu"
        >
          <X className="h-5 w-5" />
        </button>
      ) : (
        <SidebarToggle className="ml-auto" />
      )}
    </SidebarHeader>
  );
}

function AppSidebarFooter({
  user,
  dbState,
  dbDetail,
  dbBadge,
  totalQuestions,
  onLogout,
}: {
  user?: AuthenticatedUser | null;
  dbState: DatabaseHealthState;
  dbDetail?: string | null;
  dbBadge: { label: string; textClass: string; dotClass: string };
  totalQuestions: number | null;
  onLogout?: () => void;
}) {
  const { collapsed } = useSidebar();

  if (collapsed) {
    return (
      <SidebarFooter className="flex-col gap-2.5">
        <div
          className="flex h-7 w-7 items-center justify-center rounded-full border border-border bg-muted"
          title={`PostgreSQL: ${dbBadge.label}${dbDetail ? ` — ${dbDetail}` : ''}`}
        >
          <span className={`h-2 w-2 rounded-full ${dbBadge.dotClass}`} />
        </div>
        {onLogout && (
          <button
            type="button"
            onClick={onLogout}
            title="Sign Out"
            aria-label="Sign Out"
            className="flex h-8 w-8 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-accent hover:text-foreground cursor-pointer"
          >
            <LogOut className="h-3.5 w-3.5" />
          </button>
        )}
      </SidebarFooter>
    );
  }

  return (
    <SidebarFooter className="block space-y-2.5 px-4 py-3.5 text-xs text-muted-foreground">
      {user && (
        <div className="rounded-lg border border-border bg-muted/60 px-2.5 py-2">
          <div className="truncate font-medium text-foreground">{user.full_name}</div>
          <div className="truncate font-mono text-[10px] text-muted-foreground">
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
      <div className="flex items-center justify-between">
        <span>Bank Inventory</span>
        <span className="font-mono text-foreground tabular-nums">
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
          className="gp-btn-secondary w-full px-3 py-1.5 text-xs cursor-pointer"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign Out
        </button>
      )}
    </SidebarFooter>
  );
}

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
  const { pathname } = useLocation();
  const navigate = useNavigate();

  const dbStatusMeta: Record<
    DatabaseHealthState,
    { label: string; textClass: string; dotClass: string }
  > = {
    online: { label: 'Connected', textClass: 'text-emerald-700 dark:text-emerald-400', dotClass: 'bg-emerald-500' },
    starting: {
      label: 'Starting…',
      textClass: 'text-amber-700 dark:text-amber-400',
      dotClass: 'bg-amber-500 animate-pulse',
    },
    migration_required: {
      label: 'Migration Required',
      textClass: 'text-amber-700 dark:text-amber-400',
      dotClass: 'bg-amber-600',
    },
    error: { label: 'Connection Error', textClass: 'text-destructive', dotClass: 'bg-destructive' },
    offline: { label: 'Offline', textClass: 'text-destructive', dotClass: 'bg-destructive' },
  };
  const dbBadge = dbStatusMeta[dbState];

  const renderSidebarContent = (isMobile: boolean) => (
    <Sidebar
      variant={isMobile ? 'default' : 'collapsible'}
      width={252}
      collapsedWidth={64}
      aria-label="Primary Navigation"
    >
      <AppSidebarBrand
        isMobile={isMobile}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <SidebarNav>
        {NAV_GROUPS.map((group) => (
          <SidebarSection key={group.label} label={group.label}>
            {group.items.map((item) => {
              const Icon = item.icon;
              const isActive = Boolean(
                matchPath({ path: item.to, end: item.to === '/admin' }, pathname),
              );
              return (
                <SidebarItem
                  key={item.to}
                  href={item.to}
                  active={isActive}
                  icon={<Icon className="h-4 w-4 shrink-0" aria-hidden="true" />}
                  className={isActive ? 'font-semibold text-foreground' : undefined}
                  onClick={(e) => {
                    if (!e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
                      e.preventDefault();
                      navigate(item.to);
                      setMobileOpen(false);
                    }
                  }}
                >
                  {item.label}
                </SidebarItem>
              );
            })}
          </SidebarSection>
        ))}
      </SidebarNav>

      <AppSidebarFooter
        user={user}
        dbState={dbState}
        dbDetail={dbDetail}
        dbBadge={dbBadge}
        totalQuestions={totalQuestions}
        onLogout={onLogout}
      />
    </Sidebar>
  );

  return (
    <div className="min-h-screen bg-background text-foreground lg:flex">
      {/* Desktop Left Rail */}
      <aside className="hidden shrink-0 lg:block lg:sticky lg:top-0 lg:h-screen">
        {renderSidebarContent(false)}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-black/50"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 h-full max-w-[82vw]">
            {renderSidebarContent(true)}
          </div>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-border bg-background/95 backdrop-blur-xs px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-border p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground lg:hidden cursor-pointer"
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 text-xs text-muted-foreground md:hidden">
              <span className="font-medium text-foreground">Examination Security Custody</span>
            </div>
            <DropdownNavigation
              navItems={TOP_NAV_ITEMS}
              activePath={pathname}
              onNavigate={(to) => navigate(to)}
              className="hidden md:flex"
            />
          </div>

          <div className="flex items-center gap-2.5">
            {activeExam && (
              <div className="hidden md:flex items-center gap-2 rounded-lg border border-border bg-muted/60 px-2.5 py-1 text-xs">
                <FileCheck2 className="h-3.5 w-3.5 text-foreground" aria-hidden="true" />
                <span className="font-mono font-medium text-foreground">{activeExam.code}</span>
                <span className="text-border">|</span>
                <span className="tabular-nums text-muted-foreground">
                  {activeExam.total_questions}Q · {activeExam.total_marks}M · {activeExam.target_centres} Centres
                </span>
              </div>
            )}
            {bankHealthy !== null && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium ${
                  bankHealthy
                    ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                    : 'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:text-amber-400'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    bankHealthy ? 'bg-emerald-500' : 'bg-amber-500'
                  }`}
                />
                {bankHealthy ? 'Constraints Ready' : 'Bank Needs Setup'}
              </span>
            )}
            <ThemeToggle />
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6">
          <motion.div
            key={pathname}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.16, ease: [0.16, 1, 0.3, 1] }}
          >
            {children}
          </motion.div>
        </main>
      </div>
    </div>
  );
}
