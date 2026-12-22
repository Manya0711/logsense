import {
  Activity,
  AlertTriangle,
  Bug,
  FileBarChart,
  LayoutDashboard,
  Menu,
  ScrollText,
  Settings,
  X,
} from 'lucide-react'
import { useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { api } from '../api/client'
import { ErrorBoundary } from '../components/ui/ErrorBoundary'
import { useFileScope } from '../context/fileScopeContext'
import { useApi } from '../hooks/useApi'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/logs', label: 'Log Explorer', icon: ScrollText },
  { to: '/anomalies', label: 'Anomaly Detection', icon: AlertTriangle },
  { to: '/errors', label: 'Error Analytics', icon: Bug },
  { to: '/reports', label: 'Reports', icon: FileBarChart },
  { to: '/settings', label: 'Settings', icon: Settings },
]

function Brand() {
  return (
    <div className="flex items-center gap-2.5 px-5 py-5">
      <span className="grid size-8 place-items-center rounded-lg bg-primary text-white">
        <Activity size={18} aria-hidden />
      </span>
      <div>
        <p className="text-sm font-semibold leading-tight text-ink">LogSense</p>
        <p className="text-[11px] leading-tight text-faint">Log anomaly detection</p>
      </div>
    </div>
  )
}

function Nav({ onNavigate }) {
  return (
    <nav className="flex-1 space-y-0.5 px-3" aria-label="Main">
      {NAV.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={onNavigate}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
              isActive ? 'bg-primary/15 text-blue-200' : 'text-muted hover:bg-white/5 hover:text-ink'
            }`
          }
        >
          <Icon size={17} aria-hidden />
          {label}
        </NavLink>
      ))}
    </nav>
  )
}

function ApiStatus() {
  const health = useApi((signal) => api.system.health(signal), [], { interval: 30000 })
  const ok = health.data?.status === 'ok'
  const checking = health.loading && !health.data && !health.error
  const label = checking ? 'Checking API…' : ok ? 'API connected' : 'API unavailable'
  return (
    <div className="m-3 flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-xs text-muted" role="status">
      <span className={`size-2 rounded-full ${ok ? 'bg-success' : checking ? 'bg-faint' : 'bg-danger'}`} aria-hidden />
      {label}
    </div>
  )
}

function FileSelector() {
  const { fileId, setFileId, completedFiles } = useFileScope()
  return (
    <label className="flex min-w-0 items-center gap-2 text-xs text-muted">
      <span className="hidden sm:inline">Scope</span>
      <select
        value={fileId ?? ''}
        onChange={(e) => setFileId(e.target.value ? Number(e.target.value) : null)}
        className="h-9 min-w-0 max-w-64 rounded-lg border border-line-strong bg-raised px-3 pr-8 text-sm text-ink focus:border-primary focus:outline-none"
        aria-label="Data scope"
      >
        <option value="">All processed files ({completedFiles.length})</option>
        {completedFiles.map((f) => (
          <option key={f.id} value={f.id}>
            #{f.id} · {f.original_filename}
          </option>
        ))}
      </select>
    </label>
  )
}

export function AppLayout() {
  const location = useLocation()
  // The drawer remembers the path it was opened on, so any navigation closes it.
  const [openedAt, setOpenedAt] = useState(null)
  const open = openedAt === location.pathname
  const setOpen = (value) => setOpenedAt(value ? location.pathname : null)

  return (
    <div className="flex h-full">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-line bg-sidebar lg:flex">
        <Brand />
        <Nav />
        <ApiStatus />
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button type="button" className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} aria-label="Close menu" />
          <aside className="relative flex h-full w-64 flex-col bg-sidebar">
            <button
              type="button"
              className="absolute right-3 top-5 rounded p-1 text-muted hover:text-ink"
              onClick={() => setOpen(false)}
              aria-label="Close menu"
            >
              <X size={18} />
            </button>
            <Brand />
            <Nav onNavigate={() => setOpen(false)} />
            <ApiStatus />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-line bg-bg/90 px-4 backdrop-blur sm:px-6">
          <button
            type="button"
            className="rounded-lg p-2 text-muted hover:bg-white/5 hover:text-ink lg:hidden"
            onClick={() => setOpen(true)}
            aria-label="Open menu"
          >
            <Menu size={18} />
          </button>
          <div className="flex-1" />
          <FileSelector />
        </header>
        <main className="relative flex-1 overflow-y-auto px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-7xl">
            <ErrorBoundary key={location.pathname}>
              <Outlet />
            </ErrorBoundary>
          </div>
        </main>
      </div>
    </div>
  )
}
