import { useCallback, useEffect, useState } from 'react';
import {
  Link,
  Navigate,
  Route,
  Routes,
  useSearchParams,
} from 'react-router-dom';
import { ArrowLeft, KeyRound, ShieldCheck } from 'lucide-react';
import { trusteeApi } from '../../api/trusteeClient';
import { TrusteeShell } from '../../components/TrusteeShell';
import type { DatabaseHealthState } from '../../types/api';
import type {
  TrusteeIntegrityReport,
  TrusteeOverview,
  TrusteePortalProfile,
  TrusteePortalRequest,
} from '../../types/trustee';
import { TrusteeAuthorizationView } from './TrusteeAuthorizationView';
import {
  TrusteeCentresView,
  TrusteeMonitoringView,
} from './TrusteeCentresAndMonitoringView';
import {
  TrusteeAlertsView,
  TrusteeAuditView,
  TrusteeProfileView,
} from './TrusteeGovernanceViews';
import { TrusteeIntegrityView } from './TrusteeIntegrityView';
import { TrusteeOverviewView } from './TrusteeOverviewView';
import {
  TrusteeRequestDetailView,
  TrusteeRequestsView,
} from './TrusteeRequestsView';

const SESSION_TOKEN_KEY = 'ghost_trustee_token';
const SESSION_CODE_KEY = 'ghost_trustee_code';

interface TrusteePortalAppProps {
  dbState: DatabaseHealthState;
  externalSessionToken?: string | null;
  onExternalLogout?: () => void;
}

