<script lang="ts">
  // Undoing a version: a new version taking back what it changed, keeping
  // everything after it. Where a later version changed the same setting,
  // pick: keep it as it is now, or take it back.
  import ConflictPicker from './ConflictPicker.svelte'
  import { ApiError, api } from './api'
  import { short, title } from './format'
  import { app } from './state.svelte'
  import type { Choice, UndoPreview, Version } from './types'

  let { version, onclose }: { version: Version; onclose: () => void } = $props()

  let preview = $state<UndoPreview | null>(null)
  let error = $state('')
  let choices = $state<Record<string, Choice>>({})
  let message = $state('')
  let busy = $state(false)

  $effect(() => {
    api.undoPreview(app.project, version.id).then(
      p => {
        preview = p
        message = p.message
        for (const c of p.conflicts) choices[c.key] = 'ours'
      },
      (e: ApiError) => (error = e.message),
    )
  })

  async function undo() {
    busy = true
    try {
      await app.act('Undoing that version', () => api.undo(app.project, version.id, { message, resolve: { ...choices } }),
        () => `Took back ${short(version.id)} "${title(version.message)}"`,
        { action: 'undo', body: { ref: version.id, message, resolve: { ...choices } } })
      onclose()
    } catch (e) {
      const err = e as ApiError
      if (err.code === 'merge_conflict' && preview) {
        preview.conflicts = err.conflicts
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
<div class="dialog" role="dialog" aria-modal="true" aria-label="Undo {title(version.message)}">
  <h2>Undo <span class="accent">{title(version.message) || short(version.id)}</span></h2>
  {#if error}
    <p class="error">{error}</p>
  {:else if !preview}
    <p class="muted">Looking at what it changed…</p>
  {:else if preview.action === 'nothing'}
    <p>Nothing to undo: what that version changed is already gone.</p>
  {:else}
    <p class="muted">
      A new version takes back what {short(version.id)} changed{#if preview.changes.length}{' '}in
      {preview.changes.length} file{preview.changes.length === 1 ? '' : 's'}{/if}. Everything done after it stays.
    </p>
    <ul class="incoming">
      {#each preview.changes as c}<li><span class="faint">{c.status}</span> {c.path}</li>{/each}
    </ul>
    {#if preview.conflicts.length}
      <h3>Changed again later</h3>
      <p class="muted small">A later version changed these too: keep them as they are now, or take them back.</p>
      <ConflictPicker conflicts={preview.conflicts} bind:choices ours="Keep current" theirs="Take back" />
    {/if}
    <label class="msg">
      <span class="muted small">Description</span>
      <textarea rows="2" bind:value={message}></textarea>
    </label>
  {/if}
  <div class="buttons">
    <button onclick={onclose}>Cancel</button>
    <button class="primary" disabled={busy || !preview || preview.action === 'nothing' || !!error} onclick={undo}>
      {busy ? 'Undoing…' : 'Undo it'}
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
