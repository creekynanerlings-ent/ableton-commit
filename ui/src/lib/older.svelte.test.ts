import { render, screen } from '@testing-library/svelte'
import { afterEach, describe, expect, it } from 'vitest'
import BranchesView from './BranchesView.svelte'
import OlderVersionNotice from './OlderVersionNotice.svelte'
import { app } from './state.svelte'
import type { Status } from './types'

function on(older: boolean) {
  app.status = { project: 'Song', branch: 'main', version: 'aaaaaaaaaa', on_older_version: older, changes: [] } as Status
  app.branches = [
    { key: 'main', name: 'main', head: 'bbbbbbbbbb', current: true },
    { key: 'idea', name: 'idea', head: 'cccccccccc', current: false },
  ]
}

describe('on an older version', () => {
  afterEach(() => {
    app.status = null
    app.branches = []
  })

  it('says why merging waits, and offers both ways on', () => {
    on(true)
    render(OlderVersionNotice)
    expect(screen.getByText(/You're on an older version of main/)).toBeTruthy()
    expect(screen.getByText(/merging.*need the latest version/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Back to latest' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Start a branch from here' })).toBeTruthy()
  })

  it('greys out Merge and Switch, saying why', () => {
    on(true)
    render(BranchesView)
    const merge = screen.getByRole('button', { name: 'Merge into main' }) as HTMLButtonElement
    expect(merge.disabled).toBe(true)
    expect(merge.title).toMatch(/older version/)
    expect((screen.getByRole('button', { name: 'Switch' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('leaves them on at the latest version', () => {
    on(false)
    render(BranchesView)
    expect((screen.getByRole('button', { name: 'Merge into main' }) as HTMLButtonElement).disabled).toBe(false)
  })
})
