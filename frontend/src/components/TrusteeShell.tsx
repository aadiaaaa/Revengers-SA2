import React, { useState } from 'react';
import { motion } from 'motion/react';
import { matchPath, useLocation, useNavigate } from 'react-router-dom';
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

const TRUSTEE_TOP_NAV_ITEMS: DropdownNavItem[] = [
  {
    id: 1,
    label: 'Governance',
    subMenus: [
      {
        title: 'Release Authorization',
        items: [
          {
            label: 'Overview',
            description: 'Quorum summary & active releases',
            icon: Activity,
            to: '/trustee/overview',
          },
          {
            label: 'Release Requests',
            description: 'Inspect scope, window & centres',
            icon: FileCheck2,
            to: '/trustee/requests',
          },
          {
            label: 'Trustee Authorization',
            description: 'Sign Ed25519 quorum approvals',
            icon: KeyRound,
            to: '/trustee/authorization',
          },
        ],
      },
    ],
  },
  {
    id: 2,
    label: 'Verification',
    subMenus: [
      {
        title: 'Cryptographic Checks',
        items: [
          {
            label: 'Integrity Verification',
            description: 'Validate Merkle roots & package hashes',
            icon: ShieldCheck,
            to: '/trustee/integrity',
          },
          {
            label: 'Centre Readiness',
            description: 'Online & offline vault pre-staging',
            icon: Building2,
            to: '/trustee/centres',
          },
          {
            label: 'Release Monitoring',
            description: 'Track binary token unlocks live',
            icon: Radio,
            to: '/trustee/monitoring',
          },
        ],
      },
    ],
  },
  {
    id: 3,
    label: 'Audit & Alerts',
    subMenus: [
      {
        title: 'Oversight',
        items: [
          {
            label: 'Audit Trail',
            description: 'Tamper-evident signing history',
            icon: ScrollText,
            to: '/trustee/audit',
          },
          {
            label: 'Security Alerts',
            description: 'Replay & signature warnings',
            icon: AlertTriangle,
            to: '/trustee/alerts',
          },
        ],
      },
    ],
  },
  {
    id: 4,
    label: 'Profile',
    link: '/trustee/profile',
  },
];

function TrusteeSidebarBrand({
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
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-accent text-foreground">
          <ClipboardCheck className="h-4.5 w-4.5" aria-hidden="true" />
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold tracking-tight text-sidebar-foreground">
              Trustee Portal
            </div>
            <div className="truncate font-mono text-[10px] font-medium text-muted-foreground">
              ROLE: EXAM_TRUSTEE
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

function TrusteeSidebarFooter({
  profile,
  dbState,
  onLogout,
}: {
  profile: TrusteePortalProfile;
  dbState: DatabaseHealthState;
  onLogout: () => void;
}) {
  const { collapsed } = useSidebar();

  if (collapsed) {
    return (
      <SidebarFooter className="flex-col gap-2.5">
        <span
          className="font-mono text-[10px] font-semibold text-foreground"
          title={`${profile.code} — ${profile.name} (${profile.status.toUpperCase()})`}
        >
          {profile.code}
        </span>
        <button
          type="button"
          onClick={onLogout}
          title="Sign Out Trustee"
          aria-label="Sign Out Trustee"
          className="flex h-8 w-8 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-accent hover:text-foreground cursor-pointer"
        >
          <LogOut className="h-3.5 w-3.5" />
        </button>
      </SidebarFooter>
    );
  }

  return (
    <SidebarFooter className="block space-y-2.5 px-4 py-3.5 text-xs text-muted-foreground">
      <div className="rounded-lg border border-border bg-muted/60 p-2.5">
        <div className="flex items-center justify-between">
          <span className="font-mono font-semibold text-foreground">{profile.code}</span>
          <span
            className={`rounded-md px-1.5 py-0.5 font-mono text-[10px] font-medium ${
              profile.status === 'active'
                ? 'border border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                : 'border border-destructive/30 bg-destructive/10 text-destructive'
            }`}
          >
            {profile.status.toUpperCase()}
          </span>
        </div>
        <div className="mt-1 truncate text-xs text-foreground/85">{profile.name}</div>
        <div className="mt-0.5 truncate font-mono text-[10px] text-muted-foreground">
          Key {profile.key_id}
        </div>
      </div>
      <div className="flex items-center justify-between text-[11px] text-muted-foreground">
        <span>PostgreSQL Store</span>
        <span className={dbState === 'online' ? 'font-mono font-medium text-emerald-700 dark:text-emerald-400' : 'font-mono font-medium text-amber-700 dark:text-amber-400'}>
          {dbState === 'online' ? 'Connected' : dbState}
        </span>
      </div>
      <button
        type="button"
        onClick={onLogout}
        className="gp-btn-secondary w-full px-3 py-1.5 text-xs cursor-pointer"
      >
        <LogOut className="h-3.5 w-3.5" />
        Sign Out Trustee
      </button>
    </SidebarFooter>
  );
}

export function TrusteeShell({
  children,
  profile,
  openAlertsCount,
  dbState,
  onLogout,
}: TrusteeShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { pathname } = useLocation();
  const navigate = useNavigate();

  const renderSidebarContent = (isMobile: boolean) => (
    <Sidebar
      variant={isMobile ? 'default' : 'collapsible'}
      width={256}
      collapsedWidth={64}
      aria-label="Trustee Navigation"
    >
      <TrusteeSidebarBrand
        isMobile={isMobile}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <SidebarNav>
        <SidebarSection label="Release Governance">
          {TRUSTEE_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = Boolean(matchPath({ path: item.to, end: false }, pathname));
            const alertBadge =
              item.to === '/trustee/alerts' && openAlertsCount > 0 ? (
                <span className="rounded-md border border-destructive/30 bg-destructive/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-destructive tabular-nums">
                  {openAlertsCount}
                </span>
              ) : undefined;
            return (
              <SidebarItem
                key={item.to}
                href={item.to}
                active={isActive}
                badge={alertBadge}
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
      </SidebarNav>

      <TrusteeSidebarFooter
        profile={profile}
        dbState={dbState}
        onLogout={onLogout}
      />
    </Sidebar>
  );

  return (
    <div className="min-h-screen bg-background text-foreground lg:flex">
      <aside className="hidden shrink-0 lg:block lg:sticky lg:top-0 lg:h-screen">
        {renderSidebarContent(false)}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true">
          <div className="fixed inset-0 bg-black/50" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10 h-full max-w-[82vw]">
            {renderSidebarContent(true)}
          </div>
        </div>
      )}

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
              <span className="font-semibold text-foreground">Ghost Paper 2.0</span>
              <span className="text-border">/</span>
              <span>Trustee Portal</span>
            </div>
            <DropdownNavigation
              navItems={TRUSTEE_TOP_NAV_ITEMS}
              activePath={pathname}
              onNavigate={(to) => navigate(to)}
              className="hidden md:flex"
            />
          </div>

          <div className="flex items-center gap-2.5">
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted/60 px-2.5 py-1 font-mono text-[11px] font-medium text-foreground">
              <ShieldCheck className="h-3.5 w-3.5" />
              3-of-5 Ed25519 Quorum · Read-Only Paper Custody
            </span>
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
