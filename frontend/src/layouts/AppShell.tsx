import React, { useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity,
  Bell,
  BookOpen,
  ChevronDown,
  ChevronRight,
  ClipboardCheck,
  FileBarChart2,
  FileText,
  FlaskConical,
  Gauge,
  History,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  Microscope,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  ScanEye,
  Search,
  Settings,
  Share2,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  Truck,
  Users,
  X,
} from 'lucide-react'
import { apiFetch } from '@/api/client'
import { ShieldCartLogo } from '@/components/auth/AuthBrandVisuals'
import { AuthButton, PasswordInput } from '@/components/auth/AuthPrimitives'
import { isStrongPassword, PasswordStrengthChecklist } from '@/components/PasswordStrengthChecklist'
import { useAuth } from '@/context/AuthContext'
import { useTheme } from '@/context/ThemeContext'
import { useRealtimeSync } from '@/hooks/useRealtimeSync'
import { formatDateDDMMMYYYY, formatDateTimeIST, getInitials } from '@/utils/format'

interface NavGroup {
  group: string
  items: Array<{
    to: string
    label: string
    icon: React.ComponentType<{ className?: string }>
    adminOnly?: boolean
    supervisorOnly?: boolean
    deliveryOnly?: boolean
    hideForDeliveryAgent?: boolean
  }>
}

const NAV_GROUPS: NavGroup[] = [
  {
    group: 'Field Operations',
    items: [
      { to: '/delivery-portal', label: 'Delivery Portal', icon: Truck, deliveryOnly: true },
    ],
  },
  {
    group: 'Overview',
    items: [{ to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, hideForDeliveryAgent: true }],
  },
  {
    group: 'Investigations',
    items: [
      { to: '/claims', label: 'Return Claims', icon: FileText, hideForDeliveryAgent: true },
      { to: '/workstation', label: 'Workstation', icon: Microscope, hideForDeliveryAgent: true },
      { to: '/fraud-network', label: 'Fraud Network', icon: Share2, hideForDeliveryAgent: true },
      { to: '/evidence-inspector', label: 'Evidence Inspector', icon: ScanEye, hideForDeliveryAgent: true },
    ],
  },
  {
    group: 'Intelligence',
    items: [
      { to: '/behavioral-analytics', label: 'Behavioral Analytics', icon: Activity, hideForDeliveryAgent: true },
      { to: '/risk-intelligence', label: 'Risk Intelligence', icon: Gauge, hideForDeliveryAgent: true },
      { to: '/simulation-lab', label: 'Simulation Lab', icon: FlaskConical, hideForDeliveryAgent: true },
    ],
  },
  {
    group: 'Management',
    items: [
      { to: '/review-center', label: 'Supervisor Review', icon: ClipboardCheck, supervisorOnly: true },
      { to: '/reports', label: 'Reports', icon: FileBarChart2, hideForDeliveryAgent: true },
      { to: '/policies', label: 'Policy Management', icon: SlidersHorizontal, hideForDeliveryAgent: true },
    ],
  },
  {
    group: 'Administration',
    items: [
      { to: '/audit-logs', label: 'Audit Logs', icon: History, hideForDeliveryAgent: true },
      { to: '/users', label: 'Employee Access Control', icon: Users, adminOnly: true },
      { to: '/knowledge-base', label: 'Knowledge Base', icon: BookOpen, adminOnly: true },
      { to: '/settings', label: 'System Settings', icon: Settings, hideForDeliveryAgent: true },
    ],
  },
]

