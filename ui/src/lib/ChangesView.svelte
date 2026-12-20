<script lang="ts">
  import ChangeList from './ChangeList.svelte'
  import CommitBox from './CommitBox.svelte'
  import { api } from './api'
  import { changeSummary, short } from './format'
  import { app } from './state.svelte'
  import type { Change } from './types'

  let changes = $derived(app.status?.changes ?? [])
  let older = $derived(app.status?.on_older_version ?? false)

  async function commit(title: string, details: string) {
    await app.act('Committing', () => api.commit(app.project, title, details), r =>
      r.saved ? `Committed ${short(r.saved.id)} · ${title}` : 'Nothing changed since the last version')
  }

  async function discard(c: Change) {
    if (!confirm(`Throw away your changes to ${c.path}? This can't be undone.`)) return
    await app.act('Discarding', () => api.discard(app.project, [c.path]), () => `Discarded ${c.path}`,
      { action: 'discard', body: { paths: [c.path] } })
  }

  async function bring(place: string) {
    await app.act('Bringing changes back', () => api.bringParked(app.project, place), () => 'Parked changes are back',
      { action: 'parked', body: { op: 'bring', place } })
  }

  async function dropParked(place: string) {
    if (!confirm('Throw these parked changes away? This can\'t be undone.')) return
    await app.act('Discarding parked changes', () => api.discardParked(app.project, place), () => 'Parked changes discarded',
      { action: 'parked', body: { op: 'discard', place } })
  }
</script>

<section class="view">
  {#if older}
    <div class="banner past">
      You're looking at an older version ({short(app.status?.version ?? '')}). Commits go on the latest one.
      <button onclick={() => app.act('Going back', () => api.goto(app.project, 'latest'), () => 'Back on the latest version',
        { action: 'goto', body: { ref: 'latest' } })}>
        Back to latest
      </button>
    </div>
  {/if}

  <div class="card">
    <div class="card-head">
      <h2>{changeSummary(changes)}</h2>
      <span class="faint">since {app.status?.version ? short(app.status.version) : 'the start'}</span>
    </div>
    {#if changes.length}
      <ChangeList {changes} ondiscard={discard} />
    {:else}
      <p class="empty muted">Save your set in Live (⌘S / Ctrl+S) and your changes show up here.</p>
    {/if}
  </div>

  <div class="card">
    <CommitBox disabled={!changes.length || older || !!app.working} oncommit={commit} />
  </div>

  {#if app.status?.parked?.length}
    <div class="card">
      <h3>Parked changes</h3>
      <p class="muted small">Changes you had when you went to another branch or version: they wait for you there.</p>
      {#each app.status.parked as p}
        {@const place = p.at ? `${p.branch}@${p.at}` : p.branch}
        <div class="parked">
          <span>On <b>{p.branch}</b>{p.at ? ` @ ${short(p.at)}` : ''} · {p.files} file{p.files === 1 ? '' : 's'}</span>
          <span class="actions">
            <button onclick={() => bring(place)}>Bring here</button>
            <button class="danger" onclick={() => dropParked(place)}>Discard</button>
          </span>
        </div>
      {/each}
    </div>
  {/if}
</section>

<style>
  .view {
    display: grid;
    gap: 14px;
  }

  .card {
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--r-lg);
    padding: 12px 14px;
  }

  .card-head {
    display: flex;
    align-items: baseline;
    gap: 10px;
    margin-bottom: 6px;
  }

  h2 {
    font-size: var(--fs-lg);
    margin: 0;
  }

  h3 {
    margin: 0 0 4px;
    font-size: var(--fs);
  }

  .small {
    font-size: var(--fs-sm);
    margin: 0 0 8px;
  }

  .empty {
    margin: 6px 0;
  }

  .banner {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 9px 12px;
    border-radius: var(--r);
  }

  .past {
    background: var(--info-bg);
    border: 1px solid var(--info-line);
  }

  .parked {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 0;
    border-top: 1px solid var(--line-soft);
  }

  .actions {
    display: flex;
    gap: 6px;
  }
</style>
