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
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type {
  AssignmentRegistry,
  CentreReleaseDashboardResponse,
  CentreReleaseDashboardRow,
  Exam,
  ReleaseEvent,
  ReleaseRequest,
  ReleaseToken,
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
  const [allCentreRows, setAllCentreRows] = useState<CentreReleaseDashboardRow[]>([]);
  const [events, setEvents] = useState<ReleaseEvent[]>([]);

  const [selectedExamId, setSelectedExamId] = useState<number | undefined>(undefined);
  const [releaseScope, setReleaseScope] = useState<string>('all_centres');
  const [windowMinutes, setWindowMinutes] = useState(240);
  const [adminToken, setAdminToken] = useState('');

  const [modeFilter, setModeFilter] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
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

      const [dashRes, tokList] = await Promise.all([
        api.getCentreReleaseDashboard({
          request_id: currentReq?.id,
          registry_id: currentReq?.registry_id ?? committedForExam?.id,
          page: 1,
          page_size: 1000,
        }),
        currentReq?.status === 'authorized'
          ? api.listReleaseTokens(currentReq.id, { limit: 500 })
          : Promise.resolve([]),
      ]);

      const uniqueRows = deduplicateCentreRows(dashRes.items);
      const syncedAt = new Date().toISOString();
      setCentreSummary(dashRes.summary);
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

  const requireToken = () => {
    if (!adminToken.trim()) {
      setError('Enter the Custodian Admin Token to perform administrative release operations.');
      return null;
    }
    return adminToken.trim();
  };

  const handleBootstrapTrustees = async () => {
    const tok = requireToken();
    if (!tok) return;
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
    if (!tok) return;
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

  const handleCreateRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    const tok = requireToken();
    if (!tok) return;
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
    if (!tok) return;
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
    if (!tok) return;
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
    if (!tok) return;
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
    if (!tok) return;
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
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Trustee Release &amp; Offline Centre Control Room
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            3-of-5 independent Ed25519 trustee quorum, 178-byte binary release tokens, X25519 key wrapping, and offline centre unlocking.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2 rounded-md border border-slate-300 bg-white px-2.5 py-1.5">
            <KeyRound className="h-3.5 w-3.5 text-slate-500" />
            <input
              type="password"
              value={adminToken}
              onChange={(e) => setAdminToken(e.target.value)}
              placeholder="Admin Token (dev: .keys/dev_admin_token.txt)"
              aria-label="Custodian Admin Token"
              className="w-56 text-xs font-mono focus:outline-none"
            />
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
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {banner && (
        <div className="flex items-start gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
          <span>{banner}</span>
        </div>
      )}
      {(browserOffline || usingCachedSnapshot) && (
        <div className="flex items-start justify-between gap-3 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-950">
          <div className="flex items-start gap-2">
            <WifiOff className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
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
          <span className="shrink-0 font-mono text-[11px] text-amber-800">Read-Only Cache</span>
        </div>
      )}

      {/* 4-Column Release Metrics Strip */}
      {(allCentreRows.length > 0 || centreSummary) && (
        <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Release Metrics">
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="text-xs font-medium text-slate-500">Trustee Quorum Policy</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                {activeRequest ? `${activeRequest.approval_count} / ${activeRequest.quorum_required}` : `0 / 3`}
              </span>
              <StatusBadge
                label={
                  activeRequest?.status === 'authorized'
                    ? 'Authorized'
                    : quorumReached
                      ? 'Quorum Ready'
                      : '3-of-5 Required'
                }
                tone={activeRequest?.status === 'authorized' || quorumReached ? 'pass' : 'warn'}
              />
            </div>
            <div className="mt-2 font-mono text-[11px] text-slate-500">
              {trustees.filter((t) => t.status === 'active').length} / {trustees.length} active trustees registered
            </div>
          </div>

          <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="text-xs font-medium text-slate-500">Centre Topology</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                {computedSummary.online_centres} / {computedSummary.offline_centres}
              </span>
              <span className="font-mono text-xs text-slate-500">Online / Offline</span>
            </div>
            <div className="mt-2 font-mono text-[11px] text-slate-500">
              {computedSummary.offline_prestaged} offline vaults pre-staged · {computedSummary.envelopes_ready} key envelopes
            </div>
          </div>

          <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="text-xs font-medium text-slate-500">Compact Binary Tokens</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                {computedSummary.tokens_issued}
              </span>
              <span className="font-mono text-xs text-emerald-700">
                {tokens[0] ? `${tokens[0].token_byte_length} B / 200 B max` : '≤200 B binary'}
              </span>
            </div>
            <div className="mt-2 font-mono text-[11px] text-slate-500">
              Ed25519 authenticated · 128-bit replay nonce
            </div>
          </div>

          <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="text-xs font-medium text-slate-500">Centres Unlocked</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                {computedSummary.unlocked_centres} / {computedSummary.total_centres}
              </span>
              <StatusBadge
                label={computedSummary.unlocked_centres > 0 ? 'Active Unlock' : 'All Locked'}
                tone={computedSummary.unlocked_centres > 0 ? 'info' : 'warn'}
              />
            </div>
            <div className="mt-2 font-mono text-[11px] text-slate-500">
              Zero master secrets or plaintext keys exposed
            </div>
          </div>
        </section>
      )}

      {/* Release Management + Trustee Dashboard */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Release Request & Authorization Controls */}
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-5">
          <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-3">
            <h2 className="text-base font-semibold text-slate-900">Release Management</h2>
            {committedReg ? (
              <StatusBadge label={`Merkle v${committedReg.registry_version} Ready`} tone="pass" />
            ) : (
              <StatusBadge label="No Committed Registry" tone="fail" />
            )}
          </div>

          <form onSubmit={(e) => void handleCreateRequest(e)} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="rel-exam" className="block text-xs font-medium text-slate-700">
                  Exam
                </label>
                <select
                  id="rel-exam"
                  value={selectedExamId ?? ''}
                  onChange={(e) => setSelectedExamId(Number(e.target.value))}
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  {exams.map((ex) => (
                    <option key={ex.id} value={ex.id}>
                      {ex.code}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="rel-scope" className="block text-xs font-medium text-slate-700">
                  Release Scope
                </label>
                <select
                  id="rel-scope"
                  value={releaseScope}
                  onChange={(e) => setReleaseScope(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="all_centres">All Centres ({computedSummary.total_centres})</option>
                  <option value="online_only">Online Only ({computedSummary.online_centres})</option>
                  <option value="offline_only">Offline Only ({computedSummary.offline_centres})</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="rel-win" className="block text-xs font-medium text-slate-700">
                  Release Window (min)
                </label>
                <input
                  id="rel-win"
                  type="number"
                  min={5}
                  max={10080}
                  value={windowMinutes}
                  onChange={(e) => setWindowMinutes(Number(e.target.value))}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5 font-mono text-xs"
                />
              </div>
              <div className="flex items-end">
                <button
                  type="submit"
                  disabled={busy || !committedReg}
                  className="w-full rounded-md bg-[#0D1B2A] px-3 py-2 text-xs font-medium text-white hover:bg-[#192D45] disabled:opacity-50 cursor-pointer"
                >
                  Create Release Request
                </button>
              </div>
            </div>
          </form>

          {requests.length > 0 && (
            <div className="mt-4 space-y-3 border-t border-slate-100 pt-4">
              <div>
                <label htmlFor="rel-active" className="block text-xs font-medium text-slate-700">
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
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                >
                  {requests.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.request_code} · {r.status} ({r.approval_count}/{r.quorum_required})
                    </option>
                  ))}
                </select>
              </div>

              {activeRequest && (
                <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-slate-900">
                      {activeRequest.request_code}
                    </span>
                    <StatusBadge
                      label={activeRequest.status.toUpperCase()}
                      tone={
                        activeRequest.status === 'authorized'
                          ? 'pass'
                          : activeRequest.status === 'revoked' || activeRequest.status === 'expired'
                            ? 'fail'
                            : 'warn'
                      }
                    />
                  </div>
                  <div className="font-mono text-[11px] text-slate-600">
                    Scope: {activeRequest.release_scope} · Registry v{activeRequest.registry_version} · Expires{' '}
                    {new Date(activeRequest.expires_at).toLocaleString()}
                  </div>
                  <div className="truncate font-mono text-[11px] text-slate-500">
                    Root: {activeRequest.merkle_root}
                  </div>

                  <div className="flex flex-wrap gap-2 pt-1">
                    {activeRequest.status === 'pending' && (
                      <button
                        type="button"
                        disabled={busy || !quorumReached}
                        onClick={() => void handleAuthorizeRelease()}
                        className="inline-flex items-center gap-1.5 rounded-md bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-40 cursor-pointer"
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
                        onClick={() => void handleRevokeRequest()}
                        className="inline-flex items-center gap-1.5 rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50 cursor-pointer"
                      >
                        <AlertTriangle className="h-3.5 w-3.5" />
                        Emergency Revoke
                      </button>
                    )}
                  </div>

                  {activeRequest.certificate && (
                    <div className="mt-2 rounded border border-emerald-200 bg-emerald-50 p-2 font-mono text-[11px] text-emerald-900">
                      Certificate: <strong>{activeRequest.certificate.certificate_code}</strong> ·{' '}
                      {activeRequest.certificate.approval_count} trustee signatures verified
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          <div className="mt-4 border-t border-slate-100 pt-3">
            <button
              type="button"
              disabled={busy || !committedReg}
              onClick={() => void handlePrestageOffline()}
              className="flex w-full items-center justify-center gap-2 rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
            >
              <HardDriveDownload className="h-4 w-4" />
              Pre-Stage All Offline Centres ({computedSummary.offline_centres} Vaults)
            </button>
          </div>
        </section>

        {/* 5-Trustee Approval Panel */}
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-7">
          <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              <UserCheck className="h-4.5 w-4.5 text-slate-700" />
              <h2 className="text-base font-semibold text-slate-900">
                Five-Trustee Release Authorization (3-of-5 Policy)
              </h2>
            </div>
            {trustees.length < 5 && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleBootstrapTrustees()}
                className="rounded-md bg-[#0D1B2A] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#192D45] cursor-pointer"
              >
                Register 5 Trustees
              </button>
            )}
          </div>

          {loading && trustees.length === 0 ? (
            <div className="h-48 animate-pulse rounded bg-slate-100" />
          ) : trustees.length === 0 ? (
            <div className="rounded border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">
              No trustees registered yet. Enter Custodian Admin Token and click <strong>Register 5 Trustees</strong>.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {trustees.map((t) => {
                const appr = approvalsByTrustee.get(t.id);
                return (
                  <div key={t.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-slate-900">{t.code}</span>
                        <span className="text-sm font-medium text-slate-900">{t.name}</span>
                        <StatusBadge
                          label={t.status === 'active' ? 'Active Key' : 'Revoked'}
                          tone={t.status === 'active' ? 'pass' : 'fail'}
                        />
                        {appr && (
                          <StatusBadge label="Signature Verified" tone="pass" />
                        )}
                      </div>
                      <div className="mt-0.5 font-mono text-[11px] text-slate-500">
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
                          className="rounded border border-blue-300 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-800 hover:bg-blue-100 cursor-pointer"
                        >
                          Sign &amp; Approve
                        </button>
                      )}
                      {t.status === 'active' && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRevokeTrustee(t.id)}
                          className="rounded border border-slate-200 px-2 py-1 text-[11px] text-slate-600 hover:bg-red-50 hover:text-red-700 cursor-pointer"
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
      <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="flex flex-col gap-3 border-b border-slate-200 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Centre Release &amp; Offline/Online Unlock Ledger ({filteredCentreRows.length.toLocaleString()} Centres)
            </h2>
            <p className="text-xs text-slate-500">
              {computedSummary.online_centres} online + {computedSummary.offline_centres} offline centres ({computedSummary.total_centres} unique committed). Mode filter operates locally when offline.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="search"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search CTR-001 or CTR-401..."
                className="rounded-md border border-slate-300 py-1 pr-2.5 pl-8 text-xs"
              />
            </div>
            <select
              value={modeFilter}
              onChange={(e) => {
                setModeFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by connectivity mode"
              className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs"
            >
              <option value="">All Modes ({computedSummary.total_centres})</option>
              <option value="online">Online ({computedSummary.online_centres})</option>
              <option value="offline">Offline ({computedSummary.offline_centres})</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Centre</th>
                <th className="px-4 py-3">Mode</th>
                <th className="px-4 py-3">Pre-Stage / Envelope</th>
                <th className="px-4 py-3">Release Token</th>
                <th className="px-4 py-3">Unlock State</th>
                <th className="px-4 py-3 text-right">Verify &amp; Unlock</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {pagedCentreRows.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    {loading && allCentreRows.length === 0
                      ? 'Loading centre release ledger...'
                      : 'No centres match the selected connectivity mode or search filter.'}
                  </td>
                </tr>
              ) : (
                pagedCentreRows.map((row) => (
                  <tr key={row.centre_id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5">
                      <div className="font-mono font-semibold text-slate-900">{row.centre_code}</div>
                      <div className="text-[11px] text-slate-500">
                        {row.city} · {row.region}
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      {row.connectivity_mode === 'offline' ? (
                        <span className="inline-flex items-center gap-1 rounded border border-amber-200 bg-amber-50 px-2 py-0.5 font-mono text-[11px] font-medium text-amber-900">
                          <WifiOff className="h-3 w-3" />
                          offline
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded border border-sky-200 bg-sky-50 px-2 py-0.5 font-mono text-[11px] font-medium text-sky-900">
                          <Wifi className="h-3 w-3" />
                          online
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px]">
                      <div>Envelope: {row.envelope_ready ? 'Ready' : 'Pending'}</div>
                      {row.connectivity_mode === 'offline' && (
                        <div className={row.prestaged_offline ? 'text-emerald-700' : 'text-slate-400'}>
                          Vault: {row.prestaged_offline ? 'Pre-Staged' : 'Not Staged'}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px] tabular-nums">
                      {row.token_issued ? (
                        <span>
                          {row.token_byte_length} B ({row.token_status})
                        </span>
                      ) : (
                        <span className="text-slate-400">Not Issued</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      {row.unlocked ? (
                        <StatusBadge label="Unlocked Locally" tone="pass" />
                      ) : (
                        <StatusBadge label="Locked" tone="neutral" />
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {row.token_issued && !row.unlocked ? (
                        <button
                          type="button"
                          disabled={busy || (row.connectivity_mode === 'online' && browserOffline)}
                          onClick={() =>
                            void handleUnlockCentre(row.centre_id, row.centre_code, row.connectivity_mode)
                          }
                          className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-800 hover:bg-slate-50 cursor-pointer disabled:opacity-40"
                        >
                          <Unlock className="h-3 w-3" />
                          {row.connectivity_mode === 'offline' ? 'Offline Unlock' : 'Online Unlock'}
                        </button>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                          <Lock className="h-3 w-3" />
                          {row.unlocked ? 'Completed' : 'Awaiting Auth'}
                        </span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
          <div className="tabular-nums">
            Page <span className="font-mono font-semibold">{safePage}</span> of{' '}
            <span className="font-mono font-semibold">{totalFilteredPages}</span> ({filteredCentreRows.length} centres)
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={safePage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2.5 py-1 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={safePage >= totalFilteredPages}
              onClick={() => setPage((p) => Math.min(totalFilteredPages, p + 1))}
              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2.5 py-1 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </section>

      {/* Release Audit Events */}
      <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="border-b border-slate-200 px-5 py-3">
          <h2 className="text-sm font-semibold text-slate-900">Release &amp; Replay Protection Audit Log</h2>
        </div>
        <div className="max-h-64 overflow-y-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-2">Event</th>
                <th className="px-4 py-2">Mode</th>
                <th className="px-4 py-2">Outcome</th>
                <th className="px-4 py-2">Details</th>
                <th className="px-4 py-2">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 font-mono text-[11px]">
              {events.map((ev) => (
                <tr key={ev.id}>
                  <td className="px-4 py-2 text-slate-900">{ev.event_type}</td>
                  <td className="px-4 py-2 text-slate-600">{ev.mode}</td>
                  <td className="px-4 py-2">
                    <StatusBadge label={ev.outcome} tone={ev.outcome === 'success' ? 'pass' : 'fail'} />
                  </td>
                  <td className="max-w-md truncate px-4 py-2 text-slate-500">
                    {JSON.stringify(ev.details)}
                  </td>
                  <td className="px-4 py-2 text-slate-500">
                    {new Date(ev.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
