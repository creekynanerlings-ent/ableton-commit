import { fireEvent, render, screen } from '@testing-library/svelte'
import { afterEach, describe, expect, it, vi } from 'vitest'
import BackupDialog from './BackupDialog.svelte'
import BackupProgress from './BackupProgress.svelte'
import BranchesView from './BranchesView.svelte'
import HistoryView from './HistoryView.svelte'
import { api } from './api'
import { app } from './state.svelte'
import type { Status, Version } from './types'

const v: Version = { id: 'abc1234567ff', time: '2026-12-21T10:00:00Z', author: 'yi', message: 'decreased bass', parents: ['p'] }

function setup(bytes = 3_744_000_000) {
  app.project = '/Music/Song Project'
  vi.spyOn(app, 'refresh').mockResolvedValue()
  vi.spyOn(api, 'backupSize').mockResolvedValue({ version: v.id, files: 1, samples: 94, bytes })
}

const job = (state: 'copying' | 'done' | 'stopped', done: number, result: any = null) => ({
  ref: 'idea', state, folder: '/Music/Song (2026-12-21, abc12345) Project', done, total: 3_744_000_000, samples: 94,
  message: state === 'stopped' ? 'Stopped: the half-made copy was removed.' : '', result })

afterEach(() => {
  vi.restoreAllMocks()
  app.backup = null
  app.status = null
  app.versions = []
  app.branches = []
})

describe('BackupDialog', () => {
  it('asks which kind, Just save picked; backs up the set in vc-backups', async () => {
    setup()
    const backup = vi.spyOn(api, 'backup').mockResolvedValue({
      kind: 'save', version: v.id, files: ['/Music/Song Project/vc-backups/Song (main, abc1234567, 2026-12-21).als'] })
    const open = vi.spyOn(api, 'open').mockResolvedValue({})
    const closed = vi.fn()
    render(BackupDialog, { ref: v.id, id: v.id, message: v.message, branch: 'main', onclose: closed })
    const kinds = screen.getAllByRole('radio')
    expect(kinds.map(k => k.getAttribute('aria-checked'))).toEqual(['true', 'false'])
    expect(screen.getByText('Just save the set')).toBeTruthy()
    expect(screen.getByText('Save and collect all')).toBeTruthy()
    await fireEvent.click(screen.getByRole('checkbox', { name: 'Open it in Live afterwards' }))
    expect(screen.getByText(/If Live asks to save it, choose/)).toBeTruthy()
    await fireEvent.click(screen.getByRole('button', { name: 'Back up' }))
    await vi.waitFor(() => expect(closed).toHaveBeenCalled())
    expect(backup).toHaveBeenCalledWith('/Music/Song Project', v.id, false)
    expect(open).toHaveBeenCalledWith('/Music/Song Project', 'vc-backups/Song (main, abc1234567, 2026-12-21).als')
  })

  it('says how much collecting copies, and warns when it is a lot', async () => {
    setup()
    render(BackupDialog, { ref: 'idea', id: v.id, message: v.message, branch: 'idea', onclose: () => {} })
    expect((await screen.findByText(/^Copies the project/)).textContent?.replace(/\s+/g, ' ')).toBe("Copies the project's 1 file and 94 samples from outside it · about 3.7 GB")
    expect(screen.queryByText(/a lot to copy/)).toBeNull()
    await fireEvent.click(screen.getByText('Save and collect all'))
    expect(screen.getByText(/a lot to copy/)).toBeTruthy()
  })

  it('starts collecting in the background and closes; the banner shows progress, then the set opens', async () => {
    setup()
    const set = '/Music/Song (2026-12-21, abc12345) Project/Song.als'
    const backup = vi.spyOn(api, 'backup').mockResolvedValue(job('copying', 0))
    let polls = 0
    vi.spyOn(api, 'backupJob').mockImplementation(async (_p, seen) =>
      seen ? null : ++polls < 3 ? job('copying', 1_200_000_000)
        : job('done', 3_744_000_000, { kind: 'collect', version: v.id, folder: '/Music/x', files: [set] }))
    const open = vi.spyOn(api, 'open').mockResolvedValue({})
    const toast = vi.spyOn(app, 'toast')
    const closed = vi.fn()
    render(BackupDialog, { ref: 'idea', id: v.id, message: v.message, branch: 'idea', onclose: closed })
    render(BackupProgress)
    await fireEvent.click(screen.getByText('Save and collect all'))
    expect(screen.getByText(/you can close this and keep working/)).toBeTruthy()
    await fireEvent.click(screen.getByRole('checkbox', { name: 'Open it in Live afterwards' }))
    await fireEvent.click(screen.getByRole('button', { name: 'Back up' }))
    await vi.waitFor(() => expect(closed).toHaveBeenCalled())
    expect(backup).toHaveBeenCalledWith('/Music/Song Project', 'idea', true)
    expect(await screen.findByText(/1.2 GB of 3.7 GB \(32%\)/, {}, { timeout: 2000 })).toBeTruthy()
    await vi.waitFor(() => expect(open).toHaveBeenCalledWith('/Music/Song Project', '', set), { timeout: 3000 })
    expect(toast).toHaveBeenCalledWith('ok', 'Saved with all its samples in:\n/Music/x')
    expect(screen.queryByRole('status')).toBeNull() // (the banner goes once it's done)
  })

  it('the banner is back after the window was closed, Stop stops it, and it says so once', async () => {
    setup()
    let stopped = false
    vi.spyOn(api, 'stopBackup').mockImplementation(async () => {
      stopped = true
      return { stopped: true }
    })
    let told = 0
    vi.spyOn(api, 'backupJob').mockImplementation(async (_p, seen) => {
      if (seen) told++
      return told ? null : stopped ? job('stopped', 5) : job('copying', 1_000_000_000)
    })
    const toast = vi.spyOn(app, 'toast')
    render(BackupProgress)
    void app.followBackup() // (what reading the project does when the page opens)
    expect(await screen.findByText(/Backing up/)).toBeTruthy()
    expect(screen.getByText('idea')).toBeTruthy()
    await fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    await vi.waitFor(() => expect(toast).toHaveBeenCalledWith('info', 'Stopped: the half-made copy was removed.'),
      { timeout: 3000 })
    await app.followBackup() // (later reads: nothing more to say)
    expect(toast.mock.calls.filter(c => c[0] === 'info')).toHaveLength(1)
    expect(screen.queryByText(/Backing up/)).toBeNull()
  })
})

describe('where Back up is', () => {
  it('replaces Open as a copy in History', async () => {
    setup()
    app.status = { project: 'Song', branch: 'main', version: v.id, on_older_version: false, changes: [] } as Status
    app.versions = [v]
    vi.spyOn(api, 'diff').mockResolvedValue([])
    render(HistoryView)
    await fireEvent.click(screen.getByText('decreased bass'))
    expect(await screen.findByRole('button', { name: 'Back up this version…' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Open as a copy' })).toBeNull()
  })

  it('is on every branch, the current one too, even on an older version', () => {
    app.status = { project: 'Song', branch: 'main', version: v.id, on_older_version: true, changes: [] } as Status
    app.branches = [
      { key: 'main', name: 'main', head: 'b1', current: true },
      { key: 'idea', name: 'idea', head: 'c1', current: false },
    ]
    render(BranchesView)
    const buttons = screen.getAllByRole('button', { name: 'Back up…' }) as HTMLButtonElement[]
    expect(buttons).toHaveLength(2)
    expect(buttons.every(b => !b.disabled)).toBe(true)
  })
})
