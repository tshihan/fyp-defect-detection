import { createBrowserRouter } from 'react-router'
import { RedirectKeep } from '@/components/AppLink'
import { AppShell } from './AppShell'
import { Placeholder } from './Placeholder'

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <RedirectKeep to="/inspect" /> },
      { path: 'inspect', lazy: async () => ({ Component: (await import('@/pages/inspect/InspectPage')).InspectPage }) },
      { path: 'inspect/runs/:runId', lazy: async () => ({ Component: (await import('@/pages/inspect/RunPage')).RunPage }) },
      { path: 'inspect/conveyor', lazy: async () => ({ Component: (await import('@/pages/inspect/ConveyorPage')).ConveyorPage }) },
      { path: 'review', element: <RedirectKeep to="/review/queue" /> },
      { path: 'review/queue', lazy: async () => ({ Component: (await import('@/pages/review/ReviewQueuePage')).ReviewQueuePage }) },
      { path: 'review/progress', lazy: async () => ({ Component: (await import('@/pages/review/ReviewProgressPage')).ReviewProgressPage }) },
      { path: 'review/project', lazy: async () => ({ Component: (await import('@/pages/review/ReviewProgressPage')).ProjectReviewPage }) },
      { path: 'review/retrain', lazy: async () => ({ Component: (await import('@/pages/review/RetrainPage')).RetrainPage }) },
      { path: 'audit', element: <RedirectKeep to="/audit/quality" /> },
      { path: 'audit/quality', lazy: async () => ({ Component: (await import('@/pages/audit/QualityPage')).QualityPage }) },
      { path: 'audit/history/:runId?', lazy: async () => ({ Component: (await import('@/pages/audit/HistoryPage')).HistoryPage }) },
      { path: 'audit/reviews/:exportId?', lazy: async () => ({ Component: (await import('@/pages/audit/ReviewRecordPage')).ReviewRecordPage }) },
      { path: 'audit/reports', lazy: async () => ({ Component: (await import('@/pages/audit/ReportsPage')).ReportsPage }) },
      { path: '*', element: <Placeholder name="Not found" /> },
    ],
  },
])
