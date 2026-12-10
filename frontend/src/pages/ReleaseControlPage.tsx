import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  HardDriveDownload,
  KeyRound,
  Lock,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Unlock,
  UserCheck,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { getStoredAccessToken } from '../api/authClient';
import { api } from '../api/client';
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { StatusBadge } from '@/components/ui/status-badge';
import { CorbelPageHeader, CorbelSegmentedControl } from '@/components/ui/corbel-kit';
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
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type {
  AssignmentRegistry,
  CentreReleaseDashboardResponse,
  CentreReleaseDashboardRow,
  Exam,
  HardwareSecurityStatus,
  PaperLifecycleSummary,
  ReleaseEvent,
  ReleaseRequest,
  ReleaseToken,
  SmsReleaseCapsuleItem,
  Trustee,
} from '../types/api';

const RELEASE_CACHE_KEY = 'ghost_paper_release_ledger_cache_v1';
const PAGE_SIZE = 25;

interface CachedReleaseLedgerSnapshot {
  syncedAt: string;
  selectedExamId?: number;
  exams: Exam[];
  registries: AssignmentRegistry[];
  trustees: Trustee[];
  requests: ReleaseRequest[];
  activeRequestId: number | null;
  summary: CentreReleaseDashboardResponse['summary'];
  allCentreRows: CentreReleaseDashboardRow[];
}

