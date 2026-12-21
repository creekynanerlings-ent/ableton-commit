import { fireEvent, render, screen } from '@testing-library/svelte'
import { describe, expect, it } from 'vitest'
import ConflictPicker from './ConflictPicker.svelte'
import type { Choice, Conflict } from './types'

const conflicts: Conflict[] = [
  { key: 'Song.als#track:14/DeviceChain/Mixer/Volume/Manual', file: 'Song.als', unit: 'AudioTrack "BASS"',
    description: 'both changed Mixer › Volume', can_keep_both: false, setting: 'Mixer › Volume',
    ours_value: '-16.3 dB', theirs_value: '-6.0 dB' },
  { key: 'Song.als#track:14/DeviceChain/Devices/Eq8#3/Gain', file: 'Song.als', unit: 'AudioTrack "BASS"',
    description: 'both changed EQ Eight › Gain', can_keep_both: false, setting: 'EQ Eight › Gain',
    ours_value: '-4', theirs_value: '2' },
  { key: 'Song.als#track:20', file: 'Song.als', unit: 'AudioTrack "VOX"',
    description: 'deleted in ours, modified in theirs', can_keep_both: true },
]

function setup() {
  const choices: Record<string, Choice> = $state(Object.fromEntries(conflicts.map(c => [c.key, 'ours' as Choice])))
  const r = render(ConflictPicker, { conflicts, choices, ours: 'main', theirs: 'faster idea' })
  return { choices, ...r }
}

describe('ConflictPicker', () => {
  it('groups settings by track, naming each branch with its value', () => {
    setup()
    expect(screen.getAllByText('AudioTrack "BASS"')).toHaveLength(1)
    expect(screen.getByText('Mixer › Volume')).toBeTruthy()
    expect(screen.getByText('-16.3 dB')).toBeTruthy()
    expect(screen.getByText('-6.0 dB')).toBeTruthy()
    const vol = screen.getByRole('radiogroup', { name: 'AudioTrack "BASS": Mixer › Volume' })
    expect(vol.textContent).toContain('main')
    expect(vol.textContent).toContain('faster idea')
    // Keep both only for a whole track.
    expect(screen.getAllByText('Keep both')).toHaveLength(1)
  })

  it('picks one setting, or everything from one branch', async () => {
    setup()
    const vol = screen.getByRole('radiogroup', { name: 'AudioTrack "BASS": Mixer › Volume' })
    const theirs = [...vol.querySelectorAll('button')].find(b => b.textContent?.includes('faster idea'))!
    await fireEvent.click(theirs)
    expect(theirs.getAttribute('aria-checked')).toBe('true')
    const eq = screen.getByRole('radiogroup', { name: 'AudioTrack "BASS": EQ Eight › Gain' })
    expect(eq.querySelector('[aria-checked="true"]')?.textContent).toContain('main')

    await fireEvent.click(screen.getByRole('button', { name: 'faster idea' }))
    for (const g of screen.getAllByRole('radiogroup'))
      expect(g.querySelector('[aria-checked="true"]')?.textContent).toContain('faster idea')
  })
})

describe('UndoDialog', () => {
  it('shows what goes back and sends the choices for settings changed later', async () => {
    const { default: UndoDialog } = await import('./UndoDialog.svelte')
    const { app } = await import('./state.svelte')
    const { api } = await import('./api')
    app.project = '/Song'
    const preview = {
      action: 'undo', version: { id: 'abc1234567', time: '', author: 'yi', message: 'quieter', parents: ['p'] },
      changes: [{ path: 'Song.als', status: 'modified' as const }], message: 'Undo "quieter"',
      conflicts: [conflicts[0]],
    }
    const { vi } = await import('vitest')
    vi.spyOn(api, 'undoPreview').mockResolvedValue(preview)
    const undo = vi.spyOn(api, 'undo').mockResolvedValue({ action: 'undone', undone: 'abc1234567',
      saved: preview.version, merged: [], relinked: [] })
    vi.spyOn(app, 'refresh').mockResolvedValue()
    render(UndoDialog, { version: preview.version, onclose: () => {} })
    expect(await screen.findByText('Changed again later')).toBeTruthy()
    expect(screen.getAllByText('Song.als').length).toBeGreaterThan(0)
    const vol = screen.getByRole('radiogroup', { name: 'AudioTrack "BASS": Mixer › Volume' })
    await fireEvent.click([...vol.querySelectorAll('button')].find(b => b.textContent?.includes('Take back'))!)
    await fireEvent.click(screen.getByRole('button', { name: 'Undo it' }))
    expect(undo).toHaveBeenCalledWith('/Song', 'abc1234567',
      { message: 'Undo "quieter"', resolve: { [conflicts[0].key]: 'theirs' } })
  })
})
