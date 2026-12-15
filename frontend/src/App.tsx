import React from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from '@/context/AuthContext'
import { AppShell } from '@/layouts/AppShell'
import { LoadingPanel } from '@/components/RiskBadge'
import { LoginPage } from '@/pages/LoginPage'
import { DashboardPage } from '@/pages/DashboardPage'
import { ReturnClaimsPage } from '@/pages/ReturnClaimsPage'
import { WorkstationPage } from '@/pages/WorkstationPage'
import { FraudNetworkPage } from '@/pages/FraudNetworkPage'
import { VisualEvidencePage } from '@/pages/VisualEvidencePage'
import { BehavioralAnalyticsPage } from '@/pages/BehavioralAnalyticsPage'
import { RiskIntelligencePage } from '@/pages/RiskIntelligencePage'
import { SimulationLabPage } from '@/pages/SimulationLabPage'
import { AnalystReviewPage } from '@/pages/AnalystReviewPage'
import { ReportsPage } from '@/pages/ReportsPage'
import { PolicyManagementPage } from '@/pages/PolicyManagementPage'
import { AuditLogsPage } from '@/pages/AuditLogsPage'
import { UserManagementPage } from '@/pages/UserManagementPage'
import { SystemSettingsPage } from '@/pages/SystemSettingsPage'

function ProtectedLayout({ children }: { children: React.ReactNode }) {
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
  return <AppShell>{children}</AppShell>
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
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
        path="/settings"
        element={
          <ProtectedLayout>
            <SystemSettingsPage />
          </ProtectedLayout>
        }
      />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  )
}

export default App
