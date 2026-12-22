// The R3V ports at work in the page: Make this the latest (keep), what a
// version changed with moves (show), a file's history (log --file), the
// project check, and the Live that saved a set.
import { fireEvent, render, screen, within } from '@testing-library/svelte'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ChangeList from './ChangeList.svelte'
import HistoryView from './HistoryView.svelte'
import MergeDialog from './MergeDialog.svelte'
import OlderVersionNotice from './OlderVersionNotice.svelte'
import ProjectCheck from './ProjectCheck.svelte'
import { api } from './api'
import { app } from './state.svelte'
import type { FileVersion, Status, Version } from './types'

const ver = (id: string, message: string, parents: string[] = []): Version =>
  ({ id, time: '2026-12-21T10:00:00Z', author: 'yi', message, parents })
const v1 = ver('a1a1a1a1a1a1', 'first mix'), v2 = ver('b2b2b2b2b2b2', 'louder bass', [v1.id])

afterEach(() => {
  vi.restoreAllMocks()
  app.status = null
  app.versions = []
  app.allVersions = []
})

describe('Make this the latest', () => {
  it('asks for a description, then saves this version on top of the latest', async () => {
    app.project = '/Music/Song Project'
    app.status = { project: 'Song', branch: 'main', version: v1.id, on_older_version: true, changes: [] } as Status
    app.versions = [v2, v1]
    vi.spyOn(app, 'refresh').mockResolvedValue()
    const keep = vi.spyOn(api, 'keep').mockResolvedValue({ action: 'local', saved: ver('c3c3c3c3c3c3', 'x'), from: v1.id, to: 'c3' })
    const toast = vi.spyOn(app, 'toast')
    render(OlderVersionNotice)
    await fireEvent.click(screen.getByRole('button', { name: 'Make this the latest' }))
    const box = screen.getByRole('textbox', { name: 'Describe the new version' }) as HTMLInputElement
    expect(box.value).toBe('Back to a1a1a1a1 · first mix')
    expect(screen.getByText(/The newer versions stay/)).toBeTruthy()
    await fireEvent.click(screen.getByRole('button', { name: 'Save as latest' }))
    expect(keep).toHaveBeenCalledWith('/Music/Song Project', 'Back to a1a1a1a1 · first mix')
    await vi.waitFor(() => expect(toast).toHaveBeenCalledWith('ok', expect.stringMatching(/is the latest again/)))
    expect(screen.queryByRole('textbox', { name: 'Describe the new version' })).toBeNull()
  })
})

describe('History', () => {
  it('lists what a version changed with moves paired, and a file’s history', async () => {
    app.project = '/Music/Song Project'
    app.status = { project: 'Song', branch: 'main', version: v2.id, on_older_version: false, changes: [] } as Status
    app.versions = [v2, v1]
    vi.spyOn(api, 'show').mockResolvedValue({ version: v2, changes: [
      { path: 'Stems/kick.wav', status: 'renamed', from: 'Samples/kick.wav' },
      { path: 'Song.als', status: 'modified' },
    ] })
    vi.spyOn(api, 'diff').mockResolvedValue([
      { path: 'Song.als', status: 'modified', kind: 'set', set_changes: ['~ track BASS: volume -10 dB -> -16 dB'] },
    ])
    const hist: FileVersion[] = [
      { version: v2, status: 'modified', path: 'Song.als' },
      { version: v1, status: 'added', path: 'Song.als' },
    ]
    const fh = vi.spyOn(api, 'fileHistory').mockResolvedValue(hist)
    render(HistoryView)
    await fireEvent.click(screen.getByText('louder bass'))
    expect(await screen.findByText('Stems/kick.wav')).toBeTruthy()
    expect(screen.getByText('moved')).toBeTruthy()
    expect(screen.getByText('Samples/kick.wav →')).toBeTruthy()
    expect(screen.getByText(/volume -10 dB -> -16 dB/)).toBeTruthy() // (the set's details, from the diff)
    const buttons = screen.getAllByRole('button', { name: 'History of this file' })
    await fireEvent.click(buttons[1])
    expect(fh).toHaveBeenCalledWith('/Music/Song Project', 'Song.als')
    const list = await screen.findByLabelText('History of Song.als')
    expect(await within(list).findByText('first mix')).toBeTruthy()
    expect(within(list).getByText('added')).toBeTruthy()
    await fireEvent.click(within(list).getByText('first mix')) // picks that version
    await vi.waitFor(() => expect(screen.getByRole('heading', { name: 'first mix' })).toBeTruthy())
  })
})

