import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Link2,
  Plus,
  RefreshCw,
  Search,
  Server,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../api/client';
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { GhostLockdownPanel } from '../components/GhostLockdownPanel';
import { GhostRegenerationPanel } from '../components/GhostRegenerationPanel';
import { Button } from '@/components/ui/button';
import { CorbelPageHeader, CorbelSegmentedControl } from '@/components/ui/corbel-kit';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { StatusBadge, type StatusVariant } from '@/components/ui/status-badge';
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type {
  SentinelDevice,
  SentinelDeviceHealth,
  SentinelEscalationLabel,
  SentinelEventItem,
  SentinelIncident,
  SentinelIncidentDetail,
  SentinelIncidentStatus,
  SentinelOverview,
  SentinelSeverity,
} from '../types/api';

function severityBadge(sev: SentinelSeverity): { variant: StatusVariant; label: string } {
  switch (sev) {
    case 'critical':
      return { variant: 'failed', label: 'Critical' };
    case 'high':
      return { variant: 'pending', label: 'High' };
    case 'medium':
      return { variant: 'in_review', label: 'Medium' };
    case 'low':
      return { variant: 'in_progress', label: 'Low' };
    default:
      return { variant: 'expired', label: 'Info' };
  }
}

function deviceHealthBadge(health: SentinelDeviceHealth): { variant: StatusVariant; label: string } {
  switch (health) {
    case 'healthy':
      return { variant: 'success', label: 'Healthy' };
    case 'degraded':
      return { variant: 'pending', label: 'Degraded' };
    case 'flagged':
      return { variant: 'pending', label: 'Flagged' };
    case 'tampered':
      return { variant: 'failed', label: 'Tampered' };
    default:
      return { variant: 'expired', label: 'Offline' };
  }
}

function incidentStatusBadge(st: SentinelIncidentStatus): { variant: StatusVariant; label: string } {
  switch (st) {
    case 'open':
      return { variant: 'failed', label: 'Open' };
    case 'investigating':
      return { variant: 'in_review', label: 'Investigating' };
    case 'contained':
      return { variant: 'in_progress', label: 'Contained' };
    case 'resolved':
      return { variant: 'success', label: 'Resolved' };
    default:
      return { variant: 'expired', label: 'False Positive' };
  }
}

function escalationLabelText(label: SentinelEscalationLabel | 'none'): string {
  switch (label) {
    case 'warning_1':
      return 'Attempt 1 · Warning 1';
    case 'warning_2':
      return 'Attempt 2 · Warning 2';
    case 'critical_escalation':
      return 'Attempt 3 · Critical Escalation';
    case 'confirmed_compromise':
      return 'Confirmed Compromise';
    default:
      return 'Baseline Telemetry';
  }
}

