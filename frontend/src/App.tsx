import { useCallback, useEffect, useState } from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { api } from './api/client';
import { AppShell } from './components/AppShell';
import { ExamsPage } from './pages/ExamsPage';
import { FactoryPage } from './pages/FactoryPage';
import { OverviewPage } from './pages/OverviewPage';
import { PackagesPage } from './pages/PackagesPage';
import { PaperDetailPage } from './pages/PaperDetailPage';
import { PapersExplorerPage } from './pages/PapersExplorerPage';
import { QuestionsPage } from './pages/QuestionsPage';
import { RegistryPage } from './pages/RegistryPage';
import { ReleaseControlPage } from './pages/ReleaseControlPage';
import { SettersPage } from './pages/SettersPage';
import { TopicsPage } from './pages/TopicsPage';
import type { DashboardOverview } from './types/api';

export function App() {
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dbConnected, setDbConnected] = useState<boolean | null>(null);

  const refreshOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov] = await Promise.all([
        api.getOverview(),
        api.health().then(() => setDbConnected(true)).catch(() => setDbConnected(false)),
      ]);
      setOverview(ov);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach Paper Factory API.');
      setDbConnected(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshOverview();
  }, [refreshOverview]);

  return (
    <BrowserRouter>
      <AppShell
        activeExam={overview?.active_exam ?? null}
        bankHealthy={overview?.validation_snapshot?.is_valid ?? null}
        totalQuestions={overview?.bank_totals.total_questions ?? 0}
        dbConnected={dbConnected}
      >
        <Routes>
          <Route
            path="/"
            element={
              <OverviewPage
                overview={overview}
                loading={loading}
                error={error}
                onRefresh={refreshOverview}
              />
            }
          />
          <Route path="/questions" element={<QuestionsPage onBankMutated={refreshOverview} />} />
          <Route path="/topics" element={<TopicsPage onBankMutated={refreshOverview} />} />
          <Route path="/setters" element={<SettersPage onBankMutated={refreshOverview} />} />
          <Route path="/exams" element={<ExamsPage onExamChanged={refreshOverview} />} />
          <Route path="/factory" element={<FactoryPage onFactoryCompleted={refreshOverview} />} />
          <Route path="/papers" element={<PapersExplorerPage />} />
          <Route path="/papers/:paperId" element={<PaperDetailPage />} />
          <Route path="/packages" element={<PackagesPage />} />
          <Route path="/registry" element={<RegistryPage />} />
          <Route path="/release" element={<ReleaseControlPage />} />
        </Routes>
      </AppShell>
    </BrowserRouter>
  );
}

export default App;
