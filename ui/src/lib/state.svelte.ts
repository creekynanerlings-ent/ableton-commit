// The app's state: the project shown, its status, history and branches, and
// what Live has open. Views read it; actions refresh what they changed.

import { api, ApiError } from './api'
import { bridge } from './bridge'
import type { BackupJob, BackupResult, Branch, HandOff, Live, Move, Project, Status, Version } from './types'

/** What a file-rewriting action asks the engine when Live has the set open. */
export interface Handover {
  action: 'switch' | 'goto' | 'merge' | 'undo' | 'parked' | 'discard' | 'branch'
  body: Record<string, unknown>
}

export interface Asking {
  what: string
  set: string
  action: Handover['action']
  answer: (yes: boolean) => void
}

/** Which button to choose when Live asks to save the set it closes for a
 * hand-off, and why, said for people. Live asks even when nothing was
 * edited (it re-saves its own data); either way the answer is the same. */
export function saveAdvice(action: Handover['action'] | string): { pick: 'save' | 'dont'; why: string } {
  switch (action) {
    case 'discard':
      return { pick: 'dont', why: 'You’re throwing those changes away, so there’s nothing to keep.' }
    case 'merge':
      return { pick: 'save', why: 'Anything you changed since your last save is combined with the merge. Nothing is lost.' }
    case 'undo':
      return { pick: 'save', why: 'Anything you changed since your last save stays, next to what’s taken back. Nothing is lost.' }
    case 'switch':
    case 'goto':
      return { pick: 'save', why: 'Anything you changed since your last save is kept here and comes back when you return. Nothing is lost.' }
    default:
      return { pick: 'save', why: 'Anything you changed since your last save is kept. Nothing is lost.' }
  }
}

export interface Toast {
  id: number
  kind: 'ok' | 'error' | 'info'
  text: string
  hint?: string
}

const STORE_KEY = 'dcm.project'

function remembered(): string {
  try {
    return localStorage.getItem(STORE_KEY) || ''
  } catch {
    return ''
  }
}

function remember(path: string): void {
  try {
    localStorage.setItem(STORE_KEY, path)
  } catch {
    /* (a private window: the first project then) */
  }
}

export class AppState {
  projects = $state<Project[]>([])
  project = $state('') // its folder
  status = $state<Status | null>(null)
  versions = $state<Version[]>([]) // this branch's history, newest first
  allVersions = $state<Version[]>([]) // every branch's, for the tree in History
  branches = $state<Branch[]>([])
  live = $state<Live>({ running: false })
  loading = $state(false)
  working = $state('') // what an action is doing ("" when idle)
  error = $state<ApiError | null>(null) // reaching the server, or the project
  reviving = $state(false) // the plugin is starting its engine again
  now = $state(new Date()) // (times like "5 min ago" are counted from this)
  handoff = $state<HandOff | null>(null) // Live closing and reopening the set for an action
  asking = $state<Asking | null>(null) // a question for the person (LiveHandOff.svelte)
  backup = $state<BackupJob | null>(null) // a collect-all copy running in the engine
  toasts = $state<Toast[]>([])
  private nextToast = 1
  private openWhenBackedUp = new Set<string>() // projects whose copy opens in Live when done
  private followingBackup = false

  current = $derived(this.projects.find(p => p.path === this.project))
  branch = $derived(this.status?.branch ?? '')

  async start(): Promise<void> {
    await this.loadProjects()
    // The project whose set is open in Live comes first; else the last one.
    const open = await api.current().catch(() => '')
    const want = open || remembered()
    const pick = this.projects.find(p => p.path === want && !p.missing) ?? this.projects.find(p => !p.missing)
    if (pick) await this.open(pick.path)
  }

  async loadProjects(): Promise<void> {
    try {
      this.projects = await api.projects()
      this.error = null
    } catch (e) {
      this.error = e as ApiError
    }
  }

  async open(path: string): Promise<void> {
    this.project = path
    remember(path)
    this.status = null
    this.versions = []
    this.allVersions = []
    this.branches = []
    this.backup = null
    await this.refresh()
    if (bridge.present) await this.followHandOff() // (how an action that reopened the set went)
  }

