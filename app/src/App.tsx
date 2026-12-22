import { useState } from 'react'
import { RouterProvider } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createAppRouter } from './router'

/** The whole dashboard. `hash` routing keeps page addresses after a "#", for
 *  hosts that own the rest of the URL (SharePoint). */
export function App({ routing }: { routing: 'browser' | 'hash' }) {
  const [router] = useState(() => createAppRouter(routing))
  const [queryClient] = useState(() => new QueryClient())
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  )
}
