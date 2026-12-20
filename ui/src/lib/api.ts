// The app's API (acm serve): each call answers what `acm ... --json` does.
// A failure throws ApiError with the command's error code, hint and, for a
// merge, its conflicts.

import type {
  Branch, Change, Choice, CommitResult, Conflict, DiffFile, Live, MergePreview, MergeResult, Move, Parked, Project, Status,
  Version,
} from './types'

export class ApiError extends Error {
  code: string
  hint: string
  status: number
  conflicts: Conflict[]
  set: string
  suggestion: string
  constructor(status: number, e: Record<string, any>) {
    super(e?.message || `request failed (${status})`)
    this.status = status
    this.code = e?.code || 'error'
    this.hint = e?.hint || ''
    this.conflicts = e?.conflicts || []
    this.set = e?.set || ''
    this.suggestion = e?.suggestion || ''
  }
}

export type Fetch = typeof fetch

let fetcher: Fetch = (...a) => fetch(...a)

/** For tests: answer requests another way. */
export function setFetch(f: Fetch): void {
  fetcher = f
}

async function call<T>(method: 'GET' | 'POST', path: string, params: Record<string, unknown> = {}): Promise<T> {
  let url = '/api/' + path
  const init: RequestInit = { method, headers: {} }
  if (method === 'GET') {
    const q = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== '' && v !== false) q.set(k, String(v))
    }
    const s = q.toString()
    if (s) url += '?' + s
  } else {
    init.headers = { 'Content-Type': 'application/json' }
    init.body = JSON.stringify(params)
  }
  let res: Response
  try {
    res = await fetcher(url, init)
  } catch {
    throw new ApiError(0, { code: 'unreachable', message: "Can't reach Ableton Commit: is `acm serve` running?" })
  }
  let body: any
  try {
    body = await res.json()
  } catch {
    throw new ApiError(res.status, { code: 'error', message: `bad answer (${res.status})` })
  }
  if (!res.ok || !body?.ok) throw new ApiError(res.status, body?.error || {})
  return body.result as T
}

export const api = {
  projects: () => call<{ projects: Project[] }>('GET', 'projects').then(r => r.projects),
  addProject: (path: string, init = false) =>
    call<{ projects: Project[] }>('POST', 'projects', { path, init }).then(r => r.projects),
  removeProject: (path: string) => call<{ projects: Project[] }>('POST', 'projects/remove', { path }).then(r => r.projects),
  live: (project: string) => call<Live>('GET', 'live', { project }),
  current: () => call<{ project: string }>('GET', 'current').then(r => r.project),
  openApp: (tab = '') => call('POST', 'open-app', { tab }),

  status: (project: string) => call<Status>('GET', 'status', { project }),
  log: (project: string, opts: { n?: number; all?: boolean; branch?: string } = {}) =>
    call<{ versions: Version[] }>('GET', 'log', { project, ...opts }).then(r => r.versions),
  branches: (project: string) => call<{ branches: Branch[] }>('GET', 'branches', { project }).then(r => r.branches),
  parked: (project: string) => call<{ parked: Parked[] }>('GET', 'parked', { project }).then(r => r.parked),
  diff: (project: string, from = '', to = '') =>
    call<{ files: DiffFile[] }>('GET', 'diff', { project, from, to }).then(r => r.files),
  mergePreview: (project: string, branch: string) => call<MergePreview>('GET', 'merge/preview', { project, branch }),

  commit: (project: string, message: string, details = '', paths: string[] = []) =>
    call<CommitResult>('POST', 'commit', { project, message, details, paths }),
  newBranch: (project: string, name: string, from = '') =>
    call<{ op: string; head: string; move?: Move }>('POST', 'branch', { project, op: 'new', name, from }),
  archiveBranch: (project: string, name: string) => call('POST', 'branch', { project, op: 'archive', name }),
  switchTo: (project: string, branch: string, force = false) => call<Move>('POST', 'switch', { project, branch, force }),
  goto: (project: string, ref: string, force = false) => call<Move>('POST', 'goto', { project, ref, force }),
  merge: (project: string, branch: string, opts: { message?: string; strategy?: string; resolve?: Record<string, Choice>; force?: boolean } = {}) =>
    call<MergeResult>('POST', 'merge', { project, branch, ...opts }),
  bringParked: (project: string, place: string) => call('POST', 'parked', { project, op: 'bring', place }),
  discardParked: (project: string, place: string) => call('POST', 'parked', { project, op: 'discard', place }),
  discard: (project: string, paths: string[] = [], force = false) =>
    call<{ discarded: Change[] }>('POST', 'discard', { project, paths, force }),
  exportVersion: (project: string, ref: string) =>
    call<{ version: string; folder: string }>('POST', 'export', { project, ref }),
  open: (project: string, path = '', absolute = '') => call('POST', 'open', { project, path, absolute }),
}
