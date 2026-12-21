<script lang="ts">
  // Merging a branch into yours: what comes in, then for each setting both
  // branches changed differently, which branch's value to keep.
  import ConflictPicker from './ConflictPicker.svelte'
  import { ApiError, api } from './api'
  import { short, title } from './format'
  import { app } from './state.svelte'
  import type { Choice, MergePreview } from './types'

  let { branch, onclose }: { branch: string; onclose: () => void } = $props()

  let preview = $state<MergePreview | null>(null)
  let error = $state('')
  let choices = $state<Record<string, Choice>>({})
  let message = $state('')
  let busy = $state(false)

  $effect(() => {
    api.mergePreview(app.project, branch).then(
      p => {
        preview = p
        message = p.message
        for (const c of p.conflicts) choices[c.key] = 'ours'
      },
      (e: ApiError) => (error = e.message),
    )
  })

  async function merge() {
    busy = true
    try {
      await app.act('Merging', () => api.merge(app.project, branch, { message, resolve: { ...choices } }),
        r => r.action === 'up-to-date' ? `${branch} has nothing new for you` : `Merged ${branch}`,
        { action: 'merge', body: { branch, message, resolve: { ...choices } } })
      onclose()
    } catch (e) {
      const err = e as ApiError
      if (err.code === 'merge_conflict' && preview) {
        preview.conflicts = err.conflicts // (more than the preview saw: decide those too)
        for (const c of err.conflicts) choices[c.key] ??= 'ours'
      } else {
        error = err.message
      }
    } finally {
      busy = false
    }
  }
</script>

<div class="backdrop" role="presentation" onclick={onclose}></div>
<div class="dialog" role="dialog" aria-modal="true" aria-label="Merge {branch}">
  <h2>Merge <span class="accent">{branch}</span> into <span class="accent">{app.branch}</span></h2>
  {#if error}
    <p class="error">{error}</p>
  {:else if !preview}
    <p class="muted">Looking at what comes in…</p>
  {:else if preview.action === 'up-to-date'}
    <p>{branch} has nothing you don't have.</p>
  {:else}
    <p class="muted">
      {preview.versions.length} version{preview.versions.length === 1 ? ' comes' : 's come'} in, changing
      {preview.changes.length || 'some'} file{preview.changes.length === 1 ? '' : 's'}.
    </p>
    <ul class="incoming">
      {#each preview.versions.slice(0, 6) as v}
        <li><span class="faint mono">{short(v.id)}</span> {title(v.message)}{#if v.wip}<span class="wip">unfinished</span>{/if}</li>
      {/each}
    </ul>
    {#if preview.conflicts.length}
      <h3>Changed differently on both branches</h3>
      <p class="muted small">Pick which branch's value to keep. Everything else both branches changed is
        combined automatically.</p>
      <ConflictPicker conflicts={preview.conflicts} bind:choices ours={app.branch} theirs={branch} />
    {:else}
      <p class="muted small">Changes from both branches are combined; nothing clashes.</p>
    {/if}
    <label class="msg">
      <span class="muted small">Description</span>
      <textarea rows="3" bind:value={message}></textarea>
    </label>
  {/if}
  <div class="buttons">
    <button onclick={onclose}>Cancel</button>
    <button class="primary" disabled={busy || !preview || preview.action === 'up-to-date' || !!error} onclick={merge}>
      {busy ? 'Merging…' : 'Merge'}
    </button>
  </div>
</div>

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    background: rgba(5, 0, 15, .55);
    z-index: 30;
  }

  .dialog {
    position: fixed;
    z-index: 31;
    left: 50%;
    top: 8vh;
    transform: translateX(-50%);
    width: min(620px, calc(100vw - 24px));
    max-height: 84vh;
    overflow: auto;
    background: var(--panel);
    border: 1px solid var(--line-strong);
    border-radius: var(--r-lg);
    box-shadow: var(--shadow);
    padding: 16px 18px;
  }

  h2 {
    margin: 0 0 6px;
    font-size: var(--fs-lg);
  }

  h3 {
    margin: 14px 0 6px;
    font-size: var(--fs);
  }

  .accent {
    color: var(--accent-text);
  }

  .incoming {
    margin: 0;
    padding-left: 18px;
  }

  .wip {
    margin-left: 6px;
    font-size: var(--fs-xs);
    color: var(--warn);
  }

  .msg {
    display: grid;
    gap: 4px;
    margin-top: 12px;
  }

  .small {
    font-size: var(--fs-sm);
  }

  .error {
    color: var(--danger);
  }

  .buttons {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 14px;
  }
</style>
