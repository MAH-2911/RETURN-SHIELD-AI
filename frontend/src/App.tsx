import React, { Suspense, lazy } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from '@/context/AuthContext'
import { AppShell } from '@/layouts/AppShell'
import { GlobalChatbot } from '@/components/chatbot/GlobalChatbot'
import { LoadingPanel } from '@/components/RiskBadge'
import { LoginPage } from '@/pages/LoginPage'
import { ForgotPasswordPage } from '@/pages/ForgotPasswordPage'
import { VerifyEmailPage } from '@/pages/VerifyEmailPage'

const DashboardPage = lazy(() => import('@/pages/DashboardPage').then((m) => ({ default: m.DashboardPage })))
const ReturnClaimsPage = lazy(() => import('@/pages/ReturnClaimsPage').then((m) => ({ default: m.ReturnClaimsPage })))
const WorkstationPage = lazy(() => import('@/pages/WorkstationPage').then((m) => ({ default: m.WorkstationPage })))
const FraudNetworkPage = lazy(() => import('@/pages/FraudNetworkPage').then((m) => ({ default: m.FraudNetworkPage })))
const VisualEvidencePage = lazy(() => import('@/pages/VisualEvidencePage').then((m) => ({ default: m.VisualEvidencePage })))
const BehavioralAnalyticsPage = lazy(() => import('@/pages/BehavioralAnalyticsPage').then((m) => ({ default: m.BehavioralAnalyticsPage })))
const RiskIntelligencePage = lazy(() => import('@/pages/RiskIntelligencePage').then((m) => ({ default: m.RiskIntelligencePage })))
const SimulationLabPage = lazy(() => import('@/pages/SimulationLabPage').then((m) => ({ default: m.SimulationLabPage })))
const AnalystReviewPage = lazy(() => import('@/pages/AnalystReviewPage').then((m) => ({ default: m.AnalystReviewPage })))
const ReportsPage = lazy(() => import('@/pages/ReportsPage').then((m) => ({ default: m.ReportsPage })))
const PolicyManagementPage = lazy(() => import('@/pages/PolicyManagementPage').then((m) => ({ default: m.PolicyManagementPage })))
const AuditLogsPage = lazy(() => import('@/pages/AuditLogsPage').then((m) => ({ default: m.AuditLogsPage })))
const DeliveryAgentPortalPage = lazy(() => import('@/pages/DeliveryAgentPortalPage').then((m) => ({ default: m.DeliveryAgentPortalPage })))
const UserManagementPage = lazy(() => import('@/pages/UserManagementPage').then((m) => ({ default: m.UserManagementPage })))
const KnowledgeBasePage = lazy(() => import('@/pages/KnowledgeBasePage').then((m) => ({ default: m.KnowledgeBasePage })))
const SystemSettingsPage = lazy(() => import('@/pages/SystemSettingsPage').then((m) => ({ default: m.SystemSettingsPage })))

function ProtectedLayout({
  children,
  allowDeliveryAgent = false,
}: {
  children: React.ReactNode
  allowDeliveryAgent?: boolean
}) {
  const { user, isLoading } = useAuth()
  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background p-gutter-xl">
        <LoadingPanel label="Restoring authenticated session..." />
      </div>
    )
  }
  if (!user) {
    return <Navigate to="/login" replace />
  }
  if (user.role === 'Delivery Agent' && !allowDeliveryAgent) {
    return <Navigate to="/delivery-portal" replace />
  }
  return (
    <AppShell>
      <Suspense fallback={<LoadingPanel label="Loading workspace module..." />}>{children}</Suspense>
    </AppShell>
  )
}

export function App() {
  const { user } = useAuth()
  const location = useLocation()
  const showChatbot =
    Boolean(user) &&
    location.pathname !== '/login' &&
    location.pathname !== '/forgot-password' &&
    location.pathname !== '/verify-email'

  return (
    <>
      <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/verify-email" element={<VerifyEmailPage />} />
      <Route
        path="/delivery-portal"
        element={
          <ProtectedLayout allowDeliveryAgent>
            <DeliveryAgentPortalPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/dashboard"
        element={
          <ProtectedLayout>
            <DashboardPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/claims"
        element={
          <ProtectedLayout>
            <ReturnClaimsPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/workstation"
        element={
          <ProtectedLayout>
            <WorkstationPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/workstation/:claimId"
        element={
          <ProtectedLayout>
            <WorkstationPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/fraud-network"
        element={
          <ProtectedLayout>
            <FraudNetworkPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/evidence-inspector"
        element={
          <ProtectedLayout>
            <VisualEvidencePage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/behavioral-analytics"
        element={
          <ProtectedLayout>
            <BehavioralAnalyticsPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/risk-intelligence"
        element={
          <ProtectedLayout>
            <RiskIntelligencePage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/simulation-lab"
        element={
          <ProtectedLayout>
            <SimulationLabPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/review-center"
        element={
          <ProtectedLayout>
            <AnalystReviewPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/reports"
        element={
          <ProtectedLayout>
            <ReportsPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/policies"
        element={
          <ProtectedLayout>
            <PolicyManagementPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/audit-logs"
        element={
          <ProtectedLayout>
            <AuditLogsPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/users"
        element={
          <ProtectedLayout>
            <UserManagementPage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/knowledge-base"
        element={
          <ProtectedLayout>
            <KnowledgeBasePage />
          </ProtectedLayout>
        }
      />
      <Route
        path="/settings"
        element={
          <ProtectedLayout>
            <SystemSettingsPage />
          </ProtectedLayout>
        }
      />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
      {showChatbot && <GlobalChatbot />}
    </>
  )
}

export default App
