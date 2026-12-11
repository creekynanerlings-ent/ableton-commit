import { fireEvent, render, screen } from '@testing-library/svelte'
import { describe, expect, it, vi } from 'vitest'
import ChangeList from './ChangeList.svelte'
import CommitBox from './CommitBox.svelte'
import SetChanges from './SetChanges.svelte'

describe('ChangeList', () => {
  const changes = [
    { path: 'Song.als', status: 'modified' as const, weight: 'arrangement' as const,
      set_changes: ['~ AudioTrack "Drums" (id 8)', '    + device Reverb'] },
    { path: 'Samples/new.wav', status: 'added' as const },
    { path: 'b.wav', status: 'renamed' as const, from: 'a.wav' },
  ]

  it('lists files with their kind of change, and unfolds a set', async () => {
    render(ChangeList, { changes })
    expect(screen.getByText('Song.als')).toBeTruthy()
    expect(screen.getByText('arrangement')).toBeTruthy()
    expect(screen.getByText('a.wav →', { exact: false })).toBeTruthy()
    expect(screen.queryByText('+ device Reverb')).toBeNull()
    await fireEvent.click(screen.getByText('Song.als'))
    expect(screen.getByText('+ device Reverb')).toBeTruthy()
  })

  it('offers to discard each change', async () => {
    const ondiscard = vi.fn()
    render(ChangeList, { changes, ondiscard })
    await fireEvent.click(screen.getAllByText('Discard')[1])
    expect(ondiscard).toHaveBeenCalledWith(changes[1])
  })
})

describe('CommitBox', () => {
  it('commits a title and details, then clears them', async () => {
    const oncommit = vi.fn(async () => {})
    render(CommitBox, { oncommit })
    const button = screen.getByRole('button', { name: 'Commit' }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    await fireEvent.input(screen.getByLabelText('What changed'), { target: { value: ' New groove ' } })
    await fireEvent.input(screen.getByLabelText('Details'), { target: { value: 'Swing 58%' } })
    expect(button.disabled).toBe(false)
    await fireEvent.click(button)
    expect(oncommit).toHaveBeenCalledWith('New groove', 'Swing 58%')
    expect((screen.getByLabelText('What changed') as HTMLInputElement).value).toBe('')
  })

  it('keeps the text when the commit fails', async () => {
    const oncommit = vi.fn(async () => { throw new Error('busy') })
    render(CommitBox, { oncommit, compact: true })
    expect(screen.queryByLabelText('Details')).toBeNull()
    await fireEvent.input(screen.getByLabelText('What changed'), { target: { value: 'x' } })
    await fireEvent.click(screen.getByRole('button', { name: 'Commit' }))
    expect((screen.getByLabelText('What changed') as HTMLInputElement).value).toBe('x')
  })

  it('does nothing while disabled', async () => {
    const oncommit = vi.fn(async () => {})
    render(CommitBox, { oncommit, disabled: true })
    expect((screen.getByLabelText('What changed') as HTMLInputElement).disabled).toBe(true)
  })
})

describe('SetChanges', () => {
  it('nests a track\'s changes under it', () => {
    const { container } = render(SetChanges, { lines: ['+ MidiTrack "Bass" (id 3)', '    devices: (none)'] })
    expect(container.querySelector('li > span.add')?.textContent).toBe('MidiTrack "Bass" (id 3)')
    expect(container.querySelector('ul ul li')?.textContent).toBe('devices: (none)')
  })
})
