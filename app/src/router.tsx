import { createBrowserRouter, createHashRouter } from 'react-router-dom'
import { AppShell } from './components/layout/AppShell'
import { NorAmOverviewPage } from './pages/NorAmOverviewPage'
import { MarketPage } from './pages/MarketPage'
import { RegionPage } from './pages/RegionPage'
import { TerritoryStoresPage } from './pages/TerritoryStoresPage'
import { RetailerPage } from './pages/RetailerPage'
import { NewAuditPage } from './pages/NewAuditPage'

// Market-level jump-offs in the sidebar; tile-based drill-down within pages.
const routes = [
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <NorAmOverviewPage /> },
      { path: 'market/:country', element: <MarketPage /> },
      { path: 'region/:regionId', element: <RegionPage /> },
      { path: 'region/:regionId/territory/:territoryId', element: <TerritoryStoresPage /> },
      { path: 'region/:regionId/territory/:territoryId/retailer/:retailerId', element: <RetailerPage /> },
      { path: 'audit/new', element: <NewAuditPage /> },
    ],
  },
]

export const createAppRouter = (routing: 'browser' | 'hash') =>
  routing === 'hash' ? createHashRouter(routes) : createBrowserRouter(routes)
