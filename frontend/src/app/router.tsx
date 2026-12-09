import { createBrowserRouter } from 'react-router'
import { RedirectKeep } from '@/components/AppLink'
import { AppShell } from './AppShell'
import { Placeholder } from './Placeholder'
import { HistoryPage } from '@/pages/audit/HistoryPage'
import { QualityPage } from '@/pages/audit/QualityPage'
import { ReportsPage } from '@/pages/audit/ReportsPage'
import { ReviewRecordPage } from '@/pages/audit/ReviewRecordPage'
import { ConveyorPage } from '@/pages/inspect/ConveyorPage'
import { InspectPage } from '@/pages/inspect/InspectPage'
import { RunPage } from '@/pages/inspect/RunPage'
import { RetrainPage } from '@/pages/review/RetrainPage'
import { ReviewProgressPage } from '@/pages/review/ReviewProgressPage'
import { ReviewQueuePage } from '@/pages/review/ReviewQueuePage'

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <RedirectKeep to="/inspect" /> },
      { path: 'inspect', element: <InspectPage /> },
      { path: 'inspect/runs/:runId', element: <RunPage /> },
      { path: 'inspect/conveyor', element: <ConveyorPage /> },
      { path: 'review', element: <RedirectKeep to="/review/queue" /> },
      { path: 'review/queue', element: <ReviewQueuePage /> },
      { path: 'review/progress', element: <ReviewProgressPage /> },
      { path: 'review/retrain', element: <RetrainPage /> },
      { path: 'audit', element: <RedirectKeep to="/audit/quality" /> },
      { path: 'audit/quality', element: <QualityPage /> },
      { path: 'audit/history/:runId?', element: <HistoryPage /> },
      { path: 'audit/reviews/:exportId?', element: <ReviewRecordPage /> },
      { path: 'audit/reports', element: <ReportsPage /> },
      { path: '*', element: <Placeholder name="Not found" /> },
    ],
  },
])
