// The app's API (dcm serve): each call answers what `dcm ... --json` does.
// A failure throws ApiError with the command's error code, hint and, for a
// merge, its conflicts.

import type {
  BackupJob, BackupResult, BackupSize, Branch, HandOff, Change, Choice, CommitResult, Conflict, DiffFile, FileVersion, Live, MergePreview, MergeResult, Move, UndoPreview, UndoResult, Project, ProjectCheck, Shown, Status,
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
    // The command line's words (`--force`, `dcm ...`, hints for agents) don't
    // fit the app: say what to do here instead.
    const own = APP_WORDS[this.code]?.(this)
    if (own) {
      this.message = own[0]
      this.hint = own[1]
    }
  }
}

const APP_WORDS: Record<string, (e: ApiError) => [string, string]> = {
  set_open_in_live: e => [
    e.set ? `“${e.set.replace(/\.als$/i, '')}” is open in Live.` : 'A set of this project is open in Live.',
    'Save it, then open another set in Live (File › New Live Set) and try again: Live would save over the files.',
  ],
  unsaved_changes: () => ['You have changes that aren’t committed yet.', 'Commit them (or discard them) first.'],
  project_busy: () => ['DAW Commit is busy with this project.', 'Try again in a moment.'],
  on_older_version: () => ['You’re on an older version.', 'Go back to the latest version first (History).'],
  changes_parked_here: () => ['There are parked changes on this version.', 'Bring them back or discard them first (Changes).'],
  forbidden: () => ['This window is out of date.', 'Close it and open it again.'],
}

// The engine answers its API only with its token (X-DCM-Token). The plug-in
// or `dcm serve --open` gives it to the page after '#' in the address, which
// is never sent to a server; the page keeps it for this tab only.
const TOKEN_KEY = 'dcm-token'
let token = ''

/** Takes the engine's token from the address (#t=...), keeps it for this
 * tab and takes it out of the address; else the one kept before. */
export function takeToken(loc: Location = window.location, store: Storage = window.sessionStorage,
  hist: History = window.history): string {
  const m = /(?:^#|&)t=([^&]+)/.exec(loc.hash)
  if (m) {
    token = decodeURIComponent(m[1])
    try {
      store.setItem(TOKEN_KEY, token)
    } catch { /* (storage off: it lasts until the page reloads) */ }
    hist.replaceState(hist.state, '', loc.pathname + loc.search)
  } else {
    try {
      token = store.getItem(TOKEN_KEY) || ''
    } catch {
      token = ''
    }
  }
  return token
}

export type Fetch = typeof fetch

let fetcher: Fetch = (...a) => fetch(...a)

/** For tests: answer requests another way. */
export function setFetch(f: Fetch): void {
  fetcher = f
}

async function call<T>(method: 'GET' | 'POST', path: string, params: Record<string, unknown> = {}): Promise<T> {
  let url = '/api/' + path
  const init: RequestInit = { method, headers: { 'X-DCM-Token': token } }
  if (method === 'GET') {
    const q = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== '' && v !== false) q.set(k, String(v))
    }
    const s = q.toString()
    if (s) url += '?' + s
  } else {
    init.headers = { 'X-DCM-Token': token, 'Content-Type': 'application/json' }
    init.body = JSON.stringify(params)
  }
  let res: Response
  try {
    res = await fetcher(url, init)
  } catch {
    throw new ApiError(0, { code: 'unreachable', message: "Can't reach DAW Commit: is `dcm serve` running?" })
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
  diff: (project: string, from = '', to = '') =>
    call<{ files: DiffFile[] }>('GET', 'diff', { project, from, to }).then(r => r.files),
  mergePreview: (project: string, branch: string) => call<MergePreview>('GET', 'merge/preview', { project, branch }),
  undoPreview: (project: string, ref: string) => call<UndoPreview>('GET', 'undo/preview', { project, ref }),
  show: (project: string, ref: string) => call<Shown>('GET', 'show', { project, ref }),
  fileHistory: (project: string, file: string) =>
    call<{ file: string; history: FileVersion[] }>('GET', 'file-history', { project, file }).then(r => r.history),
  check: (project: string) => call<ProjectCheck>('GET', 'check', { project }),

  commit: (project: string, message: string, details = '', paths: string[] = []) =>
    call<CommitResult>('POST', 'commit', { project, message, details, paths }),
  newBranch: (project: string, name: string, from = '') =>
    call<{ op: string; head: string; move?: Move }>('POST', 'branch', { project, op: 'new', name, from }),
  archiveBranch: (project: string, name: string) => call('POST', 'branch', { project, op: 'archive', name }),
  switchTo: (project: string, branch: string, force = false) => call<Move>('POST', 'switch', { project, branch, force }),
  liveAction: (project: string, action: string, body: Record<string, unknown>) =>
    call<HandOff>('POST', 'live-action', { project, action, ...body }),
  liveActionState: (project: string, seen = false) =>
    call<HandOff | null>('GET', 'live-action', { project, seen: seen ? 1 : '' }),
  stopLiveAction: (project: string) => call<{ stopped: boolean }>('POST', 'live-action/stop', { project }),
  /** On an older version: it becomes the latest, as a new version. */
  keep: (project: string, message: string) => call<CommitResult>('POST', 'keep', { project, message }),
  goto: (project: string, ref: string, force = false) => call<Move>('POST', 'goto', { project, ref, force }),
  merge: (project: string, branch: string, opts: { message?: string; strategy?: string; resolve?: Record<string, Choice>; force?: boolean } = {}) =>
    call<MergeResult>('POST', 'merge', { project, branch, ...opts }),
  undo: (project: string, ref: string, opts: { message?: string; resolve?: Record<string, Choice>; force?: boolean } = {}) =>
    call<UndoResult>('POST', 'undo', { project, ref, ...opts }),
  bringParked: (project: string, place: string) => call('POST', 'parked', { project, op: 'bring', place }),
  discardParked: (project: string, place: string) => call('POST', 'parked', { project, op: 'discard', place }),
  discard: (project: string, paths: string[] = [], force = false) =>
    call<{ discarded: Change[] }>('POST', 'discard', { project, paths, force }),
  /** Just the set: done when it answers. collect: a job copying in the background. */
  backup: (project: string, ref: string, collect: boolean) =>
    call<BackupResult | BackupJob>('POST', 'backup', { project, ref, collect }),
  backupSize: (project: string, ref: string) => call<BackupSize>('GET', 'backup/size', { project, ref }),
  backupJob: (project: string, seen = false) => call<BackupJob | null>('GET', 'backup/job', { project, seen }),
  stopBackup: (project: string) => call<{ stopped: boolean }>('POST', 'backup/stop', { project }),
  open: (project: string, path = '', absolute = '') => call('POST', 'open', { project, path, absolute }),
}
