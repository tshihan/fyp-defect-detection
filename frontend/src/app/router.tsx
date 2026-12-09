import { createBrowserRouter } from 'react-router'
import { RedirectKeep } from '@/components/AppLink'
import { AppShell } from './AppShell'
import { Placeholder } from './Placeholder'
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
      { path: 'audit/quality', element: <Placeholder name="AI quality" /> },
      { path: 'audit/history/:runId?', element: <Placeholder name="History" /> },
      { path: 'audit/reviews/:exportId?', element: <Placeholder name="Review record" /> },
      { path: 'audit/reports', element: <Placeholder name="Reports" /> },
      { path: '*', element: <Placeholder name="Not found" /> },
    ],
  },
])
