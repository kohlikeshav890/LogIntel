import { QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { beforeAll, vi } from 'vitest'
import { createQueryClient } from '../api/queries'
import { routes } from '../app/router'
import { completed, health, id, json, model } from './fixtures'

beforeAll(async () => {
  // Warm the production route modules before timing DOM transitions under jsdom.
  const children = routes.flatMap((route) => route.children ?? [])
  await Promise.all(children.map((route) => typeof route.lazy === 'function' ? route.lazy() : undefined))
}, 30_000)

export function mount(path: string, custom?: (url: URL, init?: RequestInit) => Response | Promise<Response> | undefined) {
  const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = new URL(String(input))
    const override = custom?.(url, init)
    if (override) return override
    if (url.pathname.endsWith('/health')) return json(health)
    if (url.pathname.endsWith('/model')) return json(model)
    if (url.pathname.endsWith(`/analyses/${id}`)) return json(completed)
    if (url.pathname.endsWith('/analyses')) return json({ items: [], next_cursor: null })
    throw new Error(`Unhandled test request ${url.pathname}`)
  })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const client = createQueryClient()
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>)
  return { fetchMock, router, user: userEvent.setup() }
}