function formatTs(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

const EVENT_TYPE_OPTIONS = [
  'unauthorized_file_access',
  'unexpected_file_modification',
  'unexpected_file_copy_export',
  'unauthorized_decryption_request',
  'unauthorized_key_access',
  'suspicious_file_deletion_or_replacement',
  'monitoring_service_interruption_or_tampering',
  'repeated_auth_failure',
  'benign_system_activity',
];

export function SentinelPage() {
  const [tab, setTab] = useState<'incidents' | 'events' | 'devices' | 'lockdown' | 'regeneration'>('incidents');
  const [overview, setOverview] = useState<SentinelOverview | null>(null);
  const [devices, setDevices] = useState<SentinelDevice[]>([]);
  const [incidents, setIncidents] = useState<SentinelIncident[]>([]);
  const [events, setEvents] = useState<SentinelEventItem[]>([]);
  const [eventsTotal, setEventsTotal] = useState(0);
  const [eventPage, setEventPage] = useState(1);
  const [eventTotalPages, setEventTotalPages] = useState(1);

  // Filters & sorting
  const [search, setSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState('all');
  const [eventTypeFilter, setEventTypeFilter] = useState('all');
  const [incidentStatusFilter, setIncidentStatusFilter] = useState('all');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [sortBy, setSortBy] = useState('timestamp');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  // Incident Detail modal
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detail, setDetail] = useState<SentinelIncidentDetail | null>(null);
  const [nextStatus, setNextStatus] = useState<SentinelIncidentStatus>('investigating');
  const [investigationNote, setInvestigationNote] = useState('');
  const [updatingStatus, setUpdatingStatus] = useState(false);
  const [confirmCloseOpen, setConfirmCloseOpen] = useState(false);

  // Device Enrollment modal
  const [enrollOpen, setEnrollOpen] = useState(false);
  const [enrolling, setEnrolling] = useState(false);
  const [enrollForm, setEnrollForm] = useState({
    centre_id: '',
    device_code: '',
    hostname: '',
    os_platform: 'windows',
    service_identity: 'ghost-sentinel-svc',
    public_key_pem: '',
  });

  const loadCore = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, devs, incs] = await Promise.all([
        api.getSentinelOverview(),
        api.listSentinelDevices(),
        api.listSentinelIncidents({
          severity: severityFilter,
          status: incidentStatusFilter,
        }),
      ]);
      setOverview(ov);
      setDevices(devs);
      setIncidents(incs);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [severityFilter, incidentStatusFilter]);

  const loadEvents = useCallback(async () => {
    try {
      const res = await api.listSentinelEvents({
        search: search.trim() || undefined,
        severity: severityFilter,
        event_type: eventTypeFilter,
        date_from: dateFrom ? new Date(dateFrom).toISOString() : undefined,
        date_to: dateTo ? new Date(dateTo).toISOString() : undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
        page: eventPage,
        page_size: 25,
      });
      setEvents(res.items);
      setEventsTotal(res.total);
      setEventTotalPages(res.total_pages);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [search, severityFilter, eventTypeFilter, dateFrom, dateTo, sortBy, sortDir, eventPage]);

  useEffect(() => {
    void loadCore();
  }, [loadCore]);

  useEffect(() => {
    void loadEvents();
  }, [loadEvents]);

  const refreshAll = async () => {
    await Promise.all([loadCore(), loadEvents()]);
  };

  const openIncident = async (incidentId: number) => {
    setDetailOpen(true);
    setDetailLoading(true);
    try {
      const d = await api.getSentinelIncidentDetail(incidentId);
      setDetail(d);
      setNextStatus(d.incident.status);
      setInvestigationNote(d.incident.investigation_notes ?? '');
    } catch (e) {
      setError((e as Error).message);
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  };

  const commitIncidentStatusUpdate = async () => {
    if (!detail) return;
    setUpdatingStatus(true);
    try {
      const updated = await api.updateSentinelIncident(detail.incident.id, {
        status: nextStatus,
        investigation_notes: investigationNote,
      });
      setDetail(updated);
      setBanner(
        `Incident ${updated.incident.incident_code} updated to ${updated.incident.status.toUpperCase()}.`,
      );
      await refreshAll();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUpdatingStatus(false);
    }
  };

  const handleIncidentStatusForm = (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    if (nextStatus === 'resolved' || nextStatus === 'false_positive') {
      setConfirmCloseOpen(true);
      return;
    }
    void commitIncidentStatusUpdate();
  };

  const handleEnrollDevice = async (e: React.FormEvent) => {
    e.preventDefault();
    setEnrolling(true);
    setError(null);
    try {
      const created = await api.enrollSentinelDevice({
        centre_id: Number(enrollForm.centre_id),
        device_code: enrollForm.device_code.trim(),
        hostname: enrollForm.hostname.trim(),
        os_platform: enrollForm.os_platform.trim(),
        service_identity: enrollForm.service_identity.trim(),
        public_key_pem: enrollForm.public_key_pem.trim(),
      });
      setEnrollOpen(false);
      setEnrollForm({
        centre_id: '',
        device_code: '',
        hostname: '',
        os_platform: 'windows',
        service_identity: 'ghost-sentinel-svc',
        public_key_pem: '',
      });
      setBanner(
        `Enrolled Sentinel monitoring device ${created.device_code} (${created.key_fingerprint.slice(0, 16)}…).`,
      );
      await refreshAll();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setEnrolling(false);
    }
  };

  const handleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((p) => (p === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(col);
      setSortDir(col === 'timestamp' ? 'desc' : 'asc');
    }
    setEventPage(1);
  };

  const sortIcon = (col: string) => {
    if (sortBy !== col) return <ArrowUpDown className="h-3.5 w-3.5 text-muted-foreground/60" />;
    return sortDir === 'asc' ? (
      <ArrowUp className="h-3.5 w-3.5 text-foreground" />
    ) : (
      <ArrowDown className="h-3.5 w-3.5 text-foreground" />
    );
  };

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Phase 1 Centre-Side Storage Monitoring"
        title="VAYRON Sentinel — Security Operations"
        description="Tamper-evident hash-chained telemetry from examination centre agents, multi-attempt escalation timelines, and disconnected event synchronization."
        badge={
          overview ? (
            overview.centres_flagged > 0 ? (
              <StatusBadge
                status="failed"
                label={`${overview.centres_flagged} Centre(s) Flagged`}
              />
            ) : (
              <StatusBadge status="success" label="All Monitored Centres Nominal" />
            )
          ) : undefined
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setEnrollOpen(true)}>
              <Plus className="h-3.5 w-3.5" />
              Enroll Agent Device
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void refreshAll()}
              disabled={loading}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </div>
        }
      />

      {error && (
        <div className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-xs text-destructive">
          {error}
        </div>
      )}

      {banner && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/5 px-4 py-3 text-xs text-emerald-700 dark:text-emerald-300">
          <ShieldCheck className="h-4 w-4 shrink-0" />
          <span>{banner}</span>
        </div>
      )}

      {/* Security Overview Strip */}
      <section aria-label="Security Overview" className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Registered Devices
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {overview?.total_devices ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Ed25519 authenticated</p>
        </div>

        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Healthy Agents
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-emerald-600 dark:text-emerald-400">
            {overview?.healthy_agents ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Heartbeat active</p>
        </div>

        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Offline Agents
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {overview?.offline_agents ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">
            Timeout {overview?.escalation_policy.offline_heartbeat_timeout_seconds ?? 180}s
          </p>
        </div>

        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Warning Events
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-amber-600 dark:text-amber-400">
            {overview?.warning_events ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Warning 1 &amp; Warning 2</p>
        </div>

        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Critical Incidents
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-destructive">
            {overview?.critical_incidents ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">
            Threshold {overview?.escalation_policy.attempt_threshold ?? 3} attempts
          </p>
        </div>

        <div className="gp-card p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Centres Flagged
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-destructive">
            {overview?.centres_flagged ?? 0}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">Pending investigation</p>
        </div>
      </section>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <CorbelSegmentedControl
          ariaLabel="VAYRON Sentinel Console Views"
          value={tab}
          onChange={setTab}
          items={[
            { id: 'incidents', label: 'Active Incidents', count: incidents.length },
            { id: 'events', label: 'Security Events', count: eventsTotal },
            { id: 'devices', label: 'Monitoring Agents', count: devices.length },
            { id: 'lockdown', label: 'Containment & Lockdown' },
            { id: 'regeneration', label: 'VAYRON Regeneration' },
          ]}
        />
        <span className="font-mono text-[11px] text-muted-foreground">
          Policy: {overview?.escalation_policy.attempt_threshold ?? 3} distinct suspicious attempts
          within {overview?.escalation_policy.warning_window_minutes ?? 30}m (dedup{' '}
          {overview?.escalation_policy.dedup_window_seconds ?? 60}s)
        </span>
      </div>

      {/* TAB 1: Active & Historical Incidents */}
      {tab === 'lockdown' && <GhostLockdownPanel onMutated={refreshAll} />}
      {tab === 'regeneration' && <GhostRegenerationPanel onMutated={refreshAll} />}

      {tab === 'incidents' && (
        <section className="gp-card overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border p-4">
            <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
              <ShieldAlert className="h-4 w-4 text-primary" />
              <span>Security Incidents &amp; Escalation Queue</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Filter incident severity"
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
                className="h-8 rounded-md border border-border bg-background px-2.5 text-xs text-foreground"
              >
                <option value="all">All Severities</option>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
              <select
                aria-label="Filter incident status"
                value={incidentStatusFilter}
                onChange={(e) => setIncidentStatusFilter(e.target.value)}
                className="h-8 rounded-md border border-border bg-background px-2.5 text-xs text-foreground"
              >
                <option value="all">All Statuses</option>
                <option value="open">Open</option>
                <option value="investigating">Investigating</option>
                <option value="contained">Contained</option>
                <option value="resolved">Resolved</option>
                <option value="false_positive">False Positive</option>
              </select>
            </div>
          </div>

          {incidents.length === 0 ? (
            <div className="p-10 text-center">
              <ShieldCheck className="mx-auto h-7 w-7 text-muted-foreground" />
              <p className="mt-2.5 text-sm font-medium text-foreground">
                No Matching Security Incidents
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                Escalatations from registered centre monitoring agents appear here automatically.
              </p>
            </div>
          ) : (
            <Table className="text-xs">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Incident ID</TableHead>
                  <TableHead>Affected Centre</TableHead>
                  <TableHead>Device</TableHead>
                  <TableHead>Related Paper</TableHead>
                  <TableHead>Events</TableHead>
                  <TableHead>Escalation</TableHead>
                  <TableHead>Severity</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {incidents.map((inc) => {
                  const sev = severityBadge(inc.severity);
                  const st = incidentStatusBadge(inc.status);
                  return (
                    <TableRow
                      key={inc.id}
                      className="cursor-pointer"
                      onClick={() => void openIncident(inc.id)}
                    >
                      <TableCell>
                        <div className="font-mono font-semibold text-foreground">
                          {inc.incident_code}
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate max-w-[220px]">
                          {inc.category.replace(/_/g, ' ')}
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="font-mono text-foreground">{inc.centre_code ?? `#${inc.centre_id}`}</div>
                        <div className="text-[11px] text-muted-foreground">{inc.centre_name}</div>
                      </TableCell>
                      <TableCell className="font-mono text-muted-foreground">
                        {inc.device_code ?? '—'}
                      </TableCell>
                      <TableCell className="font-mono text-muted-foreground">
                        {inc.paper_code
                          ? `${inc.paper_code} (v${inc.paper_version ?? 1})`
                          : inc.paper_version
                            ? `v${inc.paper_version}`
                            : '—'}
                      </TableCell>
                      <TableCell className="font-mono tabular-nums text-foreground">
                        {inc.event_count}
                      </TableCell>
                      <TableCell>
                        <span className="text-[11px] font-medium text-foreground">
                          {escalationLabelText(inc.escalation_label)}
                        </span>
                      </TableCell>
                      <TableCell>
                        <StatusBadge status={sev.variant} label={sev.label} size="sm" />
                      </TableCell>
                      <TableCell>
                        <StatusBadge status={st.variant} label={st.label} size="sm" />
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            void openIncident(inc.id);
                          }}
                        >
                          Investigate
                        </Button>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </section>
      )}

      {/* TAB 2: Append-Only Hash-Chained Security Events */}
      {tab === 'events' && (
        <section className="gp-card overflow-hidden">
          <div className="flex flex-col gap-3 border-b border-border p-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="relative flex-1 max-w-sm">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setEventPage(1);
                }}
                placeholder="Search event UUID, centre, device, actor, process…"
                className="h-9 w-full rounded-lg border border-border bg-background pl-8 pr-3 text-xs text-foreground placeholder:text-muted-foreground"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Filter by severity"
                value={severityFilter}
                onChange={(e) => {
                  setSeverityFilter(e.target.value);
                  setEventPage(1);
                }}
                className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs text-foreground"
              >
                <option value="all">All Severities</option>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
                <option value="info">Info (Benign)</option>
              </select>

              <select
                aria-label="Filter by event type"
                value={eventTypeFilter}
                onChange={(e) => {
                  setEventTypeFilter(e.target.value);
                  setEventPage(1);
                }}
                className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs text-foreground"
              >
                <option value="all">All Event Types</option>
                {EVENT_TYPE_OPTIONS.map((t) => (
                  <option key={t} value={t}>
                    {t.replace(/_/g, ' ')}
                  </option>
                ))}
              </select>

              <input
                type="date"
                aria-label="From date"
                value={dateFrom}
                onChange={(e) => {
                  setDateFrom(e.target.value);
                  setEventPage(1);
                }}
                className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs text-foreground"
              />
              <input
                type="date"
                aria-label="To date"
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  setEventPage(1);
                }}
                className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs text-foreground"
              />
            </div>
          </div>

          {events.length === 0 ? (
            <div className="p-10 text-center">
              <Activity className="mx-auto h-7 w-7 text-muted-foreground" />
              <p className="mt-2.5 text-sm font-medium text-foreground">No Security Events Found</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Events emitted by centre-side agents will appear here once ingested or synced.
              </p>
            </div>
          ) : (
            <Table className="text-xs">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Event ID / Seq</TableHead>
                  <TableHead>
                    <button
                      type="button"
                      onClick={() => handleSort('centre_code')}
                      className="inline-flex items-center gap-1 cursor-pointer"
                    >
                      Centre
                      {sortIcon('centre_code')}
                    </button>
                  </TableHead>
                  <TableHead>Device</TableHead>
                  <TableHead>Paper / Ver</TableHead>
                  <TableHead>
                    <button
                      type="button"
                      onClick={() => handleSort('event_type')}
                      className="inline-flex items-center gap-1 cursor-pointer"
                    >
                      Event Type
                      {sortIcon('event_type')}
                    </button>
                  </TableHead>
                  <TableHead>
                    <button
                      type="button"
                      onClick={() => handleSort('severity')}
                      className="inline-flex items-center gap-1 cursor-pointer"
                    >
                      Severity
                      {sortIcon('severity')}
                    </button>
                  </TableHead>
                  <TableHead>
                    <button
                      type="button"
                      onClick={() => handleSort('timestamp')}
                      className="inline-flex items-center gap-1 cursor-pointer"
                    >
                      Timestamp
                      {sortIcon('timestamp')}
                    </button>
                  </TableHead>
                  <TableHead>Sync &amp; Chain</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {events.map((ev) => {
                  const sev = severityBadge(ev.severity);
                  return (
                    <TableRow key={ev.event_id}>
                      <TableCell>
                        <div className="font-mono text-foreground">
                          {ev.event_id.slice(0, 8)}… #{ev.sequence_number}
                        </div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          SHA {ev.evidence_hash.slice(0, 12)}…
                        </div>
                      </TableCell>
                      <TableCell className="font-mono text-foreground">
                        {ev.centre_code ?? `#${ev.centre_id}`}
                      </TableCell>
                      <TableCell className="font-mono text-muted-foreground">
                        {ev.device_code ?? `#${ev.device_id}`}
                      </TableCell>
                      <TableCell className="font-mono text-muted-foreground">
                        {ev.paper_code
                          ? `${ev.paper_code} (v${ev.paper_version ?? 1})`
                          : ev.paper_version
                            ? `v${ev.paper_version}`
                            : '—'}
                      </TableCell>
                      <TableCell>
                        <div className="font-medium text-foreground">
                          {ev.event_type.replace(/_/g, ' ')}
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate max-w-[240px]">
                          {ev.actor_identity} · {ev.process_identity}
                        </div>
                      </TableCell>
                      <TableCell>
                        <StatusBadge status={sev.variant} label={sev.label} size="sm" />
                      </TableCell>
                      <TableCell className="font-mono text-[11px] text-muted-foreground">
                        {formatTs(ev.timestamp)}
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-col gap-1">
                          <StatusBadge
                            status={ev.chain_verified ? 'success' : 'failed'}
                            label={
                              ev.synchronization_status === 'buffered_reconciled'
                                ? 'Offline Synced'
                                : 'Chain Verified'
                            }
                            size="sm"
                          />
                          {ev.escalation_stage !== 'none' && (
                            <span className="font-mono text-[10px] text-muted-foreground">
                              {ev.escalation_stage}
                            </span>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
              <TableFooter>
                <TableRow>
                  <TableCell colSpan={8} className="bg-card">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>
                        Page <span className="font-mono text-foreground">{eventPage}</span> of{' '}
                        <span className="font-mono text-foreground">{eventTotalPages}</span> (
                        {eventsTotal} events)
                      </span>
                      <div className="flex items-center gap-1.5">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={eventPage <= 1}
                          onClick={() => setEventPage((p) => Math.max(1, p - 1))}
                        >
                          <ChevronLeft className="h-3.5 w-3.5" />
                          Prev
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={eventPage >= eventTotalPages}
                          onClick={() => setEventPage((p) => Math.min(eventTotalPages, p + 1))}
                        >
                          Next
                          <ChevronRight className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </div>
                  </TableCell>
                </TableRow>
              </TableFooter>
            </Table>
          )}
        </section>
      )}

      {/* TAB 3: Monitoring Agents Registry & Health */}
      {tab === 'devices' && (
        <section className="gp-card overflow-hidden">
          <div className="flex items-center justify-between border-b border-border p-4">
            <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
              <Server className="h-4 w-4 text-primary" />
              <span>Centre-Side Monitoring Agents ({devices.length})</span>
            </div>
          </div>

          {devices.length === 0 ? (
            <div className="p-10 text-center">
              <Server className="mx-auto h-7 w-7 text-muted-foreground" />
              <p className="mt-2.5 text-sm font-medium text-foreground">
                No Sentinel Agents Enrolled
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                Generate an Ed25519 device key on a centre host via{' '}
                <code className="font-mono">python -m app.sentinel_agent init-key</code> and enroll
                its public key here.
              </p>
            </div>
          ) : (
            <Table className="text-xs">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Device Code / UID</TableHead>
                  <TableHead>Centre</TableHead>
                  <TableHead>Host &amp; Identity</TableHead>
                  <TableHead>Key Fingerprint</TableHead>
                  <TableHead>Agent Health</TableHead>
                  <TableHead>Last Heartbeat</TableHead>
                  <TableHead>Last Sync</TableHead>
                  <TableHead>Seq / Backlog</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {devices.map((d) => {
                  const hb = deviceHealthBadge(d.health_status);
                  return (
                    <TableRow key={d.id}>
                      <TableCell>
                        <div className="font-mono font-semibold text-foreground">{d.device_code}</div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          {d.device_uid}
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="font-mono text-foreground">{d.centre_code}</div>
                        <div className="text-[11px] uppercase text-muted-foreground">
                          {d.connectivity_mode}
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="text-foreground">{d.hostname}</div>
                        <div className="font-mono text-[11px] text-muted-foreground">
                          {d.os_platform} · {d.service_identity}
                        </div>
                      </TableCell>
                      <TableCell className="font-mono text-[11px] text-muted-foreground">
                        {d.key_fingerprint.slice(0, 16)}…
                      </TableCell>
                      <TableCell>
                        <StatusBadge status={hb.variant} label={hb.label} size="sm" />
                      </TableCell>
                      <TableCell className="font-mono text-[11px] text-muted-foreground">
                        {formatTs(d.last_heartbeat_at)}
                      </TableCell>
                      <TableCell className="font-mono text-[11px] text-muted-foreground">
                        {formatTs(d.last_sync_at)}
                      </TableCell>
                      <TableCell className="font-mono tabular-nums text-foreground">
                        #{d.last_sequence_number} · {d.buffered_backlog_count} queued
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </section>
      )}

      {/* Incident Detail & Chronological Investigation Modal */}
      <Dialog open={detailOpen} onOpenChange={setDetailOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-4xl">
          <DialogHeader>
            <DialogTitle>
              {detail
                ? `${detail.incident.incident_code} — ${detail.incident.title}`
                : 'Security Incident Investigation'}
            </DialogTitle>
            <DialogDescription>
              {detail
                ? `Centre ${detail.incident.centre_code ?? detail.incident.centre_id} · Device ${detail.incident.device_code ?? 'Unassigned'} · ${escalationLabelText(detail.incident.escalation_label)}`
                : 'Chronological telemetry, hash-chain evidence, and investigation notes'}
            </DialogDescription>
          </DialogHeader>

          {detailLoading ? (
            <div className="space-y-3 py-6">
              <div className="h-24 animate-pulse rounded-xl bg-muted" />
              <div className="h-44 animate-pulse rounded-xl bg-muted" />
            </div>
          ) : detail ? (
            <div className="space-y-6 pt-1">
              {/* Incident Summary & Agent Health */}
              <div className="grid grid-cols-1 gap-4 rounded-xl border border-border bg-muted/30 p-4 md:grid-cols-2">
                <div className="space-y-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      status={severityBadge(detail.incident.severity).variant}
                      label={severityBadge(detail.incident.severity).label}
                      size="sm"
                    />
                    <StatusBadge
                      status={incidentStatusBadge(detail.incident.status).variant}
                      label={incidentStatusBadge(detail.incident.status).label}
                      size="sm"
                    />
                    {detail.incident.confirmed_compromise && (
                      <StatusBadge status="failed" label="Confirmed Compromise" size="sm" />
                    )}
                  </div>
                  <p className="text-foreground leading-relaxed">{detail.incident.summary}</p>
                  <p className="font-mono text-[11px] text-muted-foreground">
                    First seen: {formatTs(detail.incident.first_seen_at)} · Last seen:{' '}
                    {formatTs(detail.incident.last_seen_at)}
                  </p>
                </div>

                {detail.device && (
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                    <div>
                      <dt className="text-muted-foreground">Agent Device</dt>
                      <dd className="font-mono font-medium text-foreground">
                        {detail.device.device_code}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Agent Health</dt>
                      <dd className="mt-0.5">
                        <StatusBadge
                          status={deviceHealthBadge(detail.device.health_status).variant}
                          label={deviceHealthBadge(detail.device.health_status).label}
                          size="sm"
                        />
                      </dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Last Heartbeat</dt>
                      <dd className="font-mono text-foreground">
                        {formatTs(detail.device.last_heartbeat_at)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Last Sync</dt>
                      <dd className="font-mono text-foreground">
                        {formatTs(detail.device.last_sync_at)}
                      </dd>
                    </div>
                  </dl>
                )}
              </div>

              {/* Chronological Event Timeline with Evidence Hashes */}
              <div className="space-y-2.5">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Chronological Evidence Timeline ({detail.events.length} events)
                </h3>
                <div className="space-y-2.5">
                  {detail.events.map((ev) => {
                    const sev = severityBadge(ev.severity);
                    return (
                      <div
                        key={ev.event_id}
                        className="rounded-xl border border-border bg-card p-3.5 text-xs space-y-2"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono font-semibold text-foreground">
                              Seq #{ev.sequence_number}
                            </span>
                            <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground">
                              {ev.event_type}
                            </span>
                            <StatusBadge status={sev.variant} label={sev.label} size="sm" />
                            <span className="text-[11px] text-muted-foreground">
                              {escalationLabelText(ev.escalation_stage)}
                            </span>
                          </div>
                          <span className="font-mono text-[11px] text-muted-foreground">
                            {formatTs(ev.timestamp)}
                          </span>
                        </div>
                        <p className="text-foreground">{ev.description}</p>
                        <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-muted-foreground">
                          <span>Actor: {ev.actor_identity}</span>
                          <span>Process: {ev.process_identity}</span>
                          {ev.file_path_redacted && <span>Path: {ev.file_path_redacted}</span>}
                          <span>Sync: {ev.synchronization_status}</span>
                        </div>
                        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-muted/40 px-2.5 py-1.5 font-mono text-[10px] text-muted-foreground">
                          <Link2 className="h-3 w-3 shrink-0 text-emerald-600 dark:text-emerald-400" />
                          <span>Prev: {ev.previous_event_hash.slice(0, 16)}…</span>
                          <span>→</span>
                          <span className="text-foreground">
                            Evidence SHA-256: {ev.evidence_hash}
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Escalation & Admin Action Log */}
              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Escalation &amp; Administrative Action Log ({detail.actions.length})
                </h3>
                <div className="divide-y divide-border rounded-xl border border-border bg-card">
                  {detail.actions.map((a) => (
                    <div key={a.id} className="px-3.5 py-2.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-medium text-foreground">
                          @{a.actor_username} · {a.action_type}
                          {a.to_status ? ` → ${a.to_status}` : ''}
                        </span>
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {formatTs(a.created_at)}
                        </span>
                      </div>
                      <p className="mt-1 text-muted-foreground">{a.note}</p>
                    </div>
                  ))}
                </div>
              </div>

              {/* Investigation Status & Notes Form */}
              <form
                onSubmit={handleIncidentStatusForm}
                className="space-y-3 rounded-xl border border-border bg-muted/20 p-4"
              >
                <div className="text-xs font-semibold text-foreground">
                  Update Investigation Status &amp; Notes
                </div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <select
                    aria-label="Incident Investigation Status"
                    value={nextStatus}
                    onChange={(e) => setNextStatus(e.target.value as SentinelIncidentStatus)}
                    className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
                  >
                    <option value="open">Open</option>
                    <option value="investigating">Investigating</option>
                    <option value="contained">Contained</option>
                    <option value="resolved">Resolved</option>
                    <option value="false_positive">False Positive</option>
                  </select>
                  <input
                    type="text"
                    value={investigationNote}
                    onChange={(e) => setInvestigationNote(e.target.value)}
                    placeholder="Record investigation findings or containment action…"
                    className="sm:col-span-2 h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
                  />
                </div>
                <div className="flex justify-end">
                  <Button type="submit" size="sm" disabled={updatingStatus}>
                    {updatingStatus ? 'Saving…' : 'Update Incident'}
                  </Button>
                </div>
              </form>
            </div>
          ) : null}
        </DialogContent>
      </Dialog>

      {/* AlertDialog for Resolving / Closing Security Incidents */}
      <ConfirmActionDialog
        open={confirmCloseOpen}
        onOpenChange={setConfirmCloseOpen}
        title="Close Security Incident?"
        description={`Transitioning ${detail?.incident.incident_code ?? 'this incident'} to '${nextStatus}' clears the active investigation flag on the centre/device if no other flagged incidents remain open. The event chain and audit history remain preserved.`}
        confirmLabel="Confirm Status Change"
        busy={updatingStatus}
        onConfirm={commitIncidentStatusUpdate}
      />

      {/* Enroll Device Modal */}
      <Dialog open={enrollOpen} onOpenChange={setEnrollOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Enroll Centre Monitoring Agent</DialogTitle>
            <DialogDescription>
              Register a centre host&apos;s Ed25519 public key so VAYRON Sentinel can authenticate its
              heartbeats and hash-chained telemetry. Private keys remain strictly on the centre host.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleEnrollDevice} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <input
                required
                type="number"
                placeholder="Centre ID (e.g. 1)"
                value={enrollForm.centre_id}
                onChange={(e) => setEnrollForm({ ...enrollForm, centre_id: e.target.value })}
                className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
              />
              <input
                required
                placeholder="Device Code (e.g. SNT-CTR001-01)"
                value={enrollForm.device_code}
                onChange={(e) => setEnrollForm({ ...enrollForm, device_code: e.target.value })}
                className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
              />
              <input
                required
                placeholder="Hostname"
                value={enrollForm.hostname}
                onChange={(e) => setEnrollForm({ ...enrollForm, hostname: e.target.value })}
                className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
              />
              <input
                required
                placeholder="Service Identity"
                value={enrollForm.service_identity}
                onChange={(e) => setEnrollForm({ ...enrollForm, service_identity: e.target.value })}
                className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
              />
            </div>
            <textarea
              required
              rows={5}
              placeholder="-----BEGIN PUBLIC KEY-----&#10;...&#10;-----END PUBLIC KEY-----"
              value={enrollForm.public_key_pem}
              onChange={(e) => setEnrollForm({ ...enrollForm, public_key_pem: e.target.value })}
              className="w-full rounded-lg border border-border bg-background p-3 font-mono text-[11px] text-foreground"
            />
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setEnrollOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={enrolling}>
                {enrolling ? 'Enrolling…' : 'Enroll Device'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
