<script lang="ts">
  // On an older version of a branch: saving a version, merging, switching and
  // undoing need the branch's latest version (a new version goes on top of
  // it), so say so where those buttons are, with the ways on: back to the
  // latest, this version as the latest again (a new version on top, nothing
  // lost), or a new branch that starts here.
  import { api } from './api'
  import { short, title } from './format'
  import { app } from './state.svelte'

  let { what = 'Saving a version, merging, switching branches and undo' }: { what?: string } = $props()

  let name = $state('')
  let keeping = $state(false) // the description box for Make this the latest
  let keepMessage = $state('')
  let here = $derived(app.allVersions.find(v => v.id === app.status?.version) ?? app.versions.find(v => v.id === app.status?.version))

  function back() {
    app.act('Going back', () => api.goto(app.project, 'latest'), () => 'Back on the latest version',
      { action: 'goto', body: { ref: 'latest' } })
  }

  function askKeep() {
    keepMessage = `Back to ${short(app.status?.version ?? '')}${here ? ' · ' + title(here.message) : ''}`
    keeping = true
  }

  async function keep(e: Event) {
    e.preventDefault()
    const m = keepMessage.trim()
    if (!m) return
    // (it saves the files as they are: Live can keep the song open)
    const r = await app.act('Making it the latest', () => api.keep(app.project, m),
      r => r.saved ? `Saved ${short(r.saved.id)}: this version is the latest again, and the newer ones are still in History`
        : 'It is the same as the latest version: you are on the latest')
    if (r) keeping = false
  }

  async function branchHere(e: Event) {
    e.preventDefault()
    const n = name.trim()
    if (!n) return
    await app.act('Starting a branch', () => api.newBranch(app.project, n),
      () => `You're on ${n} now, starting from this version: you can save and merge here`)
    name = ''
  }
</script>

<div class="older" role="status">
  <p class="lead">
    <b>You're on an older version of {app.branch}</b>
    ({short(app.status?.version ?? '')}{#if here}{' · '}{title(here.message)}{/if}).
  </p>
  <p class="why">
    {what} need the latest version, because a new version goes on top of it. Look and listen here, then:
  </p>
  <div class="ways">
    <button class="primary" onclick={back} disabled={!!app.working}>Back to latest</button>
    <button onclick={askKeep} disabled={!!app.working || keeping}
      title="Save this version (with any changes) as a new version on top of the latest. Nothing is lost.">Make this the latest</button>
    <span class="or">or</span>
    <form onsubmit={branchHere}>
      <input placeholder="New branch name" bind:value={name} aria-label="Branch to start from this version" />
      <button type="submit" disabled={!name.trim() || !!app.working}>Start a branch from here</button>
    </form>
  </div>
  {#if keeping}
    <form class="keep" onsubmit={keep}>
      <p class="why">
        Saves this version, with anything you changed, as a new version on top of the latest. The newer versions stay
        in History.
      </p>
      <div class="row">
        <input bind:value={keepMessage} aria-label="Describe the new version" />
        <button type="button" onclick={() => (keeping = false)}>Cancel</button>
        <button type="submit" class="primary" disabled={!keepMessage.trim() || !!app.working}>Save as latest</button>
      </div>
    </form>
  {/if}
</div>

<style>
  .older {
    background: var(--warn-bg);
    border: 1px solid var(--warn-line);
    border-radius: var(--r);
    padding: 10px 12px;
  }

  p {
    margin: 0 0 6px;
  }

  .lead b {
    color: var(--warn);
  }

  .why {
    font-size: var(--fs-sm);
    color: var(--muted);
    margin-bottom: 8px;
  }

  .ways {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }

  .or {
    color: var(--muted);
    font-size: var(--fs-sm);
  }

  form {
    display: flex;
    gap: 6px;
    flex: 1;
    min-width: 260px;
  }

  input {
    flex: 1;
    min-width: 0;
  }

  form.keep {
    display: block;
    margin-top: 10px;
  }

  .keep .row {
    display: flex;
    gap: 6px;
  }
</style>