export function TrusteePortalApp({
  dbState,
  externalSessionToken,
  onExternalLogout,
}: TrusteePortalAppProps) {
  const [searchParams] = useSearchParams();
  const [token, setToken] = useState<string>(
    () => externalSessionToken || sessionStorage.getItem(SESSION_TOKEN_KEY) || '',
  );
  const [trusteeCodeInput, setTrusteeCodeInput] = useState<string>(
    () => sessionStorage.getItem(SESSION_CODE_KEY) ?? 'TR-01',
  );
  const [tokenInput, setTokenInput] = useState<string>('');
  const [authError, setAuthError] = useState<string | null>(null);
  const [authenticating, setAuthenticating] = useState<boolean>(false);

  const [profile, setProfile] = useState<TrusteePortalProfile | null>(null);
  const [overview, setOverview] = useState<TrusteeOverview | null>(null);
  const [requests, setRequests] = useState<TrusteePortalRequest[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [selectedRequestId, setSelectedRequestId] = useState<number | null>(null);
  const [integrityReports, setIntegrityReports] = useState<
    Record<number, TrusteeIntegrityReport>
  >({});

  useEffect(() => {
    const qId = searchParams.get('request_id');
    if (qId) {
      const parsed = Number(qId);
      if (Number.isInteger(parsed) && parsed > 0) {
        setSelectedRequestId(parsed);
      }
    }
  }, [searchParams]);

  useEffect(() => {
    if (externalSessionToken && externalSessionToken !== token) {
      setToken(externalSessionToken);
    }
  }, [externalSessionToken, token]);

  const handleLogout = useCallback(() => {
    sessionStorage.removeItem(SESSION_TOKEN_KEY);
    sessionStorage.removeItem(SESSION_CODE_KEY);
    setToken('');
    setProfile(null);
    setOverview(null);
    setRequests([]);
    setIntegrityReports({});
    setSelectedRequestId(null);
    if (externalSessionToken && onExternalLogout) {
      onExternalLogout();
    }
  }, [externalSessionToken, onExternalLogout]);

  const refreshPortal = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setAuthError(null);
    try {
      const [ov, reqList] = await Promise.all([
        trusteeApi.getOverview(token),
        trusteeApi.listRequests(token),
      ]);
      setOverview(ov);
      setProfile(ov.trustee);
      setRequests(reqList);
      setSelectedRequestId((prev) => prev ?? ov.active_request?.id ?? reqList[0]?.id ?? null);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load trustee session.';
      setAuthError(msg);
      if (msg.includes('401') || msg.toLowerCase().includes('credential') || msg.toLowerCase().includes('super admin')) {
        handleLogout();
      }
    } finally {
      setLoading(false);
    }
  }, [token, handleLogout]);

  useEffect(() => {
    if (token) {
      void refreshPortal();
    }
  }, [token, refreshPortal]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    const cleanedToken = tokenInput.trim();
    const cleanedCode = trusteeCodeInput.trim().toUpperCase();
    if (!cleanedCode || !cleanedToken) {
      setAuthError('Enter both your Trustee Code and Trustee Access Token.');
      return;
    }
    setAuthenticating(true);
    setAuthError(null);
    try {
      const res = await trusteeApi.login(cleanedCode, cleanedToken);
      sessionStorage.setItem(SESSION_TOKEN_KEY, cleanedToken);
      sessionStorage.setItem(SESSION_CODE_KEY, res.profile.code);
      setToken(cleanedToken);
      setProfile(res.profile);
      setTokenInput('');
    } catch (err) {
      setAuthError(
        err instanceof Error
          ? err.message
          : 'Trustee authentication rejected.',
      );
    } finally {
      setAuthenticating(false);
    }
  }

  async function handleRunIntegrity(requestId: number) {
    if (!token) return;
    const report = await trusteeApi.verifyIntegrity(token, requestId);
    setIntegrityReports((prev) => ({ ...prev, [requestId]: report }));
  }

  async function handleRequestUpdated(updated: TrusteePortalRequest) {
    setRequests((prev) =>
      prev.map((item) => (item.id === updated.id ? updated : item)),
    );
    await refreshPortal();
  }

  if (!token || !profile) {
    return (
      <div className="flex min-h-screen flex-col justify-center bg-[#0D1B2A] px-4 py-12">
        <div className="mx-auto w-full max-w-md rounded-xl border border-white/10 bg-white p-7 shadow-xl">
          <div className="flex items-center justify-between border-b border-slate-100 pb-4">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-md border border-emerald-500/30 bg-emerald-50 text-emerald-700">
                <ShieldCheck className="h-5 w-5" />
              </div>
              <div>
                <h1 className="text-base font-semibold text-slate-900">
                  Ghost Paper 2.0 · Trustee Portal
                </h1>
                <p className="font-mono text-[11px] text-slate-500">
                  ROLE: EXAM_TRUSTEE · 3-OF-5 QUORUM
                </p>
              </div>
            </div>
          </div>

          <form onSubmit={(e) => void handleLogin(e)} className="mt-5 space-y-4">
            <div>
              <label
                htmlFor="trustee-code-select"
                className="block text-xs font-medium text-slate-700"
              >
                Trustee Identity
              </label>
              <select
                id="trustee-code-select"
                value={trusteeCodeInput}
                onChange={(e) => setTrusteeCodeInput(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#0D1B2A] focus:outline-none"
              >
                <option value="TR-01">TR-01 · Chairperson (Board Nominee)</option>
                <option value="TR-02">TR-02 · Academic Integrity Dean</option>
                <option value="TR-03">TR-03 · Chief Vigilance Officer</option>
                <option value="TR-04">TR-04 · Cryptography Custodian</option>
                <option value="TR-05">TR-05 · Regional Judicial Observer</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="trustee-token-input"
                className="block text-xs font-medium text-slate-700"
              >
                Independent Trustee Access Token
              </label>
              <input
                id="trustee-token-input"
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="Paste your trustee session credential..."
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#0D1B2A] focus:outline-none"
              />
              <p className="mt-1.5 font-mono text-[11px] text-slate-500">
                Local dev CLI: python -m app.dev_token --trustee {trusteeCodeInput}
              </p>
            </div>

            {authError && (
              <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                {authError}
              </div>
            )}

            <button
              type="submit"
              disabled={authenticating}
              className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#0D1B2A] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#182E47] disabled:opacity-50 cursor-pointer"
            >
              <KeyRound className="h-4 w-4" />
              {authenticating ? 'Verifying Credential...' : 'Authenticate as EXAM_TRUSTEE'}
            </button>
          </form>

          <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-slate-500">
            <span>Separate from Super Admin custodian plane</span>
            <Link
              to="/"
              className="inline-flex items-center gap-1 font-medium text-slate-700 hover:text-slate-900"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Admin Console
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <TrusteeShell
      profile={profile}
      openAlertsCount={overview?.open_alerts_count ?? 0}
      dbState={dbState}
      onLogout={handleLogout}
    >
      <Routes>
        <Route index element={<Navigate to="/trustee/overview" replace />} />
        <Route
          path="overview"
          element={
            <TrusteeOverviewView
              overview={overview}
              loading={loading}
              onRefresh={refreshPortal}
            />
          }
        />
        <Route path="requests" element={<TrusteeRequestsView token={token} />} />
        <Route
          path="requests/:requestId"
          element={<TrusteeRequestDetailView token={token} />}
        />
        <Route
          path="integrity"
          element={
            <TrusteeIntegrityView
              token={token}
              requests={requests}
              selectedRequestId={selectedRequestId}
              integrityReports={integrityReports}
              onSelectRequest={setSelectedRequestId}
              onReportUpdated={(reqId, rep) =>
                setIntegrityReports((prev) => ({ ...prev, [reqId]: rep }))
              }
            />
          }
        />
        <Route
          path="authorization"
          element={
            <TrusteeAuthorizationView
              token={token}
              profile={profile}
              requests={requests}
              selectedRequestId={selectedRequestId}
              integrityReports={integrityReports}
              onSelectRequest={setSelectedRequestId}
              onRequestUpdated={handleRequestUpdated}
              onRunIntegrity={handleRunIntegrity}
            />
          }
        />
        <Route
          path="centres"
          element={
            <TrusteeCentresView
              token={token}
              requests={requests}
              selectedRequestId={selectedRequestId}
            />
          }
        />
        <Route
          path="monitoring"
          element={
            <TrusteeMonitoringView
              token={token}
              requests={requests}
              selectedRequestId={selectedRequestId}
              onSelectRequest={setSelectedRequestId}
            />
          }
        />
        <Route path="audit" element={<TrusteeAuditView token={token} />} />
        <Route path="alerts" element={<TrusteeAlertsView token={token} />} />
        <Route
          path="profile"
          element={
            <TrusteeProfileView
              token={token}
              profile={profile}
              onProfileUpdated={(updated) => {
                setProfile(updated);
                void refreshPortal();
              }}
            />
          }
        />
      </Routes>
    </TrusteeShell>
  );
}
