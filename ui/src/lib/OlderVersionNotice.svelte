<script lang="ts">
  // On an older version of a branch: saving a version, merging, switching and
  // undoing need the branch's latest version (a new version goes on top of
  // it), so say so where those buttons are, with the two ways on: back to
  // the latest, or a new branch that starts here.
  import { api } from './api'
  import { short, title } from './format'
  import { app } from './state.svelte'

  let { what = 'Saving a version, merging, switching branches and undo' }: { what?: string } = $props()

  let name = $state('')
  let here = $derived(app.allVersions.find(v => v.id === app.status?.version) ?? app.versions.find(v => v.id === app.status?.version))

  function back() {
    app.act('Going back', () => api.goto(app.project, 'latest'), () => 'Back on the latest version',
      { action: 'goto', body: { ref: 'latest' } })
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
    <span class="or">or</span>
    <form onsubmit={branchHere}>
      <input placeholder="New branch name" bind:value={name} aria-label="Branch to start from this version" />
      <button type="submit" disabled={!name.trim() || !!app.working}>Start a branch from here</button>
    </form>
  </div>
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
</style>
