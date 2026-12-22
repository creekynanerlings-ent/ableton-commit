<script lang="ts">
  import BackupDialog from './BackupDialog.svelte'
  import MergeDialog from './MergeDialog.svelte'
  import { api } from './api'
  import { branchColors } from './graph'
  import { ago, short, title } from './format'
  import { AppState, app } from './state.svelte'
  import type { Branch } from './types'

  let name = $state('')
  let older = $derived(app.status?.on_older_version ?? false)
  const needLatest = 'You’re on an older version: go back to the latest, or start a branch from here, first'
  let merging = $state('')
  let backingUp = $state<Branch | null>(null)

  async function create(e: Event) {
    e.preventDefault()
    const n = name.trim()
    if (!n) return
    await app.act('Starting a branch', () => api.newBranch(app.project, n),
      () => (app.status?.changes.length ? `You're on ${n} now: your changes came along` : `You're on ${n} now`))
    name = ''
  }

  async function switchTo(b: string) {
    await app.act(`Switching to ${b}`, () => api.switchTo(app.project, b), m => AppState.moveNote(m),
      { action: 'switch', body: { branch: b } })
  }

  async function archive(b: string) {
    if (!confirm(`Put ${b} away? Its versions stay; you can bring it back with acm branch unarchive.`)) return
    await app.act('Archiving', () => api.archiveBranch(app.project, b), () => `Archived ${b}`)
  }

  // The same color as the branch's lane in History.
  let laneOf = $derived(branchColors(app.allVersions.length ? app.allVersions : app.versions))
  const colour = (name: string) => `var(--lane-${laneOf(name)})`
</script>

<section class="branches">
  {#if !older}
  <form class="new" onsubmit={create}>
    <input placeholder="New branch, e.g. “louder chorus”" bind:value={name} aria-label="New branch name" />
    <button class="primary" type="submit" disabled={!name.trim() || !!app.working}>Start branch</button>
  </form>
  <p class="muted small">
    A branch is a place to try something: it starts from the version you're on and takes your changes with it.
    Switching back parks what you haven't committed until you return.
  </p>
  {/if}

  <ul class="list">
    {#each app.branches as b, i (b.key)}
      <li class:current={b.current}>
        <span class="swatch" style:background={colour(b.name)}></span>
        <div class="info">
          <div class="name">{b.name} {#if b.current}<span class="tag">current</span>{/if}</div>
          <div class="faint small">
            {#if b.latest}{short(b.head)} · {title(b.latest.message)} · {ago(b.latest.time, app.now)}{:else}no versions yet{/if}
          </div>
        </div>
        <div class="actions">
          <button onclick={() => (backingUp = b)} disabled={!!app.working || !b.head}
            title="Save this branch's latest version as a Live Set you can open any time">Back up…</button>
        {#if !b.current}
            <button onclick={() => switchTo(b.name)} disabled={!!app.working || !b.head || older}
              title={older ? needLatest : undefined}>Switch</button>
            <button onclick={() => (merging = b.name)} disabled={!!app.working || !b.head || older}
              title={older ? needLatest : undefined}>Merge into {app.branch}</button>
            {#if b.name !== 'main'}<button class="ghost" title="Archive" onclick={() => archive(b.name)}>⋯</button>{/if}
        {/if}
        </div>
      </li>
    {/each}
  </ul>
</section>

{#if backingUp}
  <BackupDialog ref={backingUp.name} id={backingUp.head} message={backingUp.latest?.message ?? ''} branch={backingUp.name}
    onclose={() => (backingUp = null)} />
{/if}

{#if merging}
  <MergeDialog branch={merging} onclose={() => (merging = '')} />
{/if}

<style>
  .branches {
    display: grid;
    gap: 10px;
    align-content: start;
  }

  .new {
    display: flex;
    gap: 8px;
  }

  .new input {
    flex: 1;
  }

  .small {
    font-size: var(--fs-sm);
    margin: 0;
  }

  .list {
    list-style: none;
    margin: 0;
    padding: 6px;
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--r-lg);
  }

  li {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 9px 8px;
    border-radius: var(--r);
  }

  li + li {
    border-top: 1px solid var(--line-soft);
  }

  li.current {
    background: var(--accent-soft);
  }

  .swatch {
    width: 10px;
    height: 28px;
    border-radius: 4px;
    flex: none;
  }

  .info {
    flex: 1;
    min-width: 0;
  }

  .name {
    font-weight: 600;
  }

  .tag {
    font-weight: 400;
    font-size: var(--fs-xs);
    padding: 1px 7px;
    border-radius: 8px;
    background: var(--accent);
    color: var(--accent-ink);
    margin-left: 6px;
  }

  .actions {
    display: flex;
    gap: 6px;
  }
</style>