const ROUTE_TITLES: Record<string, [string, string]> = {
  '/delivery-portal': ['Field Operations', 'Delivery Inspection Portal'],
  '/dashboard': ['Overview', 'Risk Intelligence Dashboard'],
  '/claims': ['Investigations', 'Return Claims'],
  '/workstation': ['Investigations', 'AI Investigation Workstation'],
  '/fraud-network': ['Investigations', 'Fraud Network Graph'],
  '/evidence-inspector': ['Investigations', 'Visual Evidence Inspector'],
  '/behavioral-analytics': ['Intelligence', 'Behavioral Analytics'],
  '/risk-intelligence': ['Intelligence', 'Risk Intelligence'],
  '/simulation-lab': ['Intelligence', 'Fraud Simulation Lab'],
  '/review-center': ['Management', 'Supervisor Review Center'],
  '/reports': ['Management', 'Investigation Reports'],
  '/policies': ['Management', 'Policy Management'],
  '/audit-logs': ['Administration', 'Audit Logs'],
  '/users': ['Administration', 'Employee Access Control'],
  '/knowledge-base': ['Administration', 'RAG Knowledge Base'],
  '/settings': ['Administration', 'System Settings'],
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth()
  const { isDark, isSaving: themeSaving, themeFeedback, themeError, toggleTheme } = useTheme()
  const location = useLocation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [userMenuOpen, setUserMenuOpen] = useState(false)
  const [changePwOpen, setChangePwOpen] = useState(false)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmNewPassword, setConfirmNewPassword] = useState('')
  const [showCurrentPw, setShowCurrentPw] = useState(false)
  const [showNewPw, setShowNewPw] = useState(false)
  const [showConfirmPw, setShowConfirmPw] = useState(false)
  const [changePwErr, setChangePwErr] = useState<string | null>(null)
  const [changePwBusy, setChangePwBusy] = useState(false)
  const [globalSearch, setGlobalSearch] = useState('')
  const { lastSyncedAt, connectionState, syncNow } = useRealtimeSync()

  const basePath = '/' + (location.pathname.split('/')[1] || 'dashboard')
  const [sectionName, pageTitle] = ROUTE_TITLES[basePath] || ['Platform', 'Return Shield AI']

  const { data: notifData } = useQuery({
    queryKey: ['notifications'],
    queryFn: () => apiFetch<{ items: Array<{ notification_id: string; title: string; message: string; severity: string; claim_id?: string; read: boolean }>; unread_count: number }>('/notifications'),
    refetchInterval: 30000,
  })

  const markReadMutation = useMutation({
    mutationFn: () => apiFetch('/notifications/mark-read', { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['notifications'] }),
  })

  const handleGlobalSearch = (e: React.FormEvent) => {
    e.preventDefault()
    if (globalSearch.trim()) {
      navigate(`/claims?search=${encodeURIComponent(globalSearch.trim())}`)
    }
  }

  return (
    <div className="min-h-screen flex bg-background text-text-primary">
      {mobileOpen && (
        <div
          aria-hidden="true"
          data-testid="mobile-sidebar-backdrop"
          onClick={() => setMobileOpen(false)}
          className="fixed inset-0 z-40 bg-sidebar/50 md:hidden"
        />
      )}

      {/* Persistent Charcoal Sidebar with Fixed Header/Footer & Scrollable Nav */}
      <aside
        data-testid="app-sidebar"
        className={`${
          collapsed ? 'w-16' : 'w-60'
        } fixed inset-y-0 left-0 z-50 md:z-30 h-screen md:sticky md:top-0 shrink-0 bg-sidebar text-on-sidebar border-r border-sidebar-border flex flex-col overflow-hidden transition-all duration-state-change ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0'
        }`}
      >
        <div
          data-testid="sidebar-header-fixed"
          className="h-14 shrink-0 px-gutter-lg border-b border-sidebar-border flex items-center justify-between"
        >
          <Link to="/dashboard" className="flex items-center gap-gutter-sm min-w-0">
            <div className="w-7 h-7 rounded-xs bg-primary text-on-primary flex items-center justify-center shrink-0">
              <ShieldCheck className="w-4 h-4" />
            </div>
            {!collapsed && (
              <span className="font-title text-title-sm text-on-sidebar truncate">
                Return Shield AI
              </span>
            )}
          </Link>
          <div className="flex items-center gap-gutter-xs">
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="hidden md:inline-flex p-gutter-xs rounded-xs text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar"
            >
              {collapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
            </button>
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Close sidebar"
              className="md:hidden p-gutter-xs rounded-xs text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <nav
          data-testid="sidebar-nav-scroll"
          className="flex-1 min-h-0 overflow-y-auto overscroll-contain sidebar-scroll p-gutter-md flex flex-col gap-gutter-lg"
          aria-label="Main navigation"
        >
          {NAV_GROUPS.map((grp) => {
            const visibleItems = grp.items.filter((item) => {
              const r = user?.role
              if (item.deliveryOnly) return r === 'Delivery Agent'
              if (item.hideForDeliveryAgent && r === 'Delivery Agent') return false
              if (item.adminOnly) return r === 'admin'
              if (item.supervisorOnly) return r === 'Investigation Supervisor'
              return true
            })
            if (visibleItems.length === 0) return null
            return (
              <div key={grp.group} className="flex flex-col gap-gutter-xs">
                {!collapsed && (
                  <span className="px-gutter-sm font-label text-label-sm text-on-sidebar-muted uppercase">
                    {grp.group}
                  </span>
                )}
                {visibleItems.map((item) => {
                  const Icon = item.icon
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      title={item.label}
                      onClick={() => setMobileOpen(false)}
                      className={({ isActive }) =>
                        `flex items-center gap-gutter-md px-gutter-sm py-gutter-sm rounded-sm transition-colors duration-state-change ${
                          isActive
                            ? 'bg-sidebar-muted text-on-sidebar'
                            : 'text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar'
                        }`
                      }
                    >
                      <Icon className="w-4 h-4 shrink-0" />
                      {!collapsed && (
                        <span className="font-label text-label-lg truncate">{item.label}</span>
                      )}
                    </NavLink>
                  )
                })}
              </div>
            )
          })}
        </nav>

        <div
          data-testid="sidebar-profile-footer"
          className={`shrink-0 p-gutter-md border-t border-sidebar-border flex items-center ${
            collapsed ? 'flex-col gap-gutter-sm' : 'justify-between gap-gutter-sm'
          }`}
        >
          <div className="flex items-center gap-gutter-md min-w-0">
            <div className="w-8 h-8 rounded-full bg-sidebar-muted text-on-sidebar flex items-center justify-center shrink-0">
              <span className="font-label text-label-sm">{getInitials(user?.full_name)}</span>
            </div>
            {!collapsed && (
              <div className="flex flex-col min-w-0">
                <span className="font-label text-label-md text-on-sidebar truncate">
                  {user?.full_name || 'Analyst'}
                </span>
                <span className="font-body text-body-sm text-on-sidebar-muted truncate">
                  {user?.role === 'admin' ? 'Admin' : user?.role || 'Fraud Operations'}
                </span>
              </div>
            )}
          </div>
          <button
            type="button"
            title="Sign Out"
            aria-label="Sidebar Sign Out"
            onClick={async () => {
              await logout()
              navigate('/login')
            }}
            className="p-gutter-xs rounded-xs text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar shrink-0"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </aside>

      {/* Main Content Column */}
      <div className="flex-1 flex flex-col min-w-0 overflow-x-hidden">
        {/* Top Navigation Bar */}
        <header
          data-testid="app-topbar"
          className="topbar-no-print h-14 bg-surface border-b border-border px-2 sm:px-gutter-lg lg:px-gutter-xl flex items-center justify-between gap-2 sm:gap-gutter-md lg:gap-gutter-lg shrink-0 min-w-0 max-w-full"
        >
          <div className="flex items-center gap-1.5 sm:gap-gutter-sm min-w-0 flex-1">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="md:hidden p-1.5 rounded-sm text-text-secondary hover:bg-surface-secondary hover:text-text-primary shrink-0"
            >
              <Menu className="w-4 h-4" />
            </button>
            <nav aria-label="Breadcrumb" className="flex items-center gap-gutter-sm min-w-0 flex-1">
              <span className="hidden 2xl:inline font-body text-body-sm text-text-secondary whitespace-nowrap">
                {sectionName}
              </span>
              <ChevronRight className="hidden 2xl:inline w-3.5 h-3.5 text-text-secondary shrink-0" />
              <span className="font-title text-title-sm text-text-primary truncate min-w-0">
                {pageTitle}
              </span>
            </nav>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-gutter-md shrink-0 min-w-0 max-w-full">
            <form onSubmit={handleGlobalSearch} className="relative w-40 xl:w-52 2xl:w-64 hidden lg:block">
              <Search className="w-4 h-4 text-text-secondary absolute left-gutter-md top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                value={globalSearch}
                onChange={(e) => setGlobalSearch(e.target.value)}
                placeholder="Search claims, customers..."
                className="w-full pl-9 pr-gutter-md py-gutter-xs rounded-sm border-border bg-background text-body-sm text-text-primary placeholder:text-text-secondary focus:border-primary focus:ring-1 focus:ring-primary"
              />
            </form>

            <div
              data-testid="live-sync-indicator"
              className="hidden lg:flex items-center gap-gutter-xs px-gutter-sm py-1 rounded-xs bg-surface-secondary border border-border text-label-sm font-label"
            >
              <span
                className={`w-2 h-2 rounded-full ${
                  connectionState === 'offline'
                    ? 'bg-risk-critical'
                    : connectionState === 'live'
                      ? 'bg-risk-low'
                      : 'bg-primary'
                }`}
              />
              <span className="text-text-primary">
                {connectionState === 'offline' ? 'Offline · Reconnecting' : connectionState === 'live' ? 'Live Sync' : 'Auto Sync'}
              </span>
              <span className="text-text-secondary font-mono text-mono-sm tabular-nums hidden xl:inline">
                {formatDateTimeIST(lastSyncedAt)}
              </span>
              <button
                type="button"
                aria-label="Sync now"
                onClick={() => syncNow()}
                className="text-primary hover:underline ml-1"
              >
                Refresh
              </button>
            </div>

            <span className="font-body text-body-sm text-text-secondary tabular-nums hidden 2xl:inline">
              {formatDateDDMMMYYYY(new Date().toISOString())}
            </span>

            {/* Employee-Scoped Global Theme Toggle */}
            <div className="relative flex items-center gap-gutter-xs">
              <button
                type="button"
                data-testid="global-theme-toggle"
                onClick={() => void toggleTheme()}
                disabled={themeSaving}
                aria-label={isDark ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
                title={isDark ? 'Dark Theme active — Switch to Light Theme' : 'Light Theme active — Switch to Dark Theme'}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-full border border-border bg-surface-secondary hover:bg-surface-hover text-text-primary text-label-sm font-label transition-colors disabled:opacity-60"
              >
                {isDark ? (
                  <>
                    <Moon className="w-3.5 h-3.5 text-primary" />
                    <span className="hidden sm:inline">Dark</span>
                  </>
                ) : (
                  <>
                    <Sun className="w-3.5 h-3.5 text-risk-medium" />
                    <span className="hidden sm:inline">Light</span>
                  </>
                )}
              </button>
              {(themeFeedback || themeError) && (
                <div
                  role="status"
                  data-testid="theme-feedback-toast"
                  className={`hidden md:inline-flex items-center px-2.5 py-1 rounded-xs text-[11px] font-label border whitespace-nowrap absolute right-0 top-full mt-1.5 z-50 shadow-sm ${
                    themeError
                      ? 'bg-risk-critical-bg border-risk-critical/40 text-risk-critical-text'
                      : 'bg-surface border-border text-risk-low-text'
                  }`}
                >
                  {themeError || themeFeedback}
                </div>
              )}
            </div>

            {/* Notifications */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setNotifOpen((o) => !o)}
                aria-label="Notifications"
                className="relative p-gutter-xs rounded-sm text-text-secondary hover:bg-surface-secondary hover:text-text-primary"
              >
                <Bell className="w-4 h-4" />
                {(notifData?.unread_count || 0) > 0 && (
                  <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-risk-critical" />
                )}
              </button>
              {notifOpen && (
                <div className="absolute right-0 mt-gutter-sm w-80 max-w-[calc(100vw-1rem)] bg-surface border border-border rounded shadow-sm z-40 flex flex-col">
                  <div className="px-gutter-md py-gutter-sm border-b border-border flex items-center justify-between">
                    <span className="font-title text-title-sm text-text-primary">Notification Center</span>
                    <button
                      type="button"
                      onClick={() => {
                        markReadMutation.mutate()
                        setNotifOpen(false)
                      }}
                      className="text-label-sm font-label text-primary hover:underline"
                    >
                      Mark all read
                    </button>
                  </div>
                  <div className="divide-y divide-border text-body-sm max-h-72 overflow-y-auto">
                    {(notifData?.items || []).length === 0 ? (
                      <div className="p-gutter-md text-text-secondary">No recent alerts.</div>
                    ) : (
                      notifData!.items.slice(0, 6).map((n) => (
                        <Link
                          key={n.notification_id}
                          to={n.claim_id ? `/workstation/${n.claim_id}` : '/claims'}
                          onClick={() => setNotifOpen(false)}
                          className="block p-gutter-md hover:bg-surface-secondary"
                        >
                          <div className="font-medium text-text-primary">{n.title}</div>
                          <p className="text-text-secondary mt-0.5">{n.message}</p>
                        </Link>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* User Account Dropdown */}
            <div className="relative pl-1.5 sm:pl-gutter-sm border-l border-border min-w-0">
              <button
                type="button"
                data-testid="topbar-user-menu-btn"
                onClick={() => setUserMenuOpen((o) => !o)}
                title={`${user?.full_name || 'User'} (${user?.role === 'admin' ? 'Admin' : user?.role || 'User'})`}
                aria-label={`${user?.full_name || 'User'} account menu`}
                className="inline-flex items-center gap-1.5 text-label-md font-label text-text-primary hover:text-primary min-w-0 max-w-full"
              >
                <span
                  data-testid="topbar-user-avatar"
                  aria-hidden="true"
                  className="w-6 h-6 sm:w-7 sm:h-7 rounded-full bg-primary/15 text-primary border border-primary/25 flex items-center justify-center text-label-sm font-label shrink-0"
                >
                  {getInitials(user?.full_name)}
                </span>
                <span
                  data-testid="topbar-user-name"
                  className="truncate min-w-0 max-w-[4.75rem] min-[375px]:max-w-[6.25rem] min-[430px]:max-w-[8.5rem] sm:max-w-[12rem] lg:max-w-[15rem]"
                >
                  {user?.full_name || 'User'}
                </span>
                {user?.role === 'admin' && (
                  <span
                    data-testid="admin-role-badge"
                    className="hidden min-[375px]:inline-flex px-1.5 py-0.5 rounded-xs bg-primary/10 text-primary border border-primary/20 text-label-sm font-label uppercase shrink-0"
                  >
                    Admin
                  </span>
                )}
                <ChevronDown className="w-3.5 h-3.5 text-text-secondary shrink-0" />
              </button>
              {userMenuOpen && (
                <div
                  data-testid="topbar-user-dropdown"
                  className="absolute right-0 mt-gutter-sm w-64 max-w-[calc(100vw-1rem)] bg-surface border border-border rounded shadow-sm z-40 py-gutter-xs"
                >
                  <div className="px-gutter-md py-gutter-sm border-b border-border">
                    <div data-testid="dropdown-full-name" className="text-label-md font-label text-text-primary break-words">
                      {user?.full_name}
                    </div>
                    <div className="text-body-sm text-text-secondary truncate">{user?.email}</div>
                    <div className="text-label-sm text-primary mt-0.5">
                      {user?.role === 'admin' ? 'Admin' : user?.role}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setUserMenuOpen(false)
                      setChangePwErr(null)
                      setCurrentPassword('')
                      setNewPassword('')
                      setConfirmNewPassword('')
                      setChangePwOpen(true)
                    }}
                    className="w-full px-gutter-md py-gutter-sm text-left text-body-sm text-text-primary hover:bg-surface-secondary flex items-center gap-gutter-sm"
                  >
                    <KeyRound className="w-3.5 h-3.5" />
                    <span>Change Password</span>
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      setUserMenuOpen(false)
                      await logout()
                      navigate('/login')
                    }}
                    className="w-full px-gutter-md py-gutter-sm text-left text-body-sm text-risk-critical-text hover:bg-surface-secondary flex items-center gap-gutter-sm"
                  >
                    <LogOut className="w-3.5 h-3.5" />
                    <span>Sign Out</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="flex-1 p-page-margin pb-24 sm:pb-28 flex flex-col gap-gutter-xl max-w-[1440px] w-full">
          {children}
        </main>
      </div>

      {changePwOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="change-pw-title"
          data-testid="change-password-modal"
          className="fixed inset-0 z-50 bg-background/80 backdrop-blur-sm flex items-center justify-center p-gutter-lg overflow-y-auto"
        >
          <form
            onSubmit={async (e) => {
              e.preventDefault()
              setChangePwErr(null)
              if (!isStrongPassword(newPassword)) {
                setChangePwErr('New password does not meet all security requirements.')
                return
              }
              if (newPassword !== confirmNewPassword) {
                setChangePwErr('New passwords do not match.')
                return
              }
              setChangePwBusy(true)
              try {
                const res = await apiFetch<{ message: string }>('/auth/change-password', {
                  method: 'POST',
                  body: JSON.stringify({
                    current_password: currentPassword,
                    new_password: newPassword,
                    confirm_password: confirmNewPassword,
                  }),
                })
                setChangePwOpen(false)
                await logout()
                navigate('/login', { replace: true, state: { resetMessage: res.message } })
              } catch (err) {
                setChangePwErr(err instanceof Error ? err.message : 'Unable to change password.')
              } finally {
                setChangePwBusy(false)
              }
            }}
            className="w-full max-w-md rounded-2xl bg-surface border border-border text-text-primary shadow-xl p-6 flex flex-col gap-4"
          >
            <header className="flex items-center justify-between border-b border-border pb-3.5">
              <div className="flex items-center gap-2.5">
                <ShieldCartLogo size="sm" />
                <div>
                  <h2 id="change-pw-title" className="text-base font-bold text-text-primary">
                    Change Account Password
                  </h2>
                  <p className="text-[11px] text-text-secondary">
                    Updating your password revokes existing active sessions.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setChangePwOpen(false)}
                aria-label="Close change password dialog"
                className="p-1.5 rounded-lg text-text-secondary hover:bg-surface-hover hover:text-text-primary"
              >
                <X className="w-4 h-4" />
              </button>
            </header>

            {changePwErr && (
              <div role="alert" className="p-3 rounded-lg bg-risk-critical-bg border border-risk-critical/40 text-risk-critical-text text-[13px]">
                {changePwErr}
              </div>
            )}

            <PasswordInput
              id="change-pw-current"
              data-testid="change-pw-current-input"
              label="Current Password *"
              required
              autoComplete="current-password"
              placeholder="Current Password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              visible={showCurrentPw}
              onToggleVisibility={() => setShowCurrentPw((s) => !s)}
              toggleAriaLabel={showCurrentPw ? 'Hide current password' : 'Show current password'}
            />

            <PasswordInput
              id="change-pw-new"
              data-testid="change-pw-new-input"
              label="New Password *"
              required
              autoComplete="new-password"
              placeholder="New Password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              visible={showNewPw}
              onToggleVisibility={() => setShowNewPw((s) => !s)}
              toggleAriaLabel={showNewPw ? 'Hide new password' : 'Show new password'}
            />

            <PasswordStrengthChecklist password={newPassword} variant="auto" />

            <PasswordInput
              id="change-pw-confirm"
              data-testid="change-pw-confirm-input"
              label="Confirm New Password *"
              required
              autoComplete="new-password"
              placeholder="Confirm New Password"
              value={confirmNewPassword}
              onChange={(e) => setConfirmNewPassword(e.target.value)}
              visible={showConfirmPw}
              onToggleVisibility={() => setShowConfirmPw((s) => !s)}
              toggleAriaLabel={showConfirmPw ? 'Hide confirm password' : 'Show confirm password'}
              error={confirmNewPassword.length > 0 && newPassword !== confirmNewPassword ? 'Passwords do not match.' : null}
            />

            <div className="flex items-center justify-end gap-2.5 pt-3 border-t border-border">
              <button
                type="button"
                onClick={() => setChangePwOpen(false)}
                className="px-4 py-2.5 rounded-lg border border-border bg-surface-secondary text-text-primary hover:bg-surface-hover text-sm font-medium"
              >
                Cancel
              </button>
              <AuthButton
                type="submit"
                data-testid="change-pw-submit-btn"
                loading={changePwBusy}
                disabled={changePwBusy || !isStrongPassword(newPassword) || newPassword !== confirmNewPassword || !currentPassword}
                className="!w-auto px-5 py-2.5"
              >
                {changePwBusy ? 'Updating...' : 'Update Password'}
              </AuthButton>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
