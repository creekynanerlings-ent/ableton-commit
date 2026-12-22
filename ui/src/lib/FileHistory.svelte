<script lang="ts">
  // The versions of this branch that added, changed, moved or deleted one
  // file, newest first, following it back through moves (dcm log --file).
  import { api } from './api'
  import { ago, short, title } from './format'
  import { app } from './state.svelte'
  import type { FileVersion } from './types'

  let { path, onpick }: { path: string; onpick?: (id: string) => void } = $props()

  let history = $state<FileVersion[] | null>(null)
  let failed = $state('')

  $effect(() => {
    const p = path
    history = null
    failed = ''
    api.fileHistory(app.project, p).then(h => (history = h), e => (failed = (e as Error).message))
  })

  const WORD: Record<string, string> = { added: 'added', modified: 'changed', deleted: 'deleted', renamed: 'moved' }
</script>

<div class="file-history" aria-label="History of {path}">
  {#if failed}
    <p class="muted small">{failed}</p>
  {:else if !history}
    <p class="muted small">Reading…</p>
  {:else if !history.length}
    <p class="muted small">No version on this branch has this file yet.</p>
  {:else}
    <ol>
      {#each history as h (h.version.id)}
        <li>
          {#if onpick}
            <button class="ghost entry" onclick={() => onpick(h.version.id)}>
              {@render line(h)}
            </button>
          {:else}
            <div class="entry">{@render line(h)}</div>
          {/if}
        </li>
      {/each}
    </ol>
  {/if}
</div>

{#snippet line(h: FileVersion)}
  <span class="st {h.status}">{WORD[h.status] ?? h.status}</span>
  <span class="what">
    {title(h.version.message) || '(no message)'}
    {#if h.from}<span class="faint"> · moved from {h.from}</span>{:else if h.path !== path}<span class="faint"> · as {h.path}</span>{/if}
  </span>
  <span class="faint when">{short(h.version.id)} · {ago(h.version.time, app.now)}</span>
{/snippet}

<style>
  .file-history {
    margin: 6px 0 4px 18px;
    border-left: 2px solid var(--line);
    padding-left: 10px;
  }

  ol {
    list-style: none;
    margin: 0;
    padding: 0;
  }

  .entry {
    display: flex;
    gap: 8px;
    align-items: baseline;
    width: 100%;
    text-align: left;
    padding: 3px 4px;
    font-size: var(--fs-sm);
  }

  .st {
    font: 600 var(--fs-xs) var(--mono);
    color: var(--muted);
    min-width: 54px;
  }

  .st.added { color: var(--add); }
  .st.deleted { color: var(--del); }

  .what {
    flex: 1;
    min-width: 0;
  }

  .when {
    white-space: nowrap;
  }
</style>