describe('Changes', () => {
  it('says which Live saved a set, and offers its history', async () => {
    app.project = '/Music/Song Project'
    vi.spyOn(api, 'fileHistory').mockResolvedValue([{ version: v1, status: 'added', path: 'Song.als' }])
    render(ChangeList, { changes: [
      { path: 'Song.als', status: 'modified', live: 'Ableton Live 12.4.17' },
      { path: 'new.wav', status: 'added' },
    ] })
    expect(screen.getByText('· saved with Live 12.4.17')).toBeTruthy()
    const hist = screen.getAllByRole('button', { name: 'History' })
    expect(hist).toHaveLength(1) // (a new file has none)
    await fireEvent.click(hist[0])
    expect(await screen.findByText('first mix')).toBeTruthy()
  })
})

describe('Project check', () => {
  it('shows the sets, their Live and plugins, and missing samples first', async () => {
    app.project = '/Music/Song Project'
    vi.spyOn(api, 'check').mockResolvedValue({
      files: 120, bytes: 3_700_000_000, ignored: 3, ignored_bytes: 4000,
      sets: [{ path: 'Song.als', version: '12.4.17', creator: 'Ableton Live 12.4.17', error: '',
        plugins: [{ name: 'Vital', format: 'VST3' }, { name: 'Duck', format: 'VST3' }] }],
      samples: { in_project: 80, pack_refs: 3, packs: ['Core Library'], missing: ['/Music/old/snare.wav'],
        external: [{ path: '/Music/Shared/pad.wav', size: 2_000_000 }] },
    })
    const closed = vi.fn()
    render(ProjectCheck, { onclose: closed })
    expect(await screen.findByText('1 sample missing')).toBeTruthy()
    expect(screen.getByText('snare.wav')).toBeTruthy()
    expect(screen.getByText(/saved with Live 12.4.17/)).toBeTruthy()
    expect(screen.getByText('Vital')).toBeTruthy()
    expect(screen.getByText('Duck')).toBeTruthy()
    expect(screen.getByText(/from 1 Live pack: Core Library/)).toBeTruthy()
    await fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(closed).toHaveBeenCalled()
  })
})

describe('Found testing in Live', () => {
  it('leaves out sample rows with nothing in them', async () => {
    app.project = '/Music/Song Project'
    vi.spyOn(api, 'check').mockResolvedValue({
      files: 3, bytes: 729_000, ignored: 0, ignored_bytes: 0, sets: [],
      samples: { in_project: 1, pack_refs: 0, packs: [], missing: [], external: [] },
    })
    render(ProjectCheck, { onclose: () => {} })
    expect(await screen.findByText(/in the project folder/)).toBeTruthy()
    expect(screen.queryByText(/outside it/)).toBeNull()
    expect(screen.queryByText(/Live pack/)).toBeNull()
  })

  it('offers only Close when the branch has nothing to merge', async () => {
    app.project = '/Music/Song Project'
    vi.spyOn(api, 'mergePreview').mockResolvedValue({ action: 'up-to-date', versions: [], changes: [], conflicts: [] } as never)
    render(MergeDialog, { branch: 'faster idea', onclose: () => {} })
    expect(await screen.findByText(/has nothing you don't have/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Close' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Merge' })).toBeNull()
  })
})
