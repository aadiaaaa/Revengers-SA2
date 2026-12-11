import { useCallback, useEffect, useState } from 'react';
import { MotionConfig } from 'motion/react';
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import {
  authApi,
  clearStoredAuthSession,
  loadStoredAuthSession,
  saveStoredAuthSession,
} from './api/authClient';
import { api } from './api/client';
import { AccountProfileView } from './components/AccountProfileView';
import { AppShell } from './components/AppShell';
import { AdminSecurityPage, AdminUsersPage } from './pages/admin/AdminRbacPages';
import { CentrePortalApp } from './pages/centre/CentrePortalApp';
import { ExamsPage } from './pages/ExamsPage';
import { FactoryPage } from './pages/FactoryPage';
import { ForensicsPage } from './pages/ForensicsPage';
import { InvestigatorPortalApp } from './pages/forensics/InvestigatorPortalApp';
import { InvigilatorPortalApp } from './pages/invigilator/InvigilatorPortalApp';
import { LoginPage } from './pages/LoginPage';
import { OverviewPage } from './pages/OverviewPage';
import { PackagesPage } from './pages/PackagesPage';
import { PaperDetailPage } from './pages/PaperDetailPage';
import { PapersExplorerPage } from './pages/PapersExplorerPage';
import { PaperTraceabilityPage } from './pages/PaperTraceabilityPage';
import { PulseAnalyticsPage } from './pages/PulseAnalyticsPage';
import { RadarWatermarkPage } from './pages/RadarWatermarkPage';
import { QuestionsPage } from './pages/QuestionsPage';
import { RegistryPage } from './pages/RegistryPage';
import { ReleaseControlPage } from './pages/ReleaseControlPage';
import { ResultsPage } from './pages/ResultsPage';
import { SentinelPage } from './pages/SentinelPage';
import { SetterPortalApp } from './pages/setter/SetterPortalApp';
import { SettersPage } from './pages/SettersPage';
import { StudentPortalApp } from './pages/student/StudentPortalApp';
import { TopicsPage } from './pages/TopicsPage';
import { TrusteePortalApp } from './pages/trustee/TrusteePortalApp';
import { WhistleblowerPage } from './pages/WhistleblowerPage';
import { OperationsMonitorPage } from './pages/OperationsMonitorPage';
import { useClientHeartbeat } from './lib/clientHeartbeat';
import { ThemeProvider } from './components/ui/theme-toggle';
import { ServerConnectionBadge } from './components/ServerConnection';
import { NEEDS_SERVER_SETUP } from './lib/apiBase';
import type { DashboardOverview, DatabaseHealthState } from './types/api';
import type { AuthSessionState } from './types/rbac';

