import { FileSearch, UserCheck } from 'lucide-react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { AccountProfileView } from '../../components/AccountProfileView';
import { PortalShell } from '../../components/PortalShell';
import { ForensicsPage } from '../ForensicsPage';
import { PaperTraceabilityPage } from '../PaperTraceabilityPage';
import { PulseAnalyticsPage } from '../PulseAnalyticsPage';
import { RadarWatermarkPage } from '../RadarWatermarkPage';
import type { DatabaseHealthState } from '../../types/api';
import type { AuthenticatedUser } from '../../types/rbac';

interface InvestigatorPortalAppProps {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  onLogout: () => void;
  onRefreshUser: () => Promise<void>;
}

const INVESTIGATOR_NAV = [
  { to: '/forensics', label: 'Assigned Cases', icon: FileSearch },
  { to: '/forensics/traceability', label: 'Paper Traceability', icon: FileSearch },
  { to: '/forensics/pulse', label: 'VAYRON Pulse', icon: FileSearch },
  { to: '/forensics/radar', label: 'Radar & Watermark', icon: FileSearch },
  { to: '/forensics/profile', label: 'Profile & Security', icon: UserCheck },
];

export function InvestigatorPortalApp({
  user,
  dbState,
  onLogout,
  onRefreshUser,
}: InvestigatorPortalAppProps) {
  return (
    <PortalShell
      portalTitle="VAYRON Forensics"
      roleLabel="Forensic Investigator"
      scopeBadge="Assigned Investigations"
      user={user}
      dbState={dbState}
      navItems={INVESTIGATOR_NAV}
      onLogout={onLogout}
    >
      <Routes>
        <Route index element={<ForensicsPage isInvestigatorOnly />} />
        <Route path="traceability" element={<PaperTraceabilityPage />} />
        <Route path="pulse" element={<PulseAnalyticsPage />} />
        <Route path="radar" element={<RadarWatermarkPage />} />
        <Route
          path="profile"
          element={<AccountProfileView user={user} onUserUpdated={onRefreshUser} />}
        />
        <Route path="*" element={<Navigate to="/forensics" replace />} />
      </Routes>
    </PortalShell>
  );
}
