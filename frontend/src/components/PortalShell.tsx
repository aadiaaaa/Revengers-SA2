import React, { useMemo, useState } from 'react';
import { motion } from 'motion/react';
import { Bell, LogOut, Menu, ShieldCheck, X } from 'lucide-react';
import { matchPath, useLocation, useNavigate } from 'react-router-dom';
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
import {
  NotificationsMenu,
  type NotificationMenuItem,
} from '@/components/ui/notifications-menu';
import { ThemeToggle } from '@/components/ui/theme-toggle';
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
  notifications?: NotificationMenuItem[];
  onLogout: () => void;
  children: React.ReactNode;
}

function PortalSidebarBrand({
  portalTitle,
  roleLabel,
  isMobile,
  onCloseMobile,
}: {
  portalTitle: string;
  roleLabel: string;
  isMobile: boolean;
  onCloseMobile: () => void;
}) {
  const { collapsed } = useSidebar();
  return (
    <SidebarHeader className="border-b border-[var(--sidebar-border)]">
      <div className="flex min-w-0 items-center gap-2.5">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-accent text-foreground">
          <ShieldCheck className="h-4.5 w-4.5" />
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold tracking-tight text-sidebar-foreground">
              {portalTitle}
            </div>
            <div className="truncate font-mono text-[10px] font-medium text-muted-foreground">
              {roleLabel}
            </div>
          </div>
        )}
      </div>
      {isMobile ? (
        <button
          type="button"
          className="ml-auto rounded-lg p-1 text-muted-foreground hover:bg-accent cursor-pointer"
          onClick={onCloseMobile}
          aria-label="Close navigation"
        >
          <X className="h-5 w-5" />
        </button>
      ) : (
        <SidebarToggle className="ml-auto" />
      )}
    </SidebarHeader>
  );
}

function PortalSidebarFooter({
  user,
  scopeBadge,
  dbState,
  onLogout,
}: {
  user: AuthenticatedUser;
  scopeBadge: string;
  dbState: DatabaseHealthState;
  onLogout: () => void;
}) {
  const { collapsed } = useSidebar();

  if (collapsed) {
    return (
      <SidebarFooter className="flex-col gap-2.5">
        <div
          className="flex h-7 w-7 items-center justify-center rounded-full border border-border bg-muted"
          title={`${user.full_name} (@${user.username}) · PostgreSQL: ${dbState.toUpperCase()}`}
        >
          <span
            className={`h-2 w-2 rounded-full ${
              dbState === 'online'
                ? 'bg-emerald-500'
                : dbState === 'starting'
                  ? 'bg-amber-500 animate-pulse'
                  : 'bg-destructive'
            }`}
          />
        </div>
        <button
          type="button"
          onClick={onLogout}
          title="Sign Out"
          aria-label="Sign Out"
          className="flex h-8 w-8 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-accent hover:text-foreground cursor-pointer"
        >
          <LogOut className="h-3.5 w-3.5" />
        </button>
      </SidebarFooter>
    );
  }

  return (
    <SidebarFooter className="block space-y-3 px-4 py-3.5 text-xs text-muted-foreground">
      <div className="rounded-lg border border-border bg-muted/60 px-2.5 py-2">
        <div className="font-medium text-foreground truncate">{user.full_name}</div>
        <div className="mt-0.5 font-mono text-[11px] text-muted-foreground truncate">
          @{user.username} · {scopeBadge}
        </div>
      </div>
      <div className="flex items-center justify-between">
        <span>PostgreSQL Store</span>
        <span
          className={`font-mono font-semibold ${
            dbState === 'online'
              ? 'text-emerald-700 dark:text-emerald-400'
              : dbState === 'starting'
                ? 'text-amber-700 dark:text-amber-400'
                : 'text-destructive'
          }`}
        >
          {dbState.toUpperCase()}
        </span>
      </div>
      <button
        type="button"
        onClick={onLogout}
        className="gp-btn-secondary w-full px-3 py-1.5 text-xs cursor-pointer"
      >
        <LogOut className="h-3.5 w-3.5" />
        Sign Out
      </button>
    </SidebarFooter>
  );
}

