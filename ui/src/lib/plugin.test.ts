import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setFetch } from './api'
import { bridge } from './bridge'
import PluginView from './PluginView.svelte'

type Route = (url: URL, body: any) => [number, any]

function serve(routes: Record<string, Route>) {
  const calls: { path: string; body: any }[] = []
  setFetch((async (input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://127.0.0.1:8765')
    const body = init?.body ? JSON.parse(String(init.body)) : null
    calls.push({ path: url.pathname, body })
    const route = routes[url.pathname]
    const [status, result] = route ? route(url, body) : [200, { ok: true, result: {} }]
    return new Response(JSON.stringify(result.ok === false ? result : { ok: true, result }), { status })
  }) as any)
  return calls
}

const STATUS = { project: 'Song', branch: 'main', version: 'abc', on_older_version: false, changes: [] }
const common: Record<string, Route> = {
  '/api/projects': () => [200, { projects: [] }],
  '/api/status': () => [200, STATUS],
  '/api/log': () => [200, { versions: [] }],
  '/api/branches': () => [200, { branches: [] }],
  '/api/live': () => [200, { running: false }],
}

beforeEach(() => {
  history.replaceState(null, '', '/?view=plugin')
})

afterEach(() => {
  delete window.acmPluginGetProject
  delete window.acmPluginSetProject
  delete window.acmPluginChooseFolder
  setFetch((...a) => fetch(...a))
})

describe('bridge', () => {
  it('is absent in a browser', async () => {
    expect(bridge.present).toBe(false)
    expect(await bridge.project()).toBe('')
    expect(await bridge.chooseFolder()).toBe('')
    await bridge.setProject('/x') // (nothing to tell)
  })

  it('asks the plugin', async () => {
    window.acmPluginGetProject = async () => '/Music/Song Project'
    window.acmPluginSetProject = vi.fn(async () => true)
    window.acmPluginChooseFolder = async () => '/picked'
    expect(bridge.present).toBe(true)
    expect(await bridge.project()).toBe('/Music/Song Project')
    await bridge.setProject('/y')
    expect(window.acmPluginSetProject).toHaveBeenCalledWith('/y')
    expect(await bridge.chooseFolder()).toBe('/picked')
  })

  it('prefers the page\'s ?project=', async () => {
    history.replaceState(null, '', '/?view=plugin&project=%2Fa%20b')
    window.acmPluginGetProject = async () => '/other'
    expect(await bridge.project()).toBe('/a b')
  })
})

describe('PluginView', () => {
  it('opens the project the plugin remembers', async () => {
    window.acmPluginGetProject = async () => '/Music/Song Project'
    serve({ ...common, '/api/projects': (u, b) => [200, { projects: b ? [{ path: b.path, name: 'Song', missing: false }] : [] }] })
    render(PluginView)
    await waitFor(() => expect(screen.getByText('Change project…')).toBeTruthy())
    expect(screen.getByRole('tab', { name: /Changes/ })).toBeTruthy()
  })

  it('suggests the set open in Live, then remembers the choice', async () => {
    window.acmPluginGetProject = async () => ''
    window.acmPluginSetProject = vi.fn(async () => true)
    window.acmPluginChooseFolder = async () => ''
    const calls = serve({
      ...common,
      '/api/current': () => [200, { project: '/Music/Beat Project' }],
      '/api/projects': (u, b) => [200, { projects: b ? [{ path: b.path, name: 'Beat', missing: false }] : [] }],
    })
    render(PluginView)
    const use = await screen.findByText(/Use Beat/)
    expect(screen.getByText('Choose folder…')).toBeTruthy()
    await fireEvent.click(use)
    await waitFor(() => expect(window.acmPluginSetProject).toHaveBeenCalledWith('/Music/Beat Project'))
    expect(calls.some(c => c.path === '/api/projects' && c.body?.path === '/Music/Beat Project')).toBe(true)
  })

  it('offers to start tracking a folder that isn\'t yet', async () => {
    window.acmPluginGetProject = async () => ''
    window.acmPluginSetProject = vi.fn(async () => true)
    window.acmPluginChooseFolder = async () => '/Music/New Project'
    const calls = serve({
      ...common,
      '/api/current': () => [200, { project: '' }],
      '/api/projects': (u, b) => {
        if (b && !b.init) return [404, { ok: false, error: { code: 'not_a_project', message: 'not tracked' } }]
        return [200, { projects: b ? [{ path: b.path, name: 'New', missing: false }] : [] }]
      },
    })
    render(PluginView)
    await fireEvent.click(await screen.findByText('Choose folder…'))
    const start = await screen.findByText('Start tracking it')
    expect(screen.getByText('Start keeping versions of New?')).toBeTruthy()
    await fireEvent.click(start)
    await waitFor(() => expect(window.acmPluginSetProject).toHaveBeenCalledWith('/Music/New Project'))
    expect(calls.some(c => c.body?.init === true)).toBe(true)
  })
})