function readReleaseCache(): CachedReleaseLedgerSnapshot | null {
  try {
    const raw = window.localStorage.getItem(RELEASE_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as CachedReleaseLedgerSnapshot;
    if (!Array.isArray(parsed.allCentreRows)) return null;
    return parsed;
  } catch {
    return null;
  }
}

function writeReleaseCache(snapshot: CachedReleaseLedgerSnapshot): void {
  try {
    window.localStorage.setItem(RELEASE_CACHE_KEY, JSON.stringify(snapshot));
  } catch {
    // Ignore storage quota errors cleanly
  }
}

function deduplicateCentreRows(rows: CentreReleaseDashboardRow[]): CentreReleaseDashboardRow[] {
  const seen = new Set<number>();
  const out: CentreReleaseDashboardRow[] = [];
  for (const row of rows) {
    if (seen.has(row.centre_id)) continue;
    seen.add(row.centre_id);
    out.push(row);
  }
  return out;
}

export function ReleaseControlPage() {
  const [exams, setExams] = useState<Exam[]>([]);
  const [registries, setRegistries] = useState<AssignmentRegistry[]>([]);
  const [trustees, setTrustees] = useState<Trustee[]>([]);
  const [requests, setRequests] = useState<ReleaseRequest[]>([]);
  const [activeRequest, setActiveRequest] = useState<ReleaseRequest | null>(null);
  const [tokens, setTokens] = useState<ReleaseToken[]>([]);
  const [centreSummary, setCentreSummary] = useState<CentreReleaseDashboardResponse['summary'] | null>(null);
  const [lifecycleSummary, setLifecycleSummary] = useState<PaperLifecycleSummary | null>(null);
  const [allCentreRows, setAllCentreRows] = useState<CentreReleaseDashboardRow[]>([]);
  const [events, setEvents] = useState<ReleaseEvent[]>([]);
  const [smsCapsules, setSmsCapsules] = useState<SmsReleaseCapsuleItem[]>([]);
  const [hwSecurity, setHwSecurity] = useState<HardwareSecurityStatus | null>(null);
  const [smsOnlyOffline, setSmsOnlyOffline] = useState(true);

  const [selectedExamId, setSelectedExamId] = useState<number | undefined>(undefined);
  const [releaseScope, setReleaseScope] = useState<string>('all_centres');
  const [windowMinutes, setWindowMinutes] = useState(240);
  const [adminToken, setAdminToken] = useState('');

  const [modeFilter, setModeFilter] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirmDialog, setConfirmDialog] = useState<
    | { kind: 'authorize' }
    | { kind: 'revoke_request' }
    | { kind: 'prestage' }
    | { kind: 'revoke_trustee'; trusteeId: number; trusteeCode: string }
    | null
  >(null);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [browserOffline, setBrowserOffline] = useState<boolean>(
    typeof navigator !== 'undefined' ? !navigator.onLine : false
  );
  const [usingCachedSnapshot, setUsingCachedSnapshot] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);

  const applyCachedSnapshot = useCallback((cache: CachedReleaseLedgerSnapshot) => {
    setExams(cache.exams);
    setRegistries(cache.registries);
    setTrustees(cache.trustees);
    setRequests(cache.requests);
    if (cache.selectedExamId !== undefined) {
      setSelectedExamId(cache.selectedExamId);
    }
    const matchedReq = cache.activeRequestId
      ? cache.requests.find((r) => r.id === cache.activeRequestId) ?? cache.requests[0] ?? null
      : cache.requests[0] ?? null;
    setActiveRequest(matchedReq);
    setCentreSummary(cache.summary);
    setAllCentreRows(deduplicateCentreRows(cache.allCentreRows));
    setUsingCachedSnapshot(true);
    setLastSyncedAt(cache.syncedAt);
  }, []);

  const loadAll = useCallback(async (preferredRequestId?: number) => {
    setLoading(true);
    setError(null);

    if (typeof navigator !== 'undefined' && !navigator.onLine) {
      const cache = readReleaseCache();
      if (cache) {
        applyCachedSnapshot(cache);
      } else {
        setError('Network signal unavailable and no cached centre ledger exists yet.');
      }
      setLoading(false);
      return;
    }

    try {
      const [examList, regList, trList, reqList, evList] = await Promise.all([
        api.listExams(),
        api.listRegistries(),
        api.listTrustees(),
        api.listReleaseRequests(),
        api.listReleaseEvents(25).catch(() => [] as ReleaseEvent[]),
      ]);
      setExams(examList);
      setRegistries(regList);
      setTrustees(trList);
      setRequests(reqList);
      setEvents(evList);

      const effectiveExamId = selectedExamId ?? examList[0]?.id;
      if (!selectedExamId && effectiveExamId !== undefined) {
        setSelectedExamId(effectiveExamId);
      }

      const committedForExam =
        regList.find((r) => r.exam_id === effectiveExamId && r.status === 'committed') ??
        regList[0] ??
        null;

      const targetReqId = preferredRequestId ?? activeRequest?.id;
      const currentReq = targetReqId
        ? reqList.find((r) => r.id === targetReqId) ?? reqList[0] ?? null
        : reqList[0] ?? null;
      setActiveRequest(currentReq);

      const [dashRes, tokList, lcSummary, smsRes] = await Promise.all([
        api.getCentreReleaseDashboard({
          request_id: currentReq?.id,
          registry_id: currentReq?.registry_id ?? committedForExam?.id,
          page: 1,
          page_size: 1000,
        }),
        currentReq?.status === 'authorized'
          ? api.listReleaseTokens(currentReq.id, { limit: 500 })
          : Promise.resolve([]),
        api.getPaperLifecycleSummary(effectiveExamId).catch(() => null),
        effectiveExamId !== undefined
          ? api.listSmsCapsules(effectiveExamId, adminToken.trim() || undefined).catch(() => null)
          : Promise.resolve(null),
      ]);

      const uniqueRows = deduplicateCentreRows(dashRes.items);
      const syncedAt = new Date().toISOString();
      setCentreSummary(dashRes.summary);
      setLifecycleSummary(lcSummary);
      setSmsCapsules(smsRes?.capsules ?? []);
      setHwSecurity(smsRes?.hardware_security ?? null);
      setAllCentreRows(uniqueRows);
      setTokens(tokList);
      setUsingCachedSnapshot(false);
      setLastSyncedAt(syncedAt);

      writeReleaseCache({
        syncedAt,
        selectedExamId: effectiveExamId,
        exams: examList,
        registries: regList,
        trustees: trList,
        requests: reqList,
        activeRequestId: currentReq?.id ?? null,
        summary: dashRes.summary,
        allCentreRows: uniqueRows,
      });
    } catch (err) {
      const cache = readReleaseCache();
      if (cache && cache.allCentreRows.length > 0) {
        applyCachedSnapshot(cache);
      } else {
        setError(err instanceof Error ? err.message : 'Failed to load release control room.');
      }
    } finally {
      setLoading(false);
    }
  }, [selectedExamId, activeRequest, applyCachedSnapshot]);

  useEffect(() => {
    void loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const onOffline = () => {
      setBrowserOffline(true);
      const cache = readReleaseCache();
      if (cache && allCentreRows.length === 0) {
        applyCachedSnapshot(cache);
      } else {
        setUsingCachedSnapshot(true);
      }
    };
    const onOnline = () => {
      setBrowserOffline(false);
      void loadAll();
    };
    window.addEventListener('offline', onOffline);
    window.addEventListener('online', onOnline);
    return () => {
      window.removeEventListener('offline', onOffline);
      window.removeEventListener('online', onOnline);
    };
  }, [allCentreRows.length, applyCachedSnapshot, loadAll]);

  const requireToken = (): string | null => {
    const manual = adminToken.trim();
    if (manual) return manual;
    if (getStoredAccessToken()) return '';
    setError('Enter the Custodian Admin Token to perform administrative release operations.');
    window.scrollTo({ top: 0, behavior: 'smooth' });
    return null;
  };

  const handleBootstrapTrustees = async () => {
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const registered = await api.bootstrapTrustees(tok);
      setTrustees(registered);
      setBanner(`Registered ${registered.length} release trustees with independent Ed25519 verification keys.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to bootstrap trustees.');
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeTrustee = async (trusteeId: number) => {
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.revokeTrustee(trusteeId, tok);
      setBanner(`Trustee ${updated.code} revoked.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to revoke trustee.');
    } finally {
      setBusy(false);
    }
  };

  const handleProvisionSmsCapsules = async () => {
    if (!selectedExamId) return;
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res = await api.provisionSmsCapsules(
        selectedExamId,
        { only_offline_centres: smsOnlyOffline },
        tok
      );
      setHwSecurity(res.hardware_security);
      setBanner(
        `Provisioned centre keys (K_c) and encrypted advance packages for ${res.provisioned_count} centres (${res.hardware_security.mode_label}).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to provision centre K_c vaults.');
    } finally {
      setBusy(false);
    }
  };

  const handleIssueSmsCapsules = async () => {
    if (!selectedExamId) return;
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res = await api.issueSmsCapsules(
        selectedExamId,
        { only_offline_centres: smsOnlyOffline, valid_minutes: windowMinutes },
        tok
      );
      setHwSecurity(res.hardware_security);
      setSmsCapsules(res.capsules);
      setBanner(
        `Issued ${res.issued_count} compact (<=200B) SMS/QR release capsules after 3-of-5 trustee authorization check.`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to issue SMS release capsules.');
    } finally {
      setBusy(false);
    }
  };

  const handleRetryCapsule = async (capsuleId: number) => {
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.retrySmsCapsule(capsuleId, tok);
      setBanner(`Retried capsule ${updated.capsule_code} (attempt #${updated.attempt_count}).`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to retry SMS capsule delivery.');
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeCapsule = async (capsuleId: number, capsuleCode: string) => {
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    try {
      await api.revokeSmsCapsule(capsuleId, 'Operator emergency capsule revocation', tok);
      setBanner(`Revoked SMS capsule ${capsuleCode}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to revoke SMS capsule.');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const created = await api.createReleaseRequest(
        {
          exam_id: selectedExamId,
          release_scope: releaseScope,
          window_minutes: windowMinutes,
          initiated_by: 'examination-controller',
        },
        tok
      );
      setActiveRequest(created);
      setBanner(`Created release request ${created.request_code} (quorum: 3-of-5 trustees).`);
      await loadAll(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create release request.');
    } finally {
      setBusy(false);
    }
  };

  const handleTrusteeSign = async (trusteeId: number) => {
    if (!activeRequest) return;
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const appr = await api.devSignTrusteeApproval(activeRequest.id, trusteeId, tok);
      setBanner(
        `Verified Ed25519 approval signature from ${appr.trustee_code} (${appr.trustee_name}).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Trustee approval failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleAuthorizeRelease = async () => {
    if (!activeRequest) return;
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res = await api.authorizeReleaseRequest(activeRequest.id, tok);
      setBanner(
        `Release authorized (${res.certificate.certificate_code}). Issued ${res.tokens_issued} compact binary tokens (≤${res.max_token_bytes} bytes).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Release authorization failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeRequest = async () => {
    if (!activeRequest) return;
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    try {
      await api.revokeReleaseRequest(activeRequest.id, 'Emergency custodian lock triggered', tok);
      setBanner(`Release request ${activeRequest.request_code} and issued tokens revoked.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Revocation failed.');
    } finally {
      setBusy(false);
    }
  };

  const handlePrestageOffline = async () => {
    const tok = requireToken();
    if (tok === null) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res = await api.prestageOfflineCentres({ exam_id: selectedExamId }, tok);
      setBanner(
        `Pre-staged ${res.offline_centres_prestaged} offline centres (encrypted packages, Merkle commitments/proofs, public keys, wrapped key envelopes).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Offline pre-staging failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleUnlockCentre = async (centreId: number, centreCode: string, mode: 'online' | 'offline') => {
    const tokRow = tokens.find((t) => t.centre_id === centreId);
    if (!tokRow) {
      setError(`No release token issued for ${centreCode} under active request.`);
      return;
    }
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res =
        mode === 'offline'
          ? await api.unlockOfflineCentre(centreCode, tokRow.token_b64)
          : await api.unlockOnlineCentre(centreId, tokRow.token_b64);
      setBanner(
        `${mode.toUpperCase()} unlock verified & succeeded for ${centreCode} (${String(
          res.receipt.token_bytes
        )}B token, ${String(res.receipt.question_count)} questions).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Unlock failed for ${centreCode}.`);
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const committedReg = registries.find((r) => r.exam_id === selectedExamId && r.status === 'committed') ?? registries[0] ?? null;
  const approvalsByTrustee = new Map(activeRequest?.approvals.map((a) => [a.trustee_id, a]) ?? []);
  const quorumReached = (activeRequest?.approval_count ?? 0) >= (activeRequest?.quorum_required ?? 3);

  const computedSummary = useMemo(() => {
    if (centreSummary) {
      return centreSummary;
    }
    const onlineCount = allCentreRows.filter((r) => r.connectivity_mode === 'online').length;
    const offlineCount = allCentreRows.filter((r) => r.connectivity_mode === 'offline').length;
    return {
      total_centres: allCentreRows.length,
      online_centres: onlineCount,
      offline_centres: offlineCount,
      envelopes_ready: allCentreRows.filter((r) => r.envelope_ready).length,
      offline_prestaged: allCentreRows.filter((r) => r.prestaged_offline).length,
      tokens_issued: allCentreRows.filter((r) => r.token_issued).length,
      unlocked_centres: allCentreRows.filter((r) => r.unlocked).length,
    };
  }, [centreSummary, allCentreRows]);

  const filteredCentreRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allCentreRows.filter((row) => {
      if (modeFilter && row.connectivity_mode !== modeFilter) return false;
      if (!q) return true;
      return (
        row.centre_code.toLowerCase().includes(q) ||
        row.centre_name.toLowerCase().includes(q) ||
        row.city.toLowerCase().includes(q) ||
        row.region.toLowerCase().includes(q)
      );
    });
  }, [allCentreRows, modeFilter, search]);

  const totalFilteredPages = Math.max(1, Math.ceil(filteredCentreRows.length / PAGE_SIZE));
  const safePage = Math.min(page, totalFilteredPages);
  const pagedCentreRows = useMemo(() => {
    const offset = (safePage - 1) * PAGE_SIZE;
    return filteredCentreRows.slice(offset, offset + PAGE_SIZE);
  }, [filteredCentreRows, safePage]);

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Quorum & Distribution"
        title="Trustee Release & Offline Centre Control Room"
        description="3-of-5 independent Ed25519 trustee quorum, 178-byte binary release tokens, X25519 key wrapping, and offline centre unlocking."
        actions={
          <>
            <div className="gp-input flex items-center gap-2 px-2.5 py-1.5">
              <KeyRound className="h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="password"
                value={adminToken}
                onChange={(e) => setAdminToken(e.target.value)}
                placeholder={
                  getStoredAccessToken()
                    ? 'Optional X-Admin-Token (Super Admin session active)'
                    : 'Admin Token (dev: .keys/dev_admin_token.txt)'
                }
                aria-label="Custodian Admin Token"
                className="w-56 bg-transparent text-xs font-mono focus:outline-none"
              />
            </div>
            <button
              type="button"
              onClick={() => void loadAll()}
              className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </>
        }
      />

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {banner && (
        <div className="flex items-start gap-2 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700 dark:text-emerald-300">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700 dark:text-emerald-400" />
          <span>{banner}</span>
        </div>
      )}
      {(browserOffline || usingCachedSnapshot) && (
        <div className="flex items-start justify-between gap-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-700 dark:text-amber-300 dark:text-amber-300">
          <div className="flex items-start gap-2">
            <WifiOff className="mt-0.5 h-4 w-4 shrink-0 text-amber-700 dark:text-amber-400" />
            <div>
              <span className="font-semibold">
                {browserOffline
                  ? 'Browser Network Signal Unavailable — Offline Cache Active.'
                  : 'Using Locally Cached Centre Snapshot.'}
              </span>{' '}
              Centre mode filtering (All / Online / Offline) and search continue operating locally on{' '}
              <span className="font-mono font-semibold">{allCentreRows.length}</span> cached exam centres
              {lastSyncedAt ? ` (synced ${new Date(lastSyncedAt).toLocaleTimeString()})` : ''}.
            </div>
          </div>
          <span className="shrink-0 font-mono text-[11px] text-amber-700 dark:text-amber-300">Read-Only Cache</span>
        </div>
      )}

      {lifecycleSummary && lifecycleSummary.total_papers > 0 && (
        <section className="gp-card px-4 py-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-foreground">
              Paper Factory → Merkle → Release Pipeline ({lifecycleSummary.exam_code} · Job #{lifecycleSummary.active_job_id ?? '—'})
            </span>
            <span className="font-mono text-muted-foreground">
              Registry v{lifecycleSummary.latest_registry_version ?? '—'} · Outbox: {lifecycleSummary.outbox_status ?? 'manual'}
            </span>
          </div>
          <div className="mt-2 grid grid-cols-2 gap-2 font-mono sm:grid-cols-5">
            {(['GENERATED', 'MERKLE_REGISTERED', 'AWAITING_AUTHORIZATION', 'AUTHORIZED', 'RELEASED'] as const).map(
              (stage) => (
                <div key={stage} className="rounded-lg border border-border bg-muted/60 px-2.5 py-1.5">
                  <div className="text-[10px] text-muted-foreground">{stage}</div>
                  <div className="text-sm font-semibold text-foreground tabular-nums">
                    {lifecycleSummary.lifecycle_counts[stage] ?? 0}
                  </div>
                </div>
              )
            )}
          </div>
        </section>
      )}

      {/* 4-Column Release Metrics Strip */}
      {(allCentreRows.length > 0 || centreSummary) && (
        <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Release Metrics">
          <div className="gp-card p-4">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Trustee Quorum Policy</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-[var(--chart-2)] tabular-nums">
                {activeRequest ? `${activeRequest.approval_count} / ${activeRequest.quorum_required}` : `0 / 3`}
              </span>
              <StatusBadge
                size="sm"
                status={
                  activeRequest?.status === 'authorized' || quorumReached
                    ? 'success'
                    : (activeRequest?.approval_count ?? 0) > 0
                      ? 'in_progress'
                      : 'pending'
                }
                label={
                  activeRequest?.status === 'authorized'
                    ? 'Authorized'
                    : quorumReached
                      ? 'Quorum Ready'
                      : '3-of-5 Required'
                }
              />
            </div>
            <div className="mt-2 font-mono text-[11px] text-muted-foreground">
              {trustees.filter((t) => t.status === 'active').length} / {trustees.length} active trustees registered
            </div>
          </div>

          <div className="gp-card p-4">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Centre Topology</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-foreground tabular-nums">
                {computedSummary.online_centres} / {computedSummary.offline_centres}
              </span>
              <span className="font-mono text-xs text-muted-foreground">Online / Offline</span>
            </div>
            <div className="mt-2 font-mono text-[11px] text-muted-foreground">
              {computedSummary.offline_prestaged} offline vaults pre-staged · {computedSummary.envelopes_ready} key envelopes
            </div>
          </div>

          <div className="gp-card p-4">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Compact Binary Tokens</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-foreground tabular-nums">
                {computedSummary.tokens_issued}
              </span>
              <span className="font-mono text-xs text-emerald-700 dark:text-emerald-400">
                {tokens[0] ? `${tokens[0].token_byte_length} B / 200 B max` : '≤200 B binary'}
              </span>
            </div>
            <div className="mt-2 font-mono text-[11px] text-muted-foreground">
              Ed25519 authenticated · 128-bit replay nonce
            </div>
          </div>

          <div className="gp-card p-4">
            <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Centres Unlocked</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-foreground tabular-nums">
                {computedSummary.unlocked_centres} / {computedSummary.total_centres}
              </span>
              <StatusBadge
                size="sm"
                status={computedSummary.unlocked_centres > 0 ? 'in_progress' : 'pending'}
                label={computedSummary.unlocked_centres > 0 ? 'Active Unlock' : 'All Locked'}
              />
            </div>
            <div className="mt-2 font-mono text-[11px] text-muted-foreground">
              Zero master secrets or plaintext keys exposed
            </div>
          </div>
        </section>
      )}

      {/* Release Management + Trustee Dashboard */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Release Request & Authorization Controls */}
        <section className="gp-card p-5 lg:col-span-5">
          <div className="mb-3 flex items-center justify-between border-b border-border/70 pb-3">
            <h2 className="text-base font-semibold text-foreground">Release Management</h2>
            {committedReg ? (
              <StatusBadge size="sm" status="success" label={`Merkle v${committedReg.registry_version} Ready`} />
            ) : (
              <StatusBadge size="sm" status="failed" label="No Committed Registry" />
            )}
          </div>

          <form onSubmit={(e) => void handleCreateRequest(e)} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="rel-exam" className="block text-xs font-medium text-foreground/90">
                  Exam
                </label>
                <select
                  id="rel-exam"
                  value={selectedExamId ?? ''}
                  onChange={(e) => setSelectedExamId(Number(e.target.value))}
                  className="gp-input mt-1 w-full px-2.5 py-1.5 text-xs"
                >
                  {exams.map((ex) => (
                    <option key={ex.id} value={ex.id}>
                      {ex.code}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="rel-scope" className="block text-xs font-medium text-foreground/90">
                  Release Scope
                </label>
                <select
                  id="rel-scope"
                  value={releaseScope}
                  onChange={(e) => setReleaseScope(e.target.value)}
                  className="gp-input mt-1 w-full px-2.5 py-1.5 text-xs"
                >
                  <option value="all_centres">All Centres ({computedSummary.total_centres})</option>
                  <option value="online_only">Online Only ({computedSummary.online_centres})</option>
                  <option value="offline_only">Offline Only ({computedSummary.offline_centres})</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="rel-win" className="block text-xs font-medium text-foreground/90">
                  Release Window (min)
                </label>
                <input
                  id="rel-win"
                  type="number"
                  min={5}
                  max={10080}
                  value={windowMinutes}
                  onChange={(e) => setWindowMinutes(Number(e.target.value))}
                  className="gp-input mt-1 w-full px-2.5 py-1.5 font-mono text-xs"
                />
              </div>
              <div className="flex items-end">
                <button
                  type="submit"
                  disabled={busy || !committedReg}
                  className="gp-btn-primary w-full px-3 py-2 text-xs cursor-pointer"
                >
                  Create Release Request
                </button>
              </div>
            </div>
          </form>

          {requests.length > 0 && (
            <div className="mt-4 space-y-3 border-t border-border/70 pt-4">
              <div>
                <label htmlFor="rel-active" className="block text-xs font-medium text-foreground/90">
                  Active Release Request
                </label>
                <select
                  id="rel-active"
                  value={activeRequest?.id ?? ''}
                  onChange={(e) => {
                    const nextId = Number(e.target.value);
                    const found = requests.find((r) => r.id === nextId) ?? null;
                    setActiveRequest(found);
                    void loadAll(nextId);
                  }}
                  className="gp-input mt-1 w-full px-2.5 py-1.5 font-mono text-xs"
                >
                  {requests.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.request_code} · {r.status} ({r.approval_count}/{r.quorum_required})
                    </option>
                  ))}
                </select>
              </div>

              {activeRequest && (
                <div className="rounded-xl border border-border bg-muted/60 p-3 text-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-foreground">
                      {activeRequest.request_code}
                    </span>
                    <StatusBadge
                      size="sm"
                      status={
                        activeRequest.status === 'authorized'
                          ? 'success'
                          : activeRequest.status === 'expired'
                            ? 'expired'
                            : activeRequest.status === 'revoked'
                              ? 'failed'
                              : activeRequest.approval_count > 0
                                ? 'in_progress'
                                : 'pending'
                      }
                      label={activeRequest.status.toUpperCase()}
                    />
                  </div>
                  <div className="font-mono text-[11px] text-muted-foreground">
                    Scope: {activeRequest.release_scope} · Registry v{activeRequest.registry_version} · Expires{' '}
                    {new Date(activeRequest.expires_at).toLocaleString()}
                  </div>
                  <div className="truncate font-mono text-[11px] text-muted-foreground">
                    Root: {activeRequest.merkle_root}
                  </div>

                  <div className="flex flex-wrap gap-2 pt-1">
                    {activeRequest.status === 'pending' && (
                      <button
                        type="button"
                        disabled={busy || !quorumReached}
                        onClick={() => setConfirmDialog({ kind: 'authorize' })}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-40 cursor-pointer"
                        title={
                          quorumReached
                            ? 'Verify registry + packages and issue release tokens'
                            : 'Requires 3 verified trustee signatures before authorization'
                        }
                      >
                        <ShieldCheck className="h-3.5 w-3.5" />
                        Authorize Release &amp; Issue Tokens
                      </button>
                    )}
                    {activeRequest.status !== 'revoked' && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setConfirmDialog({ kind: 'revoke_request' })}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-destructive/35 bg-card px-3 py-1.5 text-xs font-medium text-destructive hover:bg-destructive/10 cursor-pointer"
                      >
                        <AlertTriangle className="h-3.5 w-3.5" />
                        Emergency Revoke
                      </button>
                    )}
                  </div>

                  {activeRequest.certificate && (
                    <div className="mt-2 rounded-lg border border-emerald-500/25 bg-emerald-500/10 p-2 font-mono text-[11px] text-emerald-700 dark:text-emerald-300">
                      Certificate: <strong>{activeRequest.certificate.certificate_code}</strong> ·{' '}
                      {activeRequest.certificate.approval_count} trustee signatures verified
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          <div className="mt-4 border-t border-border/70 pt-3">
            <button
              type="button"
              disabled={busy || !committedReg}
              onClick={() => setConfirmDialog({ kind: 'prestage' })}
              className="gp-btn-secondary w-full px-3.5 py-2 text-xs cursor-pointer"
            >
              <HardDriveDownload className="h-4 w-4" />
              Pre-Stage All Offline Centres ({computedSummary.offline_centres} Vaults)
            </button>
          </div>
        </section>

        {/* 5-Trustee Approval Panel */}
        <section className="gp-card p-5 lg:col-span-7">
          <div className="mb-3 flex items-center justify-between border-b border-border/70 pb-3">
            <div className="flex items-center gap-2">
              <UserCheck className="h-4.5 w-4.5 text-[var(--chart-2)]" />
              <h2 className="text-base font-semibold text-foreground">
                Five-Trustee Release Authorization (3-of-5 Policy)
              </h2>
            </div>
            {trustees.length < 5 && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleBootstrapTrustees()}
                className="gp-btn-primary px-3 py-1.5 text-xs cursor-pointer"
              >
                Register 5 Trustees
              </button>
            )}
          </div>

          {loading && trustees.length === 0 ? (
            <div className="h-48 animate-pulse rounded-lg bg-muted" />
          ) : trustees.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
              No trustees registered yet. Enter Custodian Admin Token and click <strong>Register 5 Trustees</strong>.
            </div>
          ) : (
            <div className="divide-y divide-[#F4F4F5]">
              {trustees.map((t) => {
                const appr = approvalsByTrustee.get(t.id);
                return (
                  <div key={t.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-foreground">{t.code}</span>
                        <span className="text-sm font-medium text-foreground">{t.name}</span>
                        <StatusBadge
                          size="sm"
                          status={t.status === 'active' ? 'success' : 'failed'}
                          label={t.status === 'active' ? 'Active Key' : 'Revoked'}
                        />
                        {appr && (
                          <StatusBadge size="sm" status="success" label="Signature Verified" />
                        )}
                      </div>
                      <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                        {t.role} · Key {t.key_id}
                        {appr ? ` · Approved ${new Date(appr.approved_at).toLocaleTimeString()}` : ''}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {activeRequest && activeRequest.status === 'pending' && t.status === 'active' && !appr && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleTrusteeSign(t.id)}
                          className="rounded-lg border border-border bg-accent px-2.5 py-1 text-xs font-medium text-foreground hover:bg-accent/80 cursor-pointer"
                        >
                          Sign &amp; Approve
                        </button>
                      )}
                      {t.status === 'active' && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            setConfirmDialog({
                              kind: 'revoke_trustee',
                              trusteeId: t.id,
                              trusteeCode: t.code,
                            })
                          }
                          className="rounded-lg border border-border px-2 py-1 text-[11px] text-muted-foreground hover:bg-destructive/10 hover:text-destructive cursor-pointer"
                        >
                          Revoke Key
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>

      {/* Centre Release & Offline/Online Unlock Explorer */}
      <section className="gp-card overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-foreground">
              Centre Release &amp; Offline/Online Unlock Ledger ({filteredCentreRows.length.toLocaleString()} Centres)
            </h2>
            <p className="text-xs text-muted-foreground">
              {computedSummary.online_centres} online + {computedSummary.offline_centres} offline centres ({computedSummary.total_centres} unique committed). Mode filter operates locally when offline.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="search"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search CTR-001 or CTR-401..."
                className="gp-input py-1 pr-2.5 pl-8 text-xs"
              />
            </div>
            <CorbelSegmentedControl
              ariaLabel="Filter by connectivity mode"
              size="sm"
              value={modeFilter}
              onChange={(val) => {
                setModeFilter(val);
                setPage(1);
              }}
              items={[
                { id: '', label: 'All', count: computedSummary.total_centres },
                { id: 'online', label: 'Online', count: computedSummary.online_centres },
                { id: 'offline', label: 'Offline', count: computedSummary.offline_centres },
              ]}
            />
          </div>
        </div>

        <Table containerClassName="max-h-[560px] overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Centre</TableHead>
              <TableHead>Mode</TableHead>
              <TableHead>Pre-Stage / Envelope</TableHead>
              <TableHead>Release Token</TableHead>
              <TableHead>Unlock State</TableHead>
              <TableHead className="text-right">Verify &amp; Unlock</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {pagedCentreRows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={6} className="px-4 py-8 text-center text-muted-foreground">
                  {loading && allCentreRows.length === 0
                    ? 'Loading centre release ledger...'
                    : 'No centres match the selected connectivity mode or search filter.'}
                </TableCell>
              </TableRow>
            ) : (
              pagedCentreRows.map((row) => (
                <TableRow key={row.centre_id}>
                  <TableCell>
                    <div className="font-mono font-semibold text-foreground">{row.centre_code}</div>
                    <div className="text-[11px] text-muted-foreground">
                      {row.city} · {row.region}
                    </div>
                  </TableCell>
                  <TableCell>
                    {row.connectivity_mode === 'offline' ? (
                      <span className="inline-flex items-center gap-1 rounded-md border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] font-medium text-amber-700 dark:text-amber-300">
                        <WifiOff className="h-3 w-3" />
                        offline
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-md border border-border bg-accent px-2 py-0.5 font-mono text-[11px] font-medium text-[var(--chart-2)]">
                        <Wifi className="h-3 w-3" />
                        online
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="font-mono text-[11px] text-foreground/90">
                    <div>Envelope: {row.envelope_ready ? 'Ready' : 'Pending'}</div>
                    {row.connectivity_mode === 'offline' && (
                      <div className={row.prestaged_offline ? 'text-emerald-700 dark:text-emerald-400' : 'text-muted-foreground'}>
                        Vault: {row.prestaged_offline ? 'Pre-Staged' : 'Not Staged'}
                      </div>
                    )}
                  </TableCell>
                  <TableCell className="font-mono text-[11px] tabular-nums text-foreground/90">
                    {row.token_issued ? (
                      <span>
                        {row.token_byte_length} B ({row.token_status})
                      </span>
                    ) : (
                      <span className="text-muted-foreground">Not Issued</span>
                    )}
                  </TableCell>
                  <TableCell>
                    {row.unlocked ? (
                      <StatusBadge size="sm" status="success" label="Unlocked Locally" />
                    ) : (
                      <StatusBadge size="sm" status="pending" label="Locked" />
                    )}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="inline-flex items-center gap-2">
                      <Dialog>
                        <DialogTrigger asChild>
                          <Button size="sm" variant="outline">
                            View Details
                          </Button>
                        </DialogTrigger>
                        <DialogContent className="max-w-lg">
                          <DialogHeader>
                            <DialogTitle>Centre Custody · {row.centre_code}</DialogTitle>
                            <DialogDescription>
                              {row.city}, {row.region} · Mode: {row.connectivity_mode.toUpperCase()}
                            </DialogDescription>
                          </DialogHeader>
                          <div className="grid grid-cols-2 gap-3 text-xs">
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Key Envelope</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {row.envelope_ready ? 'Wrapped Ready' : 'Pending'}
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Offline Vault</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {row.connectivity_mode === 'offline'
                                  ? row.prestaged_offline
                                    ? 'Pre-Staged'
                                    : 'Not Staged'
                                  : 'Online Delivery'}
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Compact Binary Token</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {row.token_issued ? `${row.token_byte_length} B (${row.token_status})` : 'Not Issued'}
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Unlock State</div>
                              <div className="mt-1">
                                <StatusBadge
                                  size="sm"
                                  status={row.unlocked ? 'success' : 'pending'}
                                  label={row.unlocked ? 'Unlocked Locally' : 'Locked'}
                                />
                              </div>
                            </div>
                          </div>
                        </DialogContent>
                      </Dialog>
                      {row.token_issued && !row.unlocked ? (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busy || (row.connectivity_mode === 'online' && browserOffline)}
                          onClick={() =>
                            void handleUnlockCentre(row.centre_id, row.centre_code, row.connectivity_mode)
                          }
                        >
                          <Unlock className="h-3 w-3" />
                          {row.connectivity_mode === 'offline' ? 'Offline Unlock' : 'Online Unlock'}
                        </Button>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
                          <Lock className="h-3 w-3" />
                          {row.unlocked ? 'Completed' : 'Awaiting Auth'}
                        </span>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
          <TableFooter>
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={6} className="px-4 py-3 text-xs font-normal text-muted-foreground">
                <div className="flex items-center justify-between">
                  <div className="tabular-nums">
                    Page <span className="font-mono font-semibold text-foreground">{safePage}</span> of{' '}
                    <span className="font-mono font-semibold text-foreground">{totalFilteredPages}</span> ({filteredCentreRows.length} centres)
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={safePage <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                    >
                      <ChevronLeft className="h-3.5 w-3.5" />
                      Prev
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={safePage >= totalFilteredPages}
                      onClick={() => setPage((p) => Math.min(totalFilteredPages, p + 1))}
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
      </section>

      {/* Offline SMS Release Capsules (<=200B, Zero-Internet Fallback + Demo Mode) */}
      <section className="gp-card overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-border px-5 py-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-foreground">
                Offline SMS &amp; QR Release Capsules (&le;200 B)
              </h2>
              <StatusBadge
                size="sm"
                status={hwSecurity?.hardware_backed ? 'success' : 'pending'}
                label={hwSecurity?.mode_label ?? 'Software Keystore (No TPM)'}
              />
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              Two-layer envelope (K_p wrapped under per-centre K_c, signed Ed25519). Zero external SMS API keys
              required in Mock/Demo mode; QR fallback carries the identical binary payload.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground cursor-pointer">
              <input
                type="checkbox"
                checked={smsOnlyOffline}
                onChange={(e) => setSmsOnlyOffline(e.target.checked)}
                className="rounded border-border"
              />
              Offline centres only (20%)
            </label>
            <Button
              size="sm"
              variant="outline"
              disabled={busy || !selectedExamId}
              onClick={() => void handleProvisionSmsCapsules()}
            >
              <KeyRound className="h-3.5 w-3.5" />
              Provision Centre K_c
            </Button>
            <Button
              size="sm"
              disabled={busy || !selectedExamId || activeRequest?.status !== 'authorized'}
              onClick={() => void handleIssueSmsCapsules()}
              title={
                activeRequest?.status === 'authorized'
                  ? 'Issue <=200B SMS capsules using verified 3-of-5 trustee quorum'
                  : 'Requires an authorized 3-of-5 release request'
              }
            >
              Issue SMS Capsules ({smsCapsules.length})
            </Button>
          </div>
        </div>

        <Table containerClassName="max-h-72 overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Capsule / Centre</TableHead>
              <TableHead>Size / Epoch</TableHead>
              <TableHead>Provider</TableHead>
              <TableHead>Delivery &amp; Ack</TableHead>
              <TableHead className="text-right">Demo Inspect &amp; Controls</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {smsCapsules.length === 0 ? (
              <TableRow>
                <TableCell colSpan={5} className="px-4 py-6 text-center text-muted-foreground">
                  No SMS release capsules issued yet. Provision K_c vaults, authorize 3-of-5 release, and issue capsules.
                </TableCell>
              </TableRow>
            ) : (
              smsCapsules.slice(0, 50).map((cap) => (
                <TableRow key={cap.id}>
                  <TableCell>
                    <div className="font-mono font-semibold text-foreground">{cap.capsule_code}</div>
                    <div className="text-[11px] text-muted-foreground">
                      {cap.centre_code ?? `Centre #${cap.centre_id}`} · Paper #{cap.paper_id} v{cap.paper_version}
                    </div>
                  </TableCell>
                  <TableCell className="font-mono tabular-nums text-muted-foreground">
                    {cap.capsule_byte_length} B · Epoch #{cap.epoch}
                    <div className="text-[10px]">
                      {cap.sms_segments.length} SMS segment{cap.sms_segments.length === 1 ? '' : 's'}
                    </div>
                  </TableCell>
                  <TableCell className="font-mono text-muted-foreground">
                    {cap.provider_name}
                    <div className="text-[10px]">{cap.recipient_phone ?? 'no-phone'}</div>
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-col gap-1">
                      <StatusBadge
                        size="sm"
                        status={
                          cap.delivery_status === 'revoked'
                            ? 'failed'
                            : cap.centre_acknowledged
                              ? 'success'
                              : cap.delivery_status === 'sent'
                                ? 'in_progress'
                                : 'pending'
                        }
                        label={
                          cap.centre_acknowledged
                            ? `ACK (${cap.ack_device_uid ?? 'agent'})`
                            : `${cap.delivery_status.toUpperCase()} (#${cap.attempt_count})`
                        }
                      />
                    </div>
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex items-center justify-end gap-1.5">
                      <Dialog>
                        <DialogTrigger asChild>
                          <Button size="sm" variant="outline">
                            SMS / QR Demo
                          </Button>
                        </DialogTrigger>
                        <DialogContent className="max-w-lg">
                          <DialogHeader>
                            <DialogTitle>Capsule {cap.capsule_code} ({cap.capsule_byte_length} B)</DialogTitle>
                            <DialogDescription>
                              Centre {cap.centre_code} · Epoch #{cap.epoch} · Valid until{' '}
                              {new Date(cap.valid_until).toLocaleString()}
                            </DialogDescription>
                          </DialogHeader>
                          <div className="space-y-3 text-xs">
                            <div className="rounded-lg border border-border bg-muted/50 p-3">
                              <div className="mb-1 font-semibold text-foreground">
                                Multipart SMS Segments ({cap.sms_segments.length})
                              </div>
                              {cap.sms_segments.map((seg, idx) => (
                                <pre
                                  key={idx}
                                  className="mt-1 break-all whitespace-pre-wrap rounded border border-border bg-background p-2 font-mono text-[10px] text-foreground"
                                >
                                  {seg}
                                </pre>
                              ))}
                            </div>
                            <div className="rounded-lg border border-border bg-muted/50 p-3">
                              <div className="mb-1 font-semibold text-foreground">QR Fallback Payload</div>
                              <pre className="break-all whitespace-pre-wrap rounded border border-border bg-background p-2 font-mono text-[10px] text-foreground">
                                {cap.qr_payload}
                              </pre>
                            </div>
                          </div>
                        </DialogContent>
                      </Dialog>
                      {cap.delivery_status !== 'revoked' && (
                        <>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busy}
                            onClick={() => void handleRetryCapsule(cap.id)}
                          >
                            Retry
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busy}
                            onClick={() => void handleRevokeCapsule(cap.id, cap.capsule_code)}
                          >
                            Revoke
                          </Button>
                        </>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </section>

      {/* Release Audit Events */}
      <section className="gp-card overflow-hidden">
        <div className="border-b border-border px-5 py-3">
          <h2 className="text-sm font-semibold text-foreground">Release &amp; Replay Protection Audit Log</h2>
        </div>
        <Table containerClassName="max-h-64 overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="h-9 px-4 py-2">Event</TableHead>
              <TableHead className="h-9 px-4 py-2">Mode</TableHead>
              <TableHead className="h-9 px-4 py-2">Outcome</TableHead>
              <TableHead className="h-9 px-4 py-2">Details</TableHead>
              <TableHead className="h-9 px-4 py-2">Timestamp</TableHead>
              <TableHead className="h-9 px-4 py-2 text-right">Inspect</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody className="font-mono text-[11px]">
            {events.map((ev) => (
              <TableRow key={ev.id}>
                <TableCell className="px-4 py-2 text-foreground">{ev.event_type}</TableCell>
                <TableCell className="px-4 py-2 text-muted-foreground">{ev.mode}</TableCell>
                <TableCell className="px-4 py-2">
                  <StatusBadge
                    size="sm"
                    status={ev.outcome === 'success' ? 'success' : 'failed'}
                    label={ev.outcome}
                  />
                </TableCell>
                <TableCell className="max-w-md truncate px-4 py-2 text-muted-foreground">
                  {JSON.stringify(ev.details)}
                </TableCell>
                <TableCell className="px-4 py-2 text-muted-foreground">
                  {new Date(ev.created_at).toLocaleString()}
                </TableCell>
                <TableCell className="px-4 py-2 text-right font-sans">
                  <Dialog>
                    <DialogTrigger asChild>
                      <Button size="sm" variant="outline">
                        View Details
                      </Button>
                    </DialogTrigger>
                    <DialogContent className="max-w-lg">
                      <DialogHeader>
                        <DialogTitle>Release Event #{ev.id}</DialogTitle>
                        <DialogDescription>
                          {ev.event_type} · Mode: {ev.mode} · {new Date(ev.created_at).toLocaleString()}
                        </DialogDescription>
                      </DialogHeader>
                      <pre className="max-h-72 overflow-auto rounded-lg border border-border bg-muted/60 p-3 font-mono text-[11px] text-foreground">
                        {JSON.stringify(ev.details, null, 2)}
                      </pre>
                    </DialogContent>
                  </Dialog>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </section>

      <ConfirmActionDialog
        open={Boolean(confirmDialog)}
        onOpenChange={(open) => !open && setConfirmDialog(null)}
        title={
          confirmDialog?.kind === 'authorize'
            ? 'Authorize examination release & issue tokens?'
            : confirmDialog?.kind === 'revoke_request'
              ? 'Trigger emergency release revocation?'
              : confirmDialog?.kind === 'revoke_trustee'
                ? `Revoke trustee ${confirmDialog.trusteeCode} signing key?`
                : 'Pre-stage offline centre vaults?'
        }
        description={
          confirmDialog?.kind === 'authorize'
            ? `This will verify all trustee approvals, check the Merkle commitment for ${activeRequest?.request_code ?? ''}, and issue compact <=200-byte binary release tokens.`
            : confirmDialog?.kind === 'revoke_request'
              ? `Emergency lock will permanently revoke release request ${activeRequest?.request_code ?? ''} and invalidate issued release tokens.`
              : confirmDialog?.kind === 'revoke_trustee'
                ? `Revoking ${confirmDialog.trusteeCode} invalidates future release signatures from this trustee key.`
                : `This will package encrypted key envelopes for all ${computedSummary.offline_centres} offline examination centres.`
        }
        confirmLabel={
          confirmDialog?.kind === 'authorize'
            ? 'Authorize Release'
            : confirmDialog?.kind === 'revoke_request'
              ? 'Confirm Revocation'
              : confirmDialog?.kind === 'revoke_trustee'
                ? 'Revoke Trustee Key'
                : 'Pre-Stage Vaults'
        }
        tone={
          confirmDialog?.kind === 'revoke_request' || confirmDialog?.kind === 'revoke_trustee'
            ? 'destructive'
            : 'default'
        }
        busy={busy}
        onConfirm={async () => {
          if (!confirmDialog) return;
          if (confirmDialog.kind === 'authorize') {
            await handleAuthorizeRelease();
          } else if (confirmDialog.kind === 'revoke_request') {
            await handleRevokeRequest();
          } else if (confirmDialog.kind === 'revoke_trustee') {
            await handleRevokeTrustee(confirmDialog.trusteeId);
          } else if (confirmDialog.kind === 'prestage') {
            await handlePrestageOffline();
          }
        }}
      />
    </div>
  );
}
