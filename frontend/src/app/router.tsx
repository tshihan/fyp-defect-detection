import { createBrowserRouter } from 'react-router'
import { RedirectKeep } from '@/components/AppLink'
import { AppShell } from './AppShell'
import { Placeholder } from './Placeholder'
import { ConveyorPage } from '@/pages/inspect/ConveyorPage'
import { InspectPage } from '@/pages/inspect/InspectPage'
import { RunPage } from '@/pages/inspect/RunPage'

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
      { path: 'review/queue', element: <Placeholder name="Review queue" /> },
      { path: 'review/progress', element: <Placeholder name="Review progress" /> },
      { path: 'review/retrain', element: <Placeholder name="Retrain" /> },
      { path: 'audit', element: <RedirectKeep to="/audit/quality" /> },
      { path: 'audit/quality', element: <Placeholder name="AI quality" /> },
      { path: 'audit/history/:runId?', element: <Placeholder name="History" /> },
      { path: 'audit/reviews/:exportId?', element: <Placeholder name="Review record" /> },
      { path: 'audit/reports', element: <Placeholder name="Reports" /> },
      { path: '*', element: <Placeholder name="Not found" /> },
    ],
  },
])
