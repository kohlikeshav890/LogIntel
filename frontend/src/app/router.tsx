import { Link, type RouteObject } from 'react-router'
import { LoadState, PageHeading } from '../components/ui'
import { Analyses } from '../pages/Analyses'
import { Overview } from '../pages/Overview'
import { Upload } from '../pages/Upload'
import { Shell } from './Shell'

function NotFound() {
  return <><PageHeading title="Page not found" description="This path does not match an available LogIntel page." />
    <Link className="button primary" to="/">Back to overview</Link></>
}

export const routes: RouteObject[] = [{
  element: <Shell />,
  children: [
    { index: true, element: <Overview /> },
    { path: 'analyses', element: <Analyses /> },
    { path: 'analyses/new', element: <Upload /> },
    { path: 'analyses/:analysisId', hydrateFallbackElement: <div className="panel"><LoadState label="Opening analysis summary…" /></div>,
      lazy: async () => ({ Component: (await import('../pages/Analysis')).default }) },
    { path: 'investigate', element: <Analyses investigate /> },
    { path: 'analyses/:analysisId/sessions', hydrateFallbackElement: <LoadState label="Opening session explorer…" />,
      lazy: async () => ({ Component: (await import('../pages/Sessions')).default }) },
    { path: 'analyses/:analysisId/sessions/:sessionId', hydrateFallbackElement: <LoadState label="Opening session investigation…" />,
      lazy: async () => ({ Component: (await import('../pages/Session')).default }) },
    { path: 'analyses/:analysisId/logs', hydrateFallbackElement: <LoadState label="Opening evidence explorer…" />,
      lazy: async () => ({ Component: (await import('../pages/Evidence')).default }) },
    { path: 'evaluation', hydrateFallbackElement: <LoadState label="Opening model evaluation…" />,
      lazy: async () => ({ Component: (await import('../pages/Evaluation')).default }) },
    { path: 'model', hydrateFallbackElement: <LoadState label="Opening model inspector…" />,
      lazy: async () => ({ Component: (await import('../pages/Model')).default }) },
    { path: 'predict', hydrateFallbackElement: <LoadState label="Opening structured prediction…" />,
      lazy: async () => ({ Component: (await import('../pages/Predict')).default }) },
    { path: '*', element: <NotFound /> },
  ],
}]
