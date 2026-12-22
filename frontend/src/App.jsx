import { lazy, Suspense } from 'react'
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import { EmptyState, Skeleton } from './components/ui'
import { FileScopeProvider } from './context/FileScope'
import { AppLayout } from './layouts/AppLayout'

// Pages are code-split so the charting library only loads where charts are shown.
const OverviewPage = lazy(() => import('./pages/OverviewPage'))
const LogExplorerPage = lazy(() => import('./pages/LogExplorerPage'))
const AnomaliesPage = lazy(() => import('./pages/AnomaliesPage'))
const AnomalyDetailsPage = lazy(() => import('./pages/AnomalyDetailsPage'))
const ErrorAnalyticsPage = lazy(() => import('./pages/ErrorAnalyticsPage'))
const ReportsPage = lazy(() => import('./pages/ReportsPage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))

function PageFallback() {
  return (
    <div className="space-y-4" aria-busy="true">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-64 w-full" />
    </div>
  )
}

function NotFound() {
  return (
    <EmptyState
      title="Page not found"
      description="The page you are looking for does not exist."
      action={
        <Link className="text-sm text-primary hover:underline" to="/">
          Back to overview
        </Link>
      }
    />
  )
}

const page = (Component) => (
  <Suspense fallback={<PageFallback />}>
    <Component />
  </Suspense>
)

export default function App() {
  return (
    <BrowserRouter>
      <FileScopeProvider>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={page(OverviewPage)} />
            <Route path="logs" element={page(LogExplorerPage)} />
            <Route path="anomalies" element={page(AnomaliesPage)} />
            <Route path="anomalies/:anomalyId" element={page(AnomalyDetailsPage)} />
            <Route path="errors" element={page(ErrorAnalyticsPage)} />
            <Route path="reports" element={page(ReportsPage)} />
            <Route path="settings" element={page(SettingsPage)} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </FileScopeProvider>
    </BrowserRouter>
  )
}
