<script lang="ts">
  import SetChanges from './SetChanges.svelte'
  import { api } from './api'
  import { ago, details, isMerge, short, title } from './format'
  import { AppState, app } from './state.svelte'
  import type { DiffFile, Version } from './types'

  let selected = $state<Version | null>(null)
  let files = $state<DiffFile[] | null>(null)
  let loadingDiff = $state(false)

  async function pick(v: Version) {
    selected = v
    files = null
    loadingDiff = true
    try {
      // (the first version has nothing before it: it added everything)
      files = v.parents.length ? await api.diff(app.project, v.parents[0], v.id).catch(() => []) : []
    } finally {
      loadingDiff = false
    }
  }

  async function gotoVersion(v: Version) {
    const latest = app.versions[0]?.id === v.id
    await app.act('Going to that version', () => api.goto(app.project, latest ? 'latest' : v.id), m => AppState.moveNote(m),
      { action: 'goto', body: { ref: latest ? 'latest' : v.id } })
  }

  async function exportCopy(v: Version) {
    const r = await app.act('Writing a copy', () => api.exportVersion(app.project, v.id),
      r => `Wrote a copy of ${short(v.id)}:\n${r.folder}`)
    if (r) await api.open(app.project, '', r.folder).catch(() => {})
  }

  let here = $derived(app.status?.version ?? '')
</script>

<section class="history">
  <ol class="versions">
    {#each app.versions as v (v.id)}
      <li>
        <button class="version" class:active={selected?.id === v.id} onclick={() => pick(v)}>
          <span class="dot" class:merge={isMerge(v)} class:here={v.id === here}></span>
          <span class="main">
            <span class="title">{title(v.message) || '(no message)'}</span>
            <span class="meta faint">
              {short(v.id)} · {v.author} · {ago(v.time, app.now)}
              {#if v.branches?.length}
                {#each v.branches as b}<span class="tag">{b}</span>{/each}
              {/if}
              {#if v.id === here}<span class="tag here">you are here</span>{/if}
            </span>
          </span>
        </button>
      </li>
    {:else}
      <li class="muted empty">No versions yet: commit your first one.</li>
    {/each}
  </ol>

  <aside class="detail">
    {#if selected}
      <h2>{title(selected.message)}</h2>
      {#if details(selected.message)}<p class="body">{details(selected.message)}</p>{/if}
      <p class="faint meta">{short(selected.id)} · {selected.author} · {new Date(selected.time).toLocaleString()}</p>
      <div class="actions">
        <button class="primary" disabled={selected.id === here || !!app.working} onclick={() => selected && gotoVersion(selected)}>
          {selected.id === app.versions[0]?.id ? 'Go to latest' : 'Go to this version'}
        </button>
        <button disabled={!!app.working} onclick={() => selected && exportCopy(selected)}>Open as a copy</button>
      </div>
      <h3>What it changed</h3>
      {#if loadingDiff}
        <p class="muted">Reading…</p>
      {:else if files && files.length}
        {#each files as f}
          <div class="file">
            <div class="fname"><span class="st {f.status}">{f.status}</span> {f.path}</div>
            {#if f.set_changes?.length}<SetChanges lines={f.set_changes} />{/if}
            {#if f.added || f.removed}<div class="faint small">+{f.added ?? 0} −{f.removed ?? 0} lines</div>{/if}
          </div>
        {/each}
      {:else}
        <p class="muted">{selected.parents.length ? 'No file changes.' : 'The first version: the project as it was then.'}</p>
      {/if}
    {:else}
      <p class="muted pick">Pick a version to see what it changed, go back to it, or open it as a copy next to your project.</p>
    {/if}
  </aside>
</section>

<style>
  .history {
    display: grid;
    grid-template-columns: minmax(260px, 2fr) 3fr;
    gap: 14px;
    min-height: 0;
  }

  @media (max-width: 720px) {
    .history {
      grid-template-columns: 1fr;
    }
  }

  .versions {
    list-style: none;
    margin: 0;
    padding: 6px;
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--r-lg);
    overflow: auto;
    max-height: calc(100vh - 150px);
  }

  .version {
    width: 100%;
    display: flex;
    gap: 10px;
    align-items: flex-start;
    text-align: left;
    border: 1px solid transparent;
    background: transparent;
    padding: 7px 8px;
  }

  .version.active {
    background: var(--accent-soft);
    border-color: var(--accent-line);
  }

  .dot {
    width: 10px;
    height: 10px;
    margin-top: 4px;
    border-radius: 50%;
    border: 2px solid var(--accent);
    flex: none;
  }

  .dot.merge {
    border-color: var(--purple-2);
    background: var(--purple-2);
  }

  .dot.here {
    background: var(--accent);
    box-shadow: 0 0 0 3px var(--accent-soft);
  }

  .main {
    display: grid;
    min-width: 0;
  }

  .title {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .meta {
    font-size: var(--fs-xs);
  }

  .tag {
    margin-left: 6px;
    padding: 0 6px;
    border-radius: 8px;
    background: var(--panel-3);
    color: var(--accent-text);
  }

  .tag.here {
    background: var(--accent);
    color: var(--accent-ink);
  }

  .detail {
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--r-lg);
    padding: 14px 16px;
    overflow: auto;
    max-height: calc(100vh - 150px);
  }

  h2 {
    margin: 0 0 4px;
    font-size: var(--fs-xl);
  }

  h3 {
    margin: 16px 0 6px;
    font-size: var(--fs);
    color: var(--muted);
  }

  .body {
    white-space: pre-line;
  }

  .actions {
    display: flex;
    gap: 8px;
    margin-top: 10px;
  }

  .file {
    padding: 8px 0;
    border-top: 1px solid var(--line-soft);
  }

  .fname {
    margin-bottom: 4px;
  }

  .st {
    font-size: var(--fs-xs);
    text-transform: uppercase;
    letter-spacing: .04em;
    color: var(--mod);
  }

  .st.added { color: var(--add); }
  .st.deleted { color: var(--del); }

  .small {
    font-size: var(--fs-xs);
  }

  .empty,
  .pick {
    padding: 8px;
  }
</style>
