import type { ReactElement } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from './api/auth';
import { get } from './api/client';
import type { ApprovalItem } from './api/types';
import { Shell } from './components/Shell';
import { Skeleton } from './components/ui';
import { canVisit, landingPath } from './lib/status';
import { Login } from './pages/Login';
import { OverviewPage } from './pages/Overview';
import { DisruptionsPage } from './pages/Disruptions';
import { EventDetailPage } from './pages/EventDetail';
import { ApprovalsPage } from './pages/Approvals';
import { ApprovalScreen } from './pages/ApprovalScreen';
import { RunCenter } from './pages/RunCenter';
import { InventoryPage } from './pages/Inventory';
import { SuppliersPage } from './pages/Suppliers';
import { PolicyPage } from './pages/Policy';
import { AuditPage } from './pages/Audit';
import { AdminPage } from './pages/Admin';
import { SignalsPage, ReportPage } from './pages/Signals';
import { BuyerPage, NoticesPage } from './pages/Placeholders';

function Landing() {
  const { me } = useAuth();
  const approver = !!me && ['ops_manager', 'head_scm', 'cfo'].includes(me.role);
  const q = useQuery({ queryKey: ['approvals', 'mine'], queryFn: () => get<{ items: ApprovalItem[] }>('/approvals?mine=1'), enabled: approver });
  if (!me) return null;
  if (approver && q.isPending) return <div className="page"><Skeleton n={2} /></div>;
  return <Navigate to={landingPath(me.role, (q.data?.items.length ?? 0) > 0)} replace />;
}

function Guard({ children }: { children: ReactElement }) {
  const { me } = useAuth();
  const loc = useLocation();
  if (!me) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  if (!canVisit(me.role, loc.pathname)) return <Navigate to="/" replace />;
  return children;
}

export function App() {
  const { me, ready } = useAuth();
  if (!ready) return <div className="page"><Skeleton n={2} /></div>;
  return (
    <Routes>
      <Route path="/login" element={me ? <Navigate to="/" replace /> : <Login />} />
      <Route element={<Guard><Shell /></Guard>}>
        <Route path="/" element={<Landing />} />
        <Route path="/overview" element={<OverviewPage />} />
        <Route path="/disruptions" element={<DisruptionsPage />} />
        <Route path="/disruptions/:id" element={<EventDetailPage />} />
        <Route path="/approvals" element={<ApprovalsPage />} />
        <Route path="/approvals/:id" element={<ApprovalScreen />} />
        <Route path="/runs" element={<RunCenter />} />
        <Route path="/inventory" element={<InventoryPage />} />
        <Route path="/suppliers" element={<SuppliersPage />} />
        <Route path="/policy" element={<PolicyPage />} />
        <Route path="/audit" element={<AuditPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/signals" element={<SignalsPage />} />
        <Route path="/signals/report" element={<ReportPage />} />
        <Route path="/buyer" element={<BuyerPage />} />
        <Route path="/notices" element={<NoticesPage />} />
        <Route path="*" element={<div className="page"><h1>Page not found</h1></div>} />
      </Route>
    </Routes>
  );
}
