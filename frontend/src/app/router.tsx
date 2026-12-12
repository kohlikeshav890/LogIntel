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
    { path: '*', element: <NotFound /> },
  ],
}]