  /** Reads the project again: status, history, branches, Live. */
  async refresh(): Promise<void> {
    if (!this.project) return
    const p = this.project
    this.loading = true
    try {
      const [status, versions, all, branches, live] = await Promise.all([
        api.status(p), api.log(p, { n: 200 }), api.log(p, { n: 300, all: true }).catch(() => [] as Version[]),
        api.branches(p), api.live(p).catch(() => ({ running: false })),
      ])
      if (p !== this.project) return // (another was opened meanwhile)
      this.status = status
      this.versions = versions
      this.allVersions = all
      this.branches = branches
      this.live = live
      this.error = null
    } catch (e) {
      this.failed(e)
    } finally {
      this.loading = false
    }
    void this.followBackup() // (one started before the window closed: its progress, or how it went)
  }

  /** Starts copying a version with all its samples, in the engine: it goes
   * on when the dialog (or the plugin's window) closes; the banner follows. */
  async startBackup(ref: string, openAfter: boolean): Promise<void> {
    const p = this.project
    this.backup = (await api.backup(p, ref, true)) as BackupJob
    if (openAfter) this.openWhenBackedUp.add(p)
    else this.openWhenBackedUp.delete(p)
    void this.followBackup()
  }

  async stopBackup(): Promise<void> {
    await api.stopBackup(this.project).catch(() => {})
  }

  /** Follows the project's backup until it ends, then says how it went, once
   * (also after the page was closed and opened again). */
  async followBackup(): Promise<void> {
    if (this.followingBackup || !this.project) return
    this.followingBackup = true
    const p = this.project
    try {
      for (;;) {
        const j = await api.backupJob(p).catch(() => undefined)
        if (p !== this.project) return
        if (j === undefined) return // (the engine didn't answer: the next poll asks again)
        this.backup = j
        if (!j || j.state !== 'copying') break
        await new Promise(r => setTimeout(r, 500))
      }
      const j = this.backup
      this.backup = null
      if (!j) return
      await api.backupJob(p, true).catch(() => null)
      if (j.state === 'done' && j.result) {
        this.toast('ok', AppState.backupNote(j.result))
        if (this.openWhenBackedUp.delete(p)) await this.openBackup(j.result)
      } else {
        this.openWhenBackedUp.delete(p)
        this.toast(j.state === 'stopped' ? 'info' : 'error', j.message || 'The backup didn’t work')
      }
    } finally {
      this.followingBackup = false
    }
  }

  /** Opens a backup's set in Live. */
  async openBackup(r: BackupResult): Promise<void> {
    const f = r.files[0]
    if (!f) return
    if (r.kind === 'collect') return void (await api.open(this.project, '', f).catch(() => {}))
    const root = this.project.replace(/[\\/]+$/, '')
    await api.open(this.project, f.slice(root.length + 1).replace(/\\/g, '/')).catch(() => {})
  }

  static backupNote(r: BackupResult): string {
    if (r.kind === 'collect') return `Saved with all its samples in:\n${r.folder}`
    return `Saved in vc-backups:\n${r.files.map(f => f.split(/[\\/]/).pop()).join('\n')}`
  }

  /** Only the status and Live (and a hand-off or backup in progress): what
   * changes while you work. */
  async poll(): Promise<void> {
    if (!this.project || this.working) return
    if (this.handoff || bridge.present) await this.followHandOff()
    void this.followBackup()
    try {
      const [status, live] = await Promise.all([api.status(this.project), api.live(this.project)])
      this.status = status
      this.live = live
      this.error = null
    } catch (e) {
      this.failed(e)
    }
  }

  /** Keeps a failure to show. When the engine can't be reached and the page
   * runs in the plugin, the plugin starts it again (it stops after being
   * idle) and, once it answers, the project is read again. */
  private failed(e: unknown): void {
    const err = e as ApiError
    this.error = err
    if (err.code !== 'unreachable' || this.reviving || !bridge.present) return
    this.reviving = true
    void (async () => {
      try {
        if (!(await bridge.startEngine())) return
        for (let i = 0; i < 60; i++) {
          await new Promise(r => setTimeout(r, 500))
          if (await api.projects().then(() => true, () => false)) {
            this.error = null
            break
          }
        }
      } finally {
        this.reviving = false
      }
      if (!this.error) await this.refresh()
    })()
  }

