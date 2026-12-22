// What differs between hosts (Mac dev server, SharePoint web part). Set once,
// before the first render, by the host's entry file: main.tsx or sharepoint.tsx.
import { httpDataSource, type DataSource } from '@/lib/dataSource'

export interface Platform {
  dataSource: DataSource
  /** Keep the working copy in browser storage. Off in SharePoint, where other
   *  web parts on the same address could read it. */
  persistDb: boolean
  /** Null where PreBook is not available yet. */
  prebookUrl: string | null
  /** Short note at the foot of the side menu. */
  footnote: string
  noDataMessage: string
}

let current: Platform = {
  dataSource: httpDataSource(),
  persistDb: true,
  prebookUrl: '/prebook/index.html',
  footnote: 'local only',
  noDataMessage: 'No data/secured/roster.json found. Drop the roster there — see data/secured/SALES_DATA_FORMAT.md.',
}

export const platform = (): Platform => current
export const configurePlatform = (next: Partial<Platform>) => { current = { ...current, ...next } }
