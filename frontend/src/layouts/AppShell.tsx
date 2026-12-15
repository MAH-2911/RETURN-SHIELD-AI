import React, { useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity,
  Bell,
  ChevronDown,
  ChevronRight,
  ClipboardCheck,
  FileBarChart2,
  FileText,
  FlaskConical,
  Gauge,
  History,
  LayoutDashboard,
  LogOut,
  Microscope,
  PanelLeftClose,
  PanelLeftOpen,
  ScanEye,
  Search,
  Settings,
  Share2,
  ShieldCheck,
  SlidersHorizontal,
  Users,
} from 'lucide-react'
import { apiFetch } from '@/api/client'
import { useAuth } from '@/context/AuthContext'
import { formatDateDDMMMYYYY, getInitials } from '@/utils/format'

interface NavGroup {
  group: string
  items: Array<{
    to: string
    label: string
    icon: React.ComponentType<{ className?: string }>
    adminOnly?: boolean
  }>
}

const NAV_GROUPS: NavGroup[] = [
  {
    group: 'Overview',
    items: [{ to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard }],
  },
  {
    group: 'Investigations',
    items: [
      { to: '/claims', label: 'Return Claims', icon: FileText },
      { to: '/workstation', label: 'Workstation', icon: Microscope },
      { to: '/fraud-network', label: 'Fraud Network', icon: Share2 },
      { to: '/evidence-inspector', label: 'Evidence Inspector', icon: ScanEye },
    ],
  },
  {
    group: 'Intelligence',
    items: [
      { to: '/behavioral-analytics', label: 'Behavioral Analytics', icon: Activity },
      { to: '/risk-intelligence', label: 'Risk Intelligence', icon: Gauge },
      { to: '/simulation-lab', label: 'Simulation Lab', icon: FlaskConical },
    ],
  },
  {
    group: 'Management',
    items: [
      { to: '/review-center', label: 'Review Center', icon: ClipboardCheck },
      { to: '/reports', label: 'Reports', icon: FileBarChart2 },
      { to: '/policies', label: 'Policy Management', icon: SlidersHorizontal },
    ],
  },
  {
    group: 'Administration',
    items: [
      { to: '/audit-logs', label: 'Audit Logs', icon: History },
      { to: '/users', label: 'User Management', icon: Users, adminOnly: true },
      { to: '/settings', label: 'System Settings', icon: Settings },
    ],
  },
]

const ROUTE_TITLES: Record<string, [string, string]> = {
  '/dashboard': ['Overview', 'Risk Intelligence Dashboard'],
  '/claims': ['Investigations', 'Return Claims'],
  '/workstation': ['Investigations', 'AI Investigation Workstation'],
  '/fraud-network': ['Investigations', 'Fraud Network Graph'],
  '/evidence-inspector': ['Investigations', 'Visual Evidence Inspector'],
  '/behavioral-analytics': ['Intelligence', 'Behavioral Analytics'],
  '/risk-intelligence': ['Intelligence', 'Risk Intelligence'],
  '/simulation-lab': ['Intelligence', 'Fraud Simulation Lab'],
  '/review-center': ['Management', 'Analyst Review Center'],
  '/reports': ['Management', 'Investigation Reports'],
  '/policies': ['Management', 'Policy Management'],
  '/audit-logs': ['Administration', 'Audit Logs'],
  '/users': ['Administration', 'User Management'],
  '/settings': ['Administration', 'System Settings'],
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const [collapsed, setCollapsed] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [userMenuOpen, setUserMenuOpen] = useState(false)
  const [globalSearch, setGlobalSearch] = useState('')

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
      {/* Persistent 240px Charcoal Sidebar */}
      <aside
        className={`${
          collapsed ? 'w-16' : 'w-60'
        } shrink-0 min-h-screen bg-sidebar text-on-sidebar border-r border-sidebar-border flex flex-col justify-between transition-all duration-state-change`}
      >
        <div className="flex flex-col">
          <div className="h-14 px-gutter-lg border-b border-sidebar-border flex items-center justify-between">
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
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="p-gutter-xs rounded-xs text-on-sidebar-muted hover:bg-sidebar-muted hover:text-on-sidebar"
            >
              {collapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
            </button>
          </div>

          <nav className="p-gutter-md flex flex-col gap-gutter-lg" aria-label="Main navigation">
            {NAV_GROUPS.map((grp) => {
              const visibleItems = grp.items.filter(
                (item) => !item.adminOnly || user?.role === 'System Administrator'
              )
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
        </div>

        <div className="p-gutter-md border-t border-sidebar-border flex items-center gap-gutter-md">
          <div className="w-8 h-8 rounded-full bg-sidebar-muted text-on-sidebar flex items-center justify-center shrink-0">
            <span className="font-label text-label-sm">{getInitials(user?.full_name)}</span>
          </div>
          {!collapsed && (
            <div className="flex flex-col min-w-0">
              <span className="font-label text-label-md text-on-sidebar truncate">
                {user?.full_name || 'Analyst'}
              </span>
              <span className="font-body text-body-sm text-on-sidebar-muted truncate">
                {user?.role || 'Fraud Operations'}
              </span>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Navigation Bar */}
        <header className="topbar-no-print h-14 bg-surface border-b border-border px-gutter-xl flex items-center justify-between gap-gutter-lg shrink-0">
          <nav aria-label="Breadcrumb" className="flex items-center gap-gutter-sm">
            <span className="font-body text-body-sm text-text-secondary">{sectionName}</span>
            <ChevronRight className="w-3.5 h-3.5 text-text-secondary" />
            <span className="font-title text-title-sm text-text-primary">{pageTitle}</span>
          </nav>

          <div className="flex items-center gap-gutter-md">
            <form onSubmit={handleGlobalSearch} className="relative w-64 hidden md:block">
              <Search className="w-4 h-4 text-text-secondary absolute left-gutter-md top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                value={globalSearch}
                onChange={(e) => setGlobalSearch(e.target.value)}
                placeholder="Search claims, customers..."
                className="w-full pl-9 pr-gutter-md py-gutter-xs rounded-sm border-border bg-background text-body-sm text-text-primary placeholder:text-text-secondary focus:border-primary focus:ring-1 focus:ring-primary"
              />
            </form>

            <span className="font-body text-body-sm text-text-secondary tabular-nums hidden lg:inline">
              {formatDateDDMMMYYYY(new Date().toISOString())}
            </span>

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
                <div className="absolute right-0 mt-gutter-sm w-80 bg-surface border border-border rounded shadow-sm z-40 flex flex-col">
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
            <div className="relative pl-gutter-sm border-l border-border">
              <button
                type="button"
                onClick={() => setUserMenuOpen((o) => !o)}
                className="inline-flex items-center gap-gutter-xs text-label-md font-label text-text-primary hover:text-primary"
              >
                <span>{user?.full_name || 'User'}</span>
                <ChevronDown className="w-3.5 h-3.5 text-text-secondary" />
              </button>
              {userMenuOpen && (
                <div className="absolute right-0 mt-gutter-sm w-56 bg-surface border border-border rounded shadow-sm z-40 py-gutter-xs">
                  <div className="px-gutter-md py-gutter-sm border-b border-border">
                    <div className="text-label-md font-label text-text-primary">{user?.full_name}</div>
                    <div className="text-body-sm text-text-secondary truncate">{user?.email}</div>
                    <div className="text-label-sm text-primary mt-0.5">{user?.role}</div>
                  </div>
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

        <main className="flex-1 p-page-margin flex flex-col gap-gutter-xl max-w-[1440px] w-full">
          {children}
        </main>
      </div>
    </div>
  )
}
