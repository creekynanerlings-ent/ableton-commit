<script lang="ts">
  // The page as Live's device view shows it (the Max for Live device: about
  // 170 px high): the project and branch, what changed, and a commit box.
  // "Open" shows the whole app in the browser.
  import CommitBox from './CommitBox.svelte'
  import { api } from './api'
  import { changeSummary, short } from './format'
  import { app } from './state.svelte'

  let changes = $derived(app.status?.changes ?? [])
  let sets = $derived(changes.filter(c => c.set_changes?.length))

  async function commit(title: string) {
    await app.act('Committing', () => api.commit(app.project, title), r =>
      r.saved ? `Committed ${short(r.saved.id)}` : 'Nothing changed')
  }

  // The device's web view can't open windows: the server opens the browser.
  function openFull() {
    api.openApp('changes').catch(() => window.open(location.pathname + '?view=app', '_blank'))
  }
</script>

<div class="device">
  <header>
    <span class="logo" aria-hidden="true"></span>
    <select aria-label="Project" value={app.project} onchange={e => app.open((e.target as HTMLSelectElement).value)}>
      {#each app.projects as p}<option value={p.path} disabled={p.missing}>{p.name}</option>{/each}
    </select>
    <span class="branch" title="Branch">⎇ {app.branch || '—'}</span>
    <span class="spacer"></span>
    <button class="ghost" onclick={() => app.refresh()} title="Read the project again">↻</button>
    <button onclick={openFull}>Open</button>
  </header>

  {#if !app.project}
    <p class="muted">No project yet: open the app to add one.</p>
  {:else}
    <div class="summary">
      <span class:dirty={changes.length}>{changeSummary(changes)}</span>
      {#if sets.length}
        <span class="faint">· {sets[0].set_changes?.length} set change{sets[0].set_changes?.length === 1 ? '' : 's'} in {sets[0].path}</span>
      {/if}
      {#if app.status?.on_older_version}<span class="warn">· on an older version</span>{/if}
    </div>
    <CommitBox compact disabled={!changes.length || !!app.status?.on_older_version || !!app.working} oncommit={commit} />
    {#if app.versions[0]}
      <div class="last faint">Last: {short(app.versions[0].id)} · {app.versions[0].message.split('\n')[0]}</div>
    {/if}
  {/if}
</div>

<style>
  .device {
    height: 100%;
    padding: 8px 10px;
    display: grid;
    gap: 6px;
    align-content: start;
    font-size: var(--fs-sm);
    overflow: hidden;
  }

  header {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  header select {
    max-width: 45%;
    padding: 3px 6px;
  }

  header button {
    padding: 3px 9px;
  }

  .logo {
    width: 12px;
    height: 12px;
    border-radius: 4px;
    background: linear-gradient(135deg, var(--purple-2), var(--purple-5));
    flex: none;
  }

  .branch {
    color: var(--accent-text);
    white-space: nowrap;
  }

  .spacer {
    flex: 1;
  }

  .summary {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .dirty {
    color: var(--mod);
    font-weight: 600;
  }

  .warn {
    color: var(--warn);
  }

  .last {
    font-size: var(--fs-xs);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
</style>
