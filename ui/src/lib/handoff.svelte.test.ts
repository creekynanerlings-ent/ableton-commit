import { render, screen } from '@testing-library/svelte'
import { afterEach, describe, expect, it } from 'vitest'
import LiveHandOff from './LiveHandOff.svelte'
import SaveAdvice from './SaveAdvice.svelte'
import { app, saveAdvice } from './state.svelte'

const marked = () => document.querySelector('.btn.pick')?.textContent

describe('which button to choose when Live asks to save', () => {
  it('is Save for anything that keeps work, Don’t Save for a discard', () => {
    for (const a of ['merge', 'undo', 'switch', 'goto', 'parked']) expect(saveAdvice(a).pick).toBe('save')
    expect(saveAdvice('discard').pick).toBe('dont')
  })

  it('marks that button in a copy of Live’s prompt, naming the set', () => {
    render(SaveAdvice, { action: 'merge', set: 'EEYORE_Mix' })
    expect(marked()).toBe('Save')
    expect(screen.getByText(/Save changes to “EEYORE_Mix” before closing\?/)).toBeTruthy()
    expect(screen.getByText(/combined with the merge/)).toBeTruthy()
  })

  it('marks Don’t Save for a discard', () => {
    render(SaveAdvice, { action: 'discard', set: 'Song' })
    expect(marked()).toBe('Don’t Save')
  })
})

describe('LiveHandOff', () => {
  afterEach(() => {
    app.asking = null
    app.handoff = null
  })

  it('says what to choose before Continue', () => {
    app.asking = { what: 'Undo', set: 'Song', action: 'undo', answer: () => {} }
    render(LiveHandOff)
    expect(marked()).toBe('Save')
    expect(screen.getByRole('button', { name: 'Continue' })).toBeTruthy()
  })

  it('keeps saying it while Live has its prompt up', () => {
    app.handoff = { action: 'merge', state: 'closing', set: 'Song.als', message: '', ok: false, result: null }
    render(LiveHandOff)
    expect(screen.getByText(/If Live asks/)).toBeTruthy()
    expect(screen.getByText(/“Song”/)).toBeTruthy()
    expect(marked()).toBe('Save')
  })

  it('stops saying it once Live let go of the set', () => {
    app.handoff = { action: 'merge', state: 'working', set: 'Song.als', message: '', ok: false, result: null }
    render(LiveHandOff)
    expect(document.querySelector('.advice')).toBeNull()
  })
})
