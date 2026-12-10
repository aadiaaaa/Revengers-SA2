import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, ShieldAlert, UserCheck, UserPlus, UserX } from 'lucide-react';
import { adminRbacApi } from '../../api/authClient';
import { api } from '../../api/client';
import { ConfirmActionDialog } from '../../components/ConfirmActionDialog';
import { StatusBadge } from '@/components/ui/status-badge';
import { CorbelPageHeader } from '@/components/ui/corbel-kit';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { AdminUserRow } from '../../types/rbac';

export function AdminUsersPage() {
  const [users, setUsers] = useState<AdminUserRow[]>([]);
  const [rolesData, setRolesData] = useState<{
    roles: Array<{ id: number; code: string; name: string; portal_prefix: string; permissions: string[] }>;
  } | null>(null);
  const [sessions, setSessions] = useState<
    Array<{
      id: number;
      session_id_hex: string;
      username: string;
      role_code: string;
      mfa_verified: boolean;
      is_revoked: boolean;
      is_expired: boolean;
      last_seen_at: string;
    }>
  >([]);
  const [centres, setCentres] = useState<Array<{ id: number; code: string; name: string }>>([]);

  const [roleFilter, setRoleFilter] = useState('');
  const [search, setSearch] = useState('');
  const [message, setMessage] = useState<{ tone: 'pass' | 'fail'; text: string } | null>(null);
  const [confirmAction, setConfirmAction] = useState<
    | { kind: 'toggle_user'; user: AdminUserRow }
    | { kind: 'reset_pw'; user: AdminUserRow }
    | { kind: 'revoke_session'; sessionId: number; username: string }
    | null
  >(null);

  // Create form
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [newRole, setNewRole] = useState<'SUPER_ADMIN' | 'SETTER' | 'CENTRE_ADMIN'>('SETTER');
  const [centreId, setCentreId] = useState('');
  const [department, setDepartment] = useState('Computer Science');

  const loadAll = useCallback(async () => {
    try {
      const [u, r, s, c] = await Promise.all([
        adminRbacApi.listUsers({
          role_code: roleFilter || undefined,
          search: search.trim() || undefined,
        }),
        adminRbacApi.listRoles(),
        adminRbacApi.listSessions(),
        api.listCentres({ page: 1, page_size: 20 }),
      ]);
      setUsers(u);
      setRolesData(r);
      setSessions(s);
      setCentres(c.items.map((x) => ({ id: x.id, code: x.code, name: x.name })));
      if (!centreId && c.items.length > 0) {
        setCentreId(String(c.items[0].id));
      }
    } catch (err) {
      setMessage({
        tone: 'fail',
        text: err instanceof Error ? err.message : 'Failed to load RBAC management data.',
      });
    }
  }, [roleFilter, search, centreId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleCreateUser(e: React.FormEvent) {
    e.preventDefault();
    setMessage(null);
    try {
      const created = await adminRbacApi.createUser({
        username,
        email,
        full_name: fullName,
        password,
        role_code: newRole,
        centre_id: newRole === 'CENTRE_ADMIN' && centreId ? Number(centreId) : undefined,
        department,
      });
      setUsername('');
      setEmail('');
      setFullName('');
      setPassword('');
      setMessage({
        tone: 'pass',
        text: `Provisioned ${created.role_code} account @${created.username}.`,
      });
      await loadAll();
    } catch (err) {
      setMessage({
        tone: 'fail',
        text: err instanceof Error ? err.message : 'Failed to provision account.',
      });
    }
  }

  async function handleToggleStatus(u: AdminUserRow) {
    setMessage(null);
    try {
      if (u.status === 'active') {
        await adminRbacApi.suspendUser(u.id);
        setMessage({ tone: 'pass', text: `Suspended @${u.username} and revoked active sessions.` });
      } else {
        await adminRbacApi.activateUser(u.id);
        setMessage({ tone: 'pass', text: `Activated @${u.username}.` });
      }
      await loadAll();
    } catch (err) {
      setMessage({ tone: 'fail', text: err instanceof Error ? err.message : 'Action failed.' });
    }
  }

  async function handleResetPassword(u: AdminUserRow) {
    setMessage(null);
    try {
      const res = await adminRbacApi.resetUserPassword(u.id);
      setMessage({
        tone: 'pass',
        text: res.dev_reset_token
          ? `Reset token issued for @${res.username}: ${res.dev_reset_token}`
          : `Password reset initiated for @${res.username}.`,
      });
      await loadAll();
    } catch (err) {
      setMessage({ tone: 'fail', text: err instanceof Error ? err.message : 'Reset failed.' });
    }
  }

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Identity & Access Control"
        title="Users, Roles & Session Control"
        description="Provision privileged accounts, activate/suspend access with immediate session revocation, and inspect role permissions."
        actions={
          <button
            type="button"
            onClick={() => void loadAll()}
            className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        }
      />

      {message && (
        <div
          className={`rounded-lg border px-4 py-3 text-xs font-medium break-all ${
            message.tone === 'pass'
              ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
              : 'border-destructive/30 bg-destructive/10 text-destructive'
          }`}
        >
          {message.text}
        </div>
      )}

      {/* Provision Account Form */}
      <form
        onSubmit={(e) => void handleCreateUser(e)}
        className="gp-card p-5 space-y-4"
      >
        <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <UserPlus className="h-4 w-4 text-[var(--chart-2)]" />
          Provision Super Admin, Setter, or Centre Admin Account
        </h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <input
            type="text"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="Username"
            required
            className="gp-input px-3 py-2 text-xs"
          />
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Email"
            required
            className="gp-input px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Full name"
            required
            className="gp-input px-3 py-2 text-xs"
          />
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Initial password (min 8)"
            required
            className="gp-input px-3 py-2 text-xs"
          />
          <select
            value={newRole}
            onChange={(e) => setNewRole(e.target.value as 'SUPER_ADMIN' | 'SETTER' | 'CENTRE_ADMIN')}
            className="gp-input px-3 py-2 text-xs"
          >
            <option value="SETTER">SETTER</option>
            <option value="CENTRE_ADMIN">CENTRE_ADMIN</option>
            <option value="SUPER_ADMIN">SUPER_ADMIN</option>
          </select>
          {newRole === 'CENTRE_ADMIN' ? (
            <select
              value={centreId}
              onChange={(e) => setCentreId(e.target.value)}
              className="gp-input px-3 py-2 text-xs"
            >
              {centres.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.code} · {c.name}
                </option>
              ))}
            </select>
          ) : (
            <input
              type="text"
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
              placeholder="Department"
              className="gp-input px-3 py-2 text-xs"
            />
          )}
        </div>
        <button
          type="submit"
          className="gp-btn-primary px-4 py-2 text-xs cursor-pointer"
        >
          Create Account
        </button>
      </form>

      {/* Filter & Users Table */}
      <div className="gp-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-muted/60 px-4 py-3">
          <div className="flex items-center gap-2">
            <select
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
              className="gp-input px-2.5 py-1.5 text-xs"
            >
              <option value="">All Roles ({users.length})</option>
              <option value="SUPER_ADMIN">SUPER_ADMIN</option>
              <option value="EXAM_TRUSTEE">EXAM_TRUSTEE</option>
              <option value="SETTER">SETTER</option>
              <option value="CENTRE_ADMIN">CENTRE_ADMIN</option>
              <option value="INVIGILATOR">INVIGILATOR</option>
              <option value="STUDENT">STUDENT</option>
            </select>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search user..."
              className="gp-input px-3 py-1.5 text-xs"
            />
          </div>
          <span className="font-mono text-xs text-muted-foreground tabular-nums">{users.length} accounts</span>
        </div>

        <Table containerClassName="max-h-[480px] overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Account</TableHead>
              <TableHead>Role</TableHead>
              <TableHead>Scope</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>MFA</TableHead>
              <TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {users.map((u) => (
              <TableRow key={u.id}>
                <TableCell>
                  <div className="font-medium text-foreground">{u.full_name}</div>
                  <div className="font-mono text-[11px] text-muted-foreground">
                    @{u.username} · {u.email}
                  </div>
                </TableCell>
                <TableCell className="font-mono font-semibold text-foreground">{u.role_code}</TableCell>
                <TableCell className="font-mono text-muted-foreground">
                  {u.centre_code ?? u.setter_code ?? u.trustee_code ?? 'GLOBAL'}
                </TableCell>
                <TableCell>
                  <StatusBadge
                    size="sm"
                    status={u.status === 'active' ? 'success' : 'failed'}
                    label={u.status.toUpperCase()}
                  />
                </TableCell>
                <TableCell className="font-mono text-muted-foreground">
                  {u.mfa_enabled ? 'Enabled' : 'Off'}
                </TableCell>
                <TableCell className="text-right">
                  <div className="inline-flex items-center gap-2">
                    <Dialog>
                      <DialogTrigger asChild>
                        <Button size="sm" variant="outline">
                          View Details
                        </Button>
                      </DialogTrigger>
                      <DialogContent className="max-w-md">
                        <DialogHeader>
                          <DialogTitle>{u.full_name}</DialogTitle>
                          <DialogDescription>
                            @{u.username} · Role: {u.role_code}
                          </DialogDescription>
                        </DialogHeader>
                        <div className="grid grid-cols-2 gap-3 text-xs">
                          <div className="col-span-2 rounded-lg border border-border p-3">
                            <div className="text-muted-foreground">Email</div>
                            <div className="mt-1 font-mono text-foreground break-all">{u.email}</div>
                          </div>
                          <div className="rounded-lg border border-border p-3">
                            <div className="text-muted-foreground">Scope Binding</div>
                            <div className="mt-1 font-mono font-semibold text-foreground">
                              {u.centre_code ?? u.setter_code ?? u.trustee_code ?? 'GLOBAL'}
                            </div>
                          </div>
                          <div className="rounded-lg border border-border p-3">
                            <div className="text-muted-foreground">MFA State</div>
                            <div className="mt-1 font-mono font-semibold text-foreground">
                              {u.mfa_enabled ? 'TOTP Enforced' : 'Disabled'}
                            </div>
                          </div>
                        </div>
                      </DialogContent>
                    </Dialog>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setConfirmAction({ kind: 'toggle_user', user: u })}
                    >
                      {u.status === 'active' ? (
                        <>
                          <UserX className="h-3 w-3 text-destructive" />
                          Suspend
                        </>
                      ) : (
                        <>
                          <UserCheck className="h-3 w-3 text-emerald-700 dark:text-emerald-400" />
                          Activate
                        </>
                      )}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setConfirmAction({ kind: 'reset_pw', user: u })}
                    >
                      Reset PW
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      {/* Role Permissions & Active Sessions */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="gp-card p-5 space-y-3">
          <h2 className="text-sm font-semibold text-foreground">Role Permission Matrix (Default-Deny)</h2>
          <div className="space-y-2.5">
            {rolesData?.roles.map((r) => (
              <div key={r.id} className="rounded-lg border border-border bg-muted/60 p-3 text-xs">
                <div className="flex items-center justify-between font-mono font-semibold text-foreground">
                  <span>{r.code}</span>
                  <span className="text-muted-foreground">{r.portal_prefix}</span>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {r.permissions.map((p) => (
                    <span
                      key={p}
                      className="rounded-md border border-border bg-card px-1.5 py-0.5 font-mono text-[10px] text-foreground/90"
                    >
                      {p}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="gp-card p-5 space-y-3">
          <h2 className="text-sm font-semibold text-foreground">Recent &amp; Active Sessions</h2>
          <Table containerClassName="max-h-72 overflow-y-auto rounded-lg border border-border" className="text-xs">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="h-9 px-3 py-2">User</TableHead>
                <TableHead className="h-9 px-3 py-2">Role</TableHead>
                <TableHead className="h-9 px-3 py-2">State</TableHead>
                <TableHead className="h-9 px-3 py-2">Action</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sessions.slice(0, 12).map((s) => (
                <TableRow key={s.id}>
                  <TableCell className="px-3 py-2 font-mono text-foreground">@{s.username}</TableCell>
                  <TableCell className="px-3 py-2 font-mono text-muted-foreground">{s.role_code}</TableCell>
                  <TableCell className="px-3 py-2">
                    <StatusBadge
                      size="sm"
                      status={
                        s.is_revoked
                          ? 'failed'
                          : s.is_expired
                            ? 'expired'
                            : 'success'
                      }
                      label={s.is_revoked ? 'REVOKED' : s.is_expired ? 'EXPIRED' : 'ACTIVE'}
                    />
                  </TableCell>
                  <TableCell className="px-3 py-2">
                    {!s.is_revoked && !s.is_expired && (
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() =>
                          setConfirmAction({
                            kind: 'revoke_session',
                            sessionId: s.id,
                            username: s.username,
                          })
                        }
                        className="h-7 px-2 text-[11px]"
                      >
                        Revoke
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </div>

      <ConfirmActionDialog
        open={Boolean(confirmAction)}
        onOpenChange={(open) => !open && setConfirmAction(null)}
        title={
          confirmAction?.kind === 'toggle_user'
            ? confirmAction.user.status === 'active'
              ? `Suspend user @${confirmAction.user.username}?`
              : `Activate user @${confirmAction.user.username}?`
            : confirmAction?.kind === 'reset_pw'
              ? `Issue password reset for @${confirmAction.user.username}?`
              : confirmAction?.kind === 'revoke_session'
                ? `Revoke active session for @${confirmAction.username}?`
                : ''
        }
        description={
          confirmAction?.kind === 'toggle_user'
            ? confirmAction.user.status === 'active'
              ? `Suspending ${confirmAction.user.full_name} immediately blocks portal sign-in and revokes active sessions.`
              : `Activating ${confirmAction.user.full_name} restores portal access under role ${confirmAction.user.role_code}.`
            : confirmAction?.kind === 'reset_pw'
              ? `A one-time password reset token will be generated for ${confirmAction.user.full_name}.`
              : confirmAction?.kind === 'revoke_session'
                ? `The user @${confirmAction.username} will be logged out immediately from that session.`
                : ''
        }
        confirmLabel={
          confirmAction?.kind === 'toggle_user'
            ? confirmAction.user.status === 'active'
              ? 'Suspend Account'
              : 'Activate Account'
            : confirmAction?.kind === 'reset_pw'
              ? 'Reset Password'
              : 'Revoke Session'
        }
        tone={
          (confirmAction?.kind === 'toggle_user' && confirmAction.user.status === 'active') ||
          confirmAction?.kind === 'revoke_session'
            ? 'destructive'
            : 'default'
        }
        onConfirm={async () => {
          if (!confirmAction) return;
          if (confirmAction.kind === 'toggle_user') {
            await handleToggleStatus(confirmAction.user);
          } else if (confirmAction.kind === 'reset_pw') {
            await handleResetPassword(confirmAction.user);
          } else if (confirmAction.kind === 'revoke_session') {
            await adminRbacApi.revokeSession(confirmAction.sessionId);
            await loadAll();
          }
        }}
      />
    </div>
  );
}

export function AdminSecurityPage() {
  const [audit, setAudit] = useState<
    Array<{
      id: number;
      actor_username: string;
      actor_role: string;
      action: string;
      resource_type: string;
      resource_id: string | null;
      outcome: string;
      created_at: string;
    }>
  >([]);
  const [incidents, setIncidents] = useState<
    Array<{
      id: number;
      incident_code: string;
      centre_code: string;
      severity: string;
      title: string;
      description: string;
      status: string;
      created_at: string;
    }>
  >([]);
  const [outcome, setOutcome] = useState('');

  const load = useCallback(async () => {
    const [a, i] = await Promise.all([
      adminRbacApi.listAudit(outcome || undefined),
      adminRbacApi.listIncidents(),
    ]);
    setAudit(a);
    setIncidents(i);
  }, [outcome]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Platform Security Operations"
        title="Global Security Audit & Centre Incidents"
        description="Platform-wide authentication logs, permission denials, and centre-level examination incidents."
        actions={
          <button
            type="button"
            onClick={() => void load()}
            className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        }
      />

      {incidents.length > 0 && (
        <div className="gp-card p-5 space-y-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <ShieldAlert className="h-4 w-4 text-amber-700 dark:text-amber-400" />
            Reported Centre Incidents ({incidents.length})
          </h2>
          <div className="space-y-2">
            {incidents.map((inc) => (
              <div key={inc.id} className="rounded-lg border border-border bg-muted/60 p-3 text-xs">
                <div className="flex items-center justify-between font-mono font-semibold text-foreground">
                  <span>
                    {inc.incident_code} · {inc.centre_code} · {inc.title}
                  </span>
                  <StatusBadge
                    size="sm"
                    status={
                      inc.severity === 'critical' || inc.severity === 'high'
                        ? 'failed'
                        : inc.severity === 'medium'
                          ? 'in_review'
                          : 'pending'
                    }
                    label={inc.severity.toUpperCase()}
                  />
                </div>
                <p className="mt-1 text-muted-foreground">{inc.description}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="gp-card overflow-hidden">
        <div className="flex items-center justify-between border-b border-border bg-muted/60 px-4 py-3 text-xs">
          <span className="font-semibold text-foreground">Authentication &amp; RBAC Audit Logs</span>
          <select
            value={outcome}
            onChange={(e) => setOutcome(e.target.value)}
            className="gp-input px-2.5 py-1 text-xs"
          >
            <option value="">All Outcomes</option>
            <option value="success">Success</option>
            <option value="denied">Denied</option>
            <option value="error">Error</option>
          </select>
        </div>
        <Table containerClassName="max-h-[560px] overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Actor</TableHead>
              <TableHead>Role</TableHead>
              <TableHead>Action</TableHead>
              <TableHead>Resource</TableHead>
              <TableHead>Outcome</TableHead>
              <TableHead>Timestamp</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {audit.map((a) => (
              <TableRow key={a.id}>
                <TableCell className="font-mono text-foreground">@{a.actor_username}</TableCell>
                <TableCell className="font-mono text-muted-foreground">{a.actor_role}</TableCell>
                <TableCell className="font-mono text-foreground/90">{a.action}</TableCell>
                <TableCell className="font-mono text-muted-foreground">
                  {a.resource_type}
                  {a.resource_id ? `:${a.resource_id}` : ''}
                </TableCell>
                <TableCell>
                  <StatusBadge
                    size="sm"
                    status={a.outcome === 'success' ? 'success' : 'failed'}
                    label={a.outcome.toUpperCase()}
                  />
                </TableCell>
                <TableCell className="font-mono text-[11px] text-muted-foreground">
                  {new Date(a.created_at).toLocaleString()}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
