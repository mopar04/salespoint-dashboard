// Entry for the SharePoint web part (built by vite.sharepoint.config.ts).
//
// The app renders in a shadow root, so SharePoint's styles don't reach it and
// ours don't leak onto the page.
import ReactDOM from 'react-dom/client'
import { App } from './App'
import { configurePlatform } from '@/lib/platform'
import { sampleDataSource } from '@/lib/dataSource'
import './index.css'

declare const __APP_CSS__: string

const PROPERTIES_ID = 'salespoint-css-properties'

/** Tailwind declares its --tw-* variables with @property, which browsers ignore
 *  inside a shadow root. Registering them on the page has no visual effect there. */
function registerProperties(css: string) {
  if (document.getElementById(PROPERTIES_ID)) return
  const el = document.createElement('style')
  el.id = PROPERTIES_ID
  el.textContent = (css.match(/@property\s+--tw-[\w-]+\s*\{[^}]*\}/g) ?? []).join('\n')
  document.head.appendChild(el)
}

export function mount(host: HTMLElement): () => void {
  configurePlatform({
    dataSource: sampleDataSource(),
    persistDb: false,
    prebookUrl: null,
    footnote: 'changes are not saved',
    noDataMessage: 'This pilot version shows sample data only.',
  })
  registerProperties(__APP_CSS__)

  const shadow = host.shadowRoot ?? host.attachShadow({ mode: 'open' })
  const style = document.createElement('style')
  style.textContent = __APP_CSS__
  const container = document.createElement('div')
  container.className = 'app-root'
  shadow.replaceChildren(style, container)

  // Fill what is left of the window below SharePoint's own header.
  const fit = () => {
    const top = Math.max(0, host.getBoundingClientRect().top)
    const height = Math.max(520, window.innerHeight - top)
    host.style.setProperty('--app-height', `${height}px`)
  }
  fit()
  window.addEventListener('resize', fit)

  const root = ReactDOM.createRoot(container)
  root.render(<App routing="hash" />)
  return () => {
    window.removeEventListener('resize', fit)
    root.unmount()
    shadow.replaceChildren()
  }
}