export function PortalShell({
  portalTitle,
  roleLabel,
  scopeBadge,
  navItems,
  user,
  dbState,
  notificationsCount = 0,
  notifications = [],
  onLogout,
  children,
}: PortalShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [noticesOpen, setNoticesOpen] = useState(false);
  const { pathname } = useLocation();
  const navigate = useNavigate();

  const topNavItems = useMemo<DropdownNavItem[]>(() => {
    const items: DropdownNavItem[] = [
      {
        id: 1,
        label: 'Modules',
        subMenus: [
          {
            title: roleLabel,
            items: navItems.map((it) => ({
              label: it.label,
              description: `Open ${it.label}`,
              icon: it.icon,
              to: it.to,
            })),
          },
        ],
      },
      ...navItems.slice(0, 3).map((it, idx) => ({
        id: idx + 2,
        label: it.label,
        link: it.to,
      })),
    ];
    return items;
  }, [navItems, roleLabel]);

  const renderSidebarContent = (isMobile: boolean) => (
    <Sidebar
      variant={isMobile ? 'default' : 'collapsible'}
      width={256}
      collapsedWidth={64}
      aria-label={portalTitle}
    >
      <PortalSidebarBrand
        portalTitle={portalTitle}
        roleLabel={roleLabel}
        isMobile={isMobile}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <SidebarNav>
        <SidebarSection label={roleLabel}>
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = Boolean(
              matchPath({ path: item.to, end: item.end ?? false }, pathname),
            );
            return (
              <SidebarItem
                key={item.to}
                href={item.to}
                active={isActive}
                icon={<Icon className="h-4 w-4 shrink-0" />}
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

      <PortalSidebarFooter
        user={user}
        scopeBadge={scopeBadge}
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
        <div className="fixed inset-0 z-40 flex lg:hidden" role="dialog" aria-modal="true">
          <div className="fixed inset-0 bg-black/50" onClick={() => setMobileOpen(false)} />
          <div className="relative z-50 h-full max-w-[82vw]">
            {renderSidebarContent(true)}
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-border bg-background/95 backdrop-blur-xs px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-border p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground lg:hidden cursor-pointer"
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="text-sm font-semibold tracking-tight text-foreground md:hidden">
              Ghost Paper 2.0 · {portalTitle}
            </div>
            <DropdownNavigation
              navItems={topNavItems}
              activePath={pathname}
              onNavigate={(to) => navigate(to)}
              className="hidden md:flex"
            />
          </div>

          <div className="flex items-center gap-2.5 text-xs">
            <div className="relative">
              <button
                type="button"
                onClick={() => setNoticesOpen((prev) => !prev)}
                aria-expanded={noticesOpen}
                aria-label="Open notifications menu"
                className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted/60 px-2.5 py-1 font-mono text-muted-foreground hover:bg-accent hover:text-foreground transition-colors cursor-pointer"
              >
                <Bell className="h-3 w-3 text-foreground" />
                {notificationsCount} Notice{notificationsCount === 1 ? '' : 's'}
              </button>
              {noticesOpen && (
                <>
                  <div
                    className="fixed inset-0 z-30"
                    onClick={() => setNoticesOpen(false)}
                  />
                  <div className="absolute right-0 top-full z-40 mt-2 w-[360px] max-w-[90vw]">
                    <NotificationsMenu
                      title={`${portalTitle} Notices`}
                      notifications={notifications}
                      emptyText="No portal notices recorded yet."
                      className="shadow-xl"
                    />
                  </div>
                </>
              )}
            </div>
            <span className="hidden sm:inline-block rounded-md border border-border bg-muted px-2.5 py-1 font-mono text-[11px] font-medium text-foreground">
              {user.role_code}
            </span>
            <ThemeToggle />
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6">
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
