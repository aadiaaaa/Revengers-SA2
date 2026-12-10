import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, ShieldAlert, UserCheck, UserPlus, UserX } from 'lucide-react';
import { adminRbacApi } from '../../api/authClient';
import { api } from '../../api/client';
import { StatusBadge } from '../../components/StatusBadge';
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
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Users, Roles & Session Control
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Provision privileged accounts, activate/suspend access with immediate session revocation, and inspect role permissions.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      {message && (
        <div
          className={`rounded-md border px-4 py-3 text-xs font-medium break-all ${
            message.tone === 'pass'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
              : 'border-red-200 bg-red-50 text-red-800'
          }`}
        >
          {message.text}
        </div>
      )}

      {/* Provision Account Form */}
      <form
        onSubmit={(e) => void handleCreateUser(e)}
        className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-4"
      >
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <UserPlus className="h-4 w-4 text-slate-700" />
          Provision Super Admin, Setter, or Centre Admin Account
        </h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <input
            type="text"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="Username"
            required
            className="rounded-md border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Email"
            required
            className="rounded-md border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Full name"
            required
            className="rounded-md border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Initial password (min 8)"
            required
            className="rounded-md border border-slate-300 px-3 py-2 text-xs"
          />
          <select
            value={newRole}
            onChange={(e) => setNewRole(e.target.value as 'SUPER_ADMIN' | 'SETTER' | 'CENTRE_ADMIN')}
            className="rounded-md border border-slate-300 bg-white px-3 py-2 text-xs"
          >
            <option value="SETTER">SETTER</option>
            <option value="CENTRE_ADMIN">CENTRE_ADMIN</option>
            <option value="SUPER_ADMIN">SUPER_ADMIN</option>
          </select>
          {newRole === 'CENTRE_ADMIN' ? (
            <select
              value={centreId}
              onChange={(e) => setCentreId(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-3 py-2 text-xs"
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
              className="rounded-md border border-slate-300 px-3 py-2 text-xs"
            />
          )}
        </div>
        <button
          type="submit"
          className="rounded-md bg-[#0D1B2A] px-4 py-2 text-xs font-semibold text-white hover:bg-[#192E47] cursor-pointer"
        >
          Create Account
        </button>
      </form>

      {/* Filter & Users Table */}
      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-slate-50 px-4 py-3">
          <div className="flex items-center gap-2">
            <select
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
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
              className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs"
            />
          </div>
          <span className="font-mono text-xs text-slate-600">{users.length} accounts</span>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-2.5">Account</th>
                <th className="px-4 py-2.5">Role</th>
                <th className="px-4 py-2.5">Scope</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">MFA</th>
                <th className="px-4 py-2.5">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => (
                <tr key={u.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-slate-900">{u.full_name}</div>
                    <div className="font-mono text-[11px] text-slate-500">
                      @{u.username} · {u.email}
                    </div>
                  </td>
                  <td className="px-4 py-2.5 font-mono font-semibold text-slate-800">{u.role_code}</td>
                  <td className="px-4 py-2.5 font-mono text-slate-600">
                    {u.centre_code ?? u.setter_code ?? u.trustee_code ?? 'GLOBAL'}
                  </td>
                  <td className="px-4 py-2.5">
                    <StatusBadge
                      label={u.status.toUpperCase()}
                      tone={u.status === 'active' ? 'pass' : 'fail'}
                    />
                  </td>
                  <td className="px-4 py-2.5 font-mono text-slate-600">
                    {u.mfa_enabled ? 'Enabled' : 'Off'}
                  </td>
                  <td className="px-4 py-2.5">
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => void handleToggleStatus(u)}
                        className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium hover:bg-slate-50 cursor-pointer"
                      >
                        {u.status === 'active' ? (
                          <>
                            <UserX className="h-3 w-3 text-red-700" />
                            Suspend
                          </>
                        ) : (
                          <>
                            <UserCheck className="h-3 w-3 text-emerald-700" />
                            Activate
                          </>
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleResetPassword(u)}
                        className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium hover:bg-slate-50 cursor-pointer"
                      >
                        Reset PW
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Role Permissions & Active Sessions */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3">
          <h2 className="text-sm font-semibold text-slate-900">Role Permission Matrix (Default-Deny)</h2>
          <div className="space-y-2.5">
            {rolesData?.roles.map((r) => (
              <div key={r.id} className="rounded border border-slate-200 bg-slate-50 p-3 text-xs">
                <div className="flex items-center justify-between font-mono font-semibold text-slate-900">
                  <span>{r.code}</span>
                  <span className="text-slate-500">{r.portal_prefix}</span>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {r.permissions.map((p) => (
                    <span
                      key={p}
                      className="rounded border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                    >
                      {p}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3">
          <h2 className="text-sm font-semibold text-slate-900">Recent & Active Sessions</h2>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2">User</th>
                  <th className="px-3 py-2">Role</th>
                  <th className="px-3 py-2">State</th>
                  <th className="px-3 py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {sessions.slice(0, 12).map((s) => (
                  <tr key={s.id}>
                    <td className="px-3 py-2 font-mono text-slate-800">@{s.username}</td>
                    <td className="px-3 py-2 font-mono text-slate-600">{s.role_code}</td>
                    <td className="px-3 py-2">
                      <StatusBadge
                        label={s.is_revoked ? 'REVOKED' : s.is_expired ? 'EXPIRED' : 'ACTIVE'}
                        tone={!s.is_revoked && !s.is_expired ? 'pass' : 'fail'}
                      />
                    </td>
                    <td className="px-3 py-2">
                      {!s.is_revoked && !s.is_expired && (
                        <button
                          type="button"
                          onClick={() => void adminRbacApi.revokeSession(s.id).then(loadAll)}
                          className="rounded border border-red-200 bg-red-50 px-2 py-0.5 text-[11px] font-medium text-red-800 cursor-pointer"
                        >
                          Revoke
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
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
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Global Security Audit & Centre Incidents
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Platform-wide authentication logs, permission denials, and centre-level examination incidents.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      {incidents.length > 0 && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <ShieldAlert className="h-4 w-4 text-amber-700" />
            Reported Centre Incidents ({incidents.length})
          </h2>
          <div className="space-y-2">
            {incidents.map((inc) => (
              <div key={inc.id} className="rounded border border-slate-200 bg-slate-50 p-3 text-xs">
                <div className="flex items-center justify-between font-mono font-semibold text-slate-900">
                  <span>
                    {inc.incident_code} · {inc.centre_code} · {inc.title}
                  </span>
                  <StatusBadge label={inc.severity.toUpperCase()} tone="warn" />
                </div>
                <p className="mt-1 text-slate-600">{inc.description}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-4 py-3 text-xs">
          <span className="font-semibold text-slate-800">Authentication & RBAC Audit Logs</span>
          <select
            value={outcome}
            onChange={(e) => setOutcome(e.target.value)}
            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs"
          >
            <option value="">All Outcomes</option>
            <option value="success">Success</option>
            <option value="denied">Denied</option>
            <option value="error">Error</option>
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-2.5">Actor</th>
                <th className="px-4 py-2.5">Role</th>
                <th className="px-4 py-2.5">Action</th>
                <th className="px-4 py-2.5">Resource</th>
                <th className="px-4 py-2.5">Outcome</th>
                <th className="px-4 py-2.5">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {audit.map((a) => (
                <tr key={a.id}>
                  <td className="px-4 py-2 font-mono text-slate-900">@{a.actor_username}</td>
                  <td className="px-4 py-2 font-mono text-slate-600">{a.actor_role}</td>
                  <td className="px-4 py-2 font-mono text-slate-800">{a.action}</td>
                  <td className="px-4 py-2 font-mono text-slate-600">
                    {a.resource_type}
                    {a.resource_id ? `:${a.resource_id}` : ''}
                  </td>
                  <td className="px-4 py-2">
                    <StatusBadge
                      label={a.outcome.toUpperCase()}
                      tone={a.outcome === 'success' ? 'pass' : 'fail'}
                    />
                  </td>
                  <td className="px-4 py-2 font-mono text-[11px] text-slate-500">
                    {new Date(a.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