function AppRoutes() {
  const navigate = useNavigate();
  const [authSession, setAuthSession] = useState<AuthSessionState | null>(
    () => loadStoredAuthSession(),
  );
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dbState, setDbState] = useState<DatabaseHealthState>('starting');
  const [dbDetail, setDbDetail] = useState<string | null>(null);

  useEffect(() => {
    // Expired/revoked session (401 from a portal API) returns the user to the login screen.
    const onExpired = () => setAuthSession(null);
    window.addEventListener('ghostpaper:session-expired', onExpired);
    return () => window.removeEventListener('ghostpaper:session-expired', onExpired);
  }, []);

  const handleLogout = useCallback(async () => {
    const tok = authSession?.accessToken;
    if (tok) {
      try {
        await authApi.logout(tok);
      } catch {
        // ignore if already expired
      }
    }
    clearStoredAuthSession();
    setAuthSession(null);
    setOverview(null);
    navigate('/login', { replace: true });
  }, [authSession?.accessToken, navigate]);

  const refreshCurrentUser = useCallback(async () => {
    const current = loadStoredAuthSession();
    if (!current) {
      setAuthSession(null);
      return;
    }
    try {
      const me = await authApi.me(current.accessToken);
      const updated = { ...current, user: me };
      saveStoredAuthSession(updated);
      setAuthSession(updated);
    } catch {
      clearStoredAuthSession();
      setAuthSession(null);
    }
  }, []);

  const refreshHealthAndOverview = useCallback(async () => {
    try {
      const health = await api.health();
      setDbState(health.db_state);
      setDbDetail(health.detail ?? null);
      if (health.db_state !== 'online') {
        setOverview(null);
        setError(health.detail || `Database is ${health.db_state}.`);
        return;
      }
    } catch (err) {
      setDbState('offline');
      setOverview(null);
      setError(err instanceof Error ? err.message : 'Unable to reach backend service.');
      return;
    }

    if (authSession?.user.role_code === 'SUPER_ADMIN') {
      setLoading(true);
      setError(null);
      try {
        const ov = await api.getOverview();
        setOverview(ov);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load Paper Factory overview');
      } finally {
        setLoading(false);
      }
    }
  }, [authSession?.user.role_code]);

  useEffect(() => {
    void refreshCurrentUser();
  }, [refreshCurrentUser]);

  useEffect(() => {
    void refreshHealthAndOverview();
  }, [refreshHealthAndOverview]);

  useEffect(() => {
    if (dbState !== 'starting') return;
    const timer = window.setInterval(() => {
      void refreshHealthAndOverview();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [dbState, refreshHealthAndOverview]);

  const role = authSession?.user.role_code ?? null;
  useClientHeartbeat(Boolean(authSession));
  const homePortal = authSession?.user.portal_prefix ?? '/login';

  return (
    <Routes>
      <Route
        path="/login"
        element={
          authSession ? (
            <Navigate to={homePortal} replace />
          ) : (
            <LoginPage
              onAuthenticated={(sess, portalPrefix) => {
                saveStoredAuthSession(sess);
                setAuthSession(sess);
                navigate(portalPrefix, { replace: true });
              }}
            />
          )
        }
      />
      <Route path="/whistleblower" element={<WhistleblowerPage />} />

      {/* Portal 1: Super Admin (/admin/*) */}
      <Route
        path="/admin/*"
        element={
          role === 'SUPER_ADMIN' && authSession ? (
            <AppShell
              activeExam={overview?.active_exam ?? null}
              bankHealthy={overview?.validation_snapshot?.is_valid ?? null}
              totalQuestions={overview ? overview.bank_totals.total_questions : null}
              dbState={dbState}
              dbDetail={dbDetail}
              user={authSession.user}
              onLogout={() => void handleLogout()}
            >
              <Routes>
                <Route
                  index
                  element={
                    <OverviewPage
                      overview={overview}
                      loading={loading}
                      error={error}
                      onRefresh={refreshHealthAndOverview}
                    />
                  }
                />
                <Route path="users" element={<AdminUsersPage />} />
                <Route path="security" element={<AdminSecurityPage />} />
                <Route path="operations" element={<OperationsMonitorPage />} />
                <Route path="questions" element={<QuestionsPage onBankMutated={refreshHealthAndOverview} />} />
                <Route path="topics" element={<TopicsPage onBankMutated={refreshHealthAndOverview} />} />
                <Route path="setters" element={<SettersPage onBankMutated={refreshHealthAndOverview} />} />
                <Route path="exams" element={<ExamsPage onExamChanged={refreshHealthAndOverview} />} />
                <Route path="factory" element={<FactoryPage onFactoryCompleted={refreshHealthAndOverview} />} />
                <Route path="papers" element={<PapersExplorerPage />} />
                <Route path="papers/:paperId" element={<PaperDetailPage />} />
                <Route path="packages" element={<PackagesPage />} />
                <Route path="registry" element={<RegistryPage />} />
                <Route path="release" element={<ReleaseControlPage />} />
                <Route path="results" element={<ResultsPage />} />
                <Route path="sentinel" element={<SentinelPage />} />
                <Route path="forensics" element={<ForensicsPage />} />
                <Route path="traceability" element={<PaperTraceabilityPage />} />
                <Route path="pulse" element={<PulseAnalyticsPage />} />
                <Route path="radar" element={<RadarWatermarkPage />} />
                <Route
                  path="profile"
                  element={
                    <AccountProfileView user={authSession.user} onUserUpdated={refreshCurrentUser} />
                  }
                />
              </Routes>
            </AppShell>
          ) : (
            <Navigate to={homePortal} replace />
          )
        }
      />

      {/* Portal 2: Trustee (/trustee/*) — supports unified EXAM_TRUSTEE login or standalone Trustee Token */}
      <Route
        path="/trustee/*"
        element={
          role && role !== 'EXAM_TRUSTEE' ? (
            <Navigate to={homePortal} replace />
          ) : (
            <TrusteePortalApp
              dbState={dbState}
              externalSessionToken={role === 'EXAM_TRUSTEE' ? authSession?.accessToken : null}
              onExternalLogout={() => void handleLogout()}
            />
          )
        }
      />

      {/* Portal 3: Setter (/setter/*) */}
      <Route
        path="/setter/*"
        element={
          role === 'SETTER' && authSession ? (
            <SetterPortalApp
              user={authSession.user}
              dbState={dbState}
              onLogout={() => void handleLogout()}
              onRefreshUser={refreshCurrentUser}
            />
          ) : (
            <Navigate to={homePortal} replace />
          )
        }
      />

      {/* Portal 4: Centre Administrator (/centre/*) */}
      <Route
        path="/centre/*"
        element={
          role === 'CENTRE_ADMIN' && authSession ? (
            <CentrePortalApp
              user={authSession.user}
              dbState={dbState}
              onLogout={() => void handleLogout()}
              onRefreshUser={refreshCurrentUser}
            />
          ) : (
            <Navigate to={homePortal} replace />
          )
        }
      />

      {/* Portal 5: Invigilator (/invigilator/*) */}
      <Route
        path="/invigilator/*"
        element={
          role === 'INVIGILATOR' && authSession ? (
            <InvigilatorPortalApp
              user={authSession.user}
              dbState={dbState}
              onLogout={() => void handleLogout()}
              onRefreshUser={refreshCurrentUser}
            />
          ) : (
            <Navigate to={homePortal} replace />
          )
        }
      />

      {/* Portal 6: Student (/student/*) */}
      <Route
        path="/student/*"
        element={
          role === 'STUDENT' && authSession ? (
            <StudentPortalApp
              user={authSession.user}
              dbState={dbState}
              onLogout={() => void handleLogout()}
              onRefreshUser={refreshCurrentUser}
            />
          ) : (
            <Navigate to={homePortal} replace />
          )
        }
      />

      {/* Portal 7: Forensic Investigator (/forensics/*) */}
      <Route
        path="/forensics/*"
        element={
          role === 'INVESTIGATOR' && authSession ? (
            <InvestigatorPortalApp
              user={authSession.user}
              dbState={dbState}
              onLogout={() => void handleLogout()}
              onRefreshUser={refreshCurrentUser}
            />
          ) : (
            <Navigate to={homePortal} replace />
          )
        }
      />

      {/* Legacy paths / root redirect strictly by server-authenticated role */}
      <Route path="*" element={<Navigate to={homePortal} replace />} />
    </Routes>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <MotionConfig reducedMotion="user">
        <BrowserRouter>
          {!NEEDS_SERVER_SETUP && <AppRoutes />}
        </BrowserRouter>
        <ServerConnectionBadge />
      </MotionConfig>
    </ThemeProvider>
  );
}

export default App;