  /** Runs an action, says how it went, and reads the project again. In the
   * plug-in, an action Live's open set blocks can be handed over: Live closes
   * the set, the engine does it, and Live opens the set again. */
  async act<T>(what: string, fn: () => Promise<T>, done?: (r: T) => string, handover?: Handover): Promise<T | undefined> {
    this.working = what
    try {
      const r = await fn()
      if (done) this.toast('ok', done(r))
      return r
    } catch (e) {
      const err = e as ApiError
      if (err.code === 'set_open_in_live' && handover && bridge.present) {
        await this.handOver(what, err.set || this.liveBlocks, handover)
        return undefined
      }
      if (err.code !== 'merge_conflict') this.toast('error', err.message, err.hint)
      throw err
    } finally {
      this.working = ''
      await this.refresh()
    }
  }

  /** Asks, then has the engine take the action through Live (livehandoff). */
  async handOver(what: string, set: string, h: Handover): Promise<void> {
    const name = set && set !== '?' ? set.replace(/\.als$/i, '') : 'the set'
    const yes = await new Promise<boolean>(answer => (this.asking = { what, set: name, action: h.action, answer }))
    this.asking = null
    if (!yes) return
    try {
      this.handoff = await api.liveAction(this.project, h.action, h.body)
    } catch (e) {
      const err = e as ApiError
      this.toast('error', err.message, err.hint)
    }
  }

  /** Stops a hand-off still waiting for Live (Cancel in Live's save prompt). */
  async stopHandOff(): Promise<void> {
    await api.stopLiveAction(this.project).catch(() => {})
    // (the engine notices within half a second)
    for (let i = 0; i < 10 && this.handoff; i++) {
      await new Promise(r => setTimeout(r, 300))
      await this.followHandOff()
    }
  }

  /** Follows the project's hand-off; says how it went, once. */
  async followHandOff(): Promise<void> {
    if (!this.project) return
    const h = await api.liveActionState(this.project).catch(() => null)
    if (h && (h.state === 'closing' || h.state === 'working' || h.state === 'reopening')) {
      this.handoff = h
      return
    }
    this.handoff = null
    if (!h) return
    await api.liveActionState(this.project, true).catch(() => null)
    if (h.state === 'done') this.toast('ok', AppState.handOffNote(h))
    else if (h.state === 'cancelled') this.toast('info', h.message)
    else this.toast('error', h.message || 'That didn’t work')
    if (h.state === 'done' && h.message) this.toast('info', h.message)
    await this.refresh()
  }

  static handOffNote(h: HandOff): string {
    const r = h.result?.result
    if ((h.action === 'switch' || h.action === 'goto') && r) return AppState.moveNote(r as Move)
    if (h.action === 'merge') return r?.action === 'up-to-date' ? 'Nothing new to merge' : 'Merged'
    if (h.action === 'undo') return 'Took that version back'
    if (h.action === 'discard') return 'Discarded'
    if (h.action === 'parked') return 'Done with the parked changes'
    return 'Done'
  }

  toast(kind: Toast['kind'], text: string, hint = ''): void {
    const id = this.nextToast++
    this.toasts = [...this.toasts, { id, kind, text, hint }]
    setTimeout(() => this.dismiss(id), kind === 'error' ? 9000 : 4500)
  }

  dismiss(id: number): void {
    this.toasts = this.toasts.filter(t => t.id !== id)
  }

  /** What a switch or goto did with changes not committed, said plainly. */
  static moveNote(m: Move): string {
    const parts = [`On ${m.branch}${m.older ? ' (an older version)' : ''}`]
    if (m.parked) parts.push(`your changes (${m.parked.files} file${m.parked.files === 1 ? '' : 's'}) are parked until you come back`)
    if (m.restored) parts.push(`the changes parked here are back${m.restored.merged ? ', merged with what came since' : ''}`)
    if (m.waiting) parts.push('changes parked here need a decision: see Parked')
    return parts.join(' · ')
  }

  /** Live has a set of this project open: the name, "?" or "". */
  get liveBlocks(): string {
    return this.live.open_set || ''
  }
}

export const app = new AppState()
