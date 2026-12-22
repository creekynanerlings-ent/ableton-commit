<script lang="ts">
  import BackupDialog from './BackupDialog.svelte'
  import FileHistory from './FileHistory.svelte'
  import SetChanges from './SetChanges.svelte'
  import UndoDialog from './UndoDialog.svelte'
  import { api } from './api'
  import { branchColors, layout } from './graph'
  import { ago, details, isMerge, short, title } from './format'
  import { AppState, app } from './state.svelte'
  import type { Change, DiffFile, Version } from './types'

  let selected = $state<Version | null>(null)
  // What it changed (dcm show: moves paired), each with the set's and
  // lines' details from the diff.
  let files = $state<(Change & Partial<DiffFile>)[] | null>(null)
  let fileOpen = $state('') // the file whose history shows
  let loadingDiff = $state(false)
  let undoing = $state<Version | null>(null)
  let backingUp = $state<Version | null>(null)

  async function pick(v: Version) {
    selected = v
    files = null
    fileOpen = ''
    loadingDiff = true
    try {
      // (the first version has nothing before it: it added everything)
      const [shown, diff] = await Promise.all([
        api.show(app.project, v.id).then(r => r.changes, () => null),
        v.parents.length ? api.diff(app.project, v.parents[0], v.id).catch(() => []) : Promise.resolve([] as DiffFile[]),
      ])
      if (selected?.id !== v.id) return
      const detail = new Map(diff.map(f => [f.path, f]))
      // (no answer from show: the diff's list, without moves paired)
      files = (shown ?? diff.map(f => ({ ...f, status: f.status as Change['status'] })))
        .map(c => ({ ...detail.get(c.path), ...c }))
    } finally {
      loadingDiff = false
    }
  }

  async function gotoVersion(v: Version) {
    const latest = app.versions[0]?.id === v.id
    await app.act('Going to that version', () => api.goto(app.project, latest ? 'latest' : v.id), m => AppState.moveNote(m),
      { action: 'goto', body: { ref: latest ? 'latest' : v.id } })
  }

  let here = $derived(app.status?.version ?? '')

  // The tree: every branch (or just this one), lanes beside the versions.
  let every = $state(true)
  let shown = $derived(every && app.allVersions.length ? app.allVersions : app.versions)
  let graph = $derived(layout(shown))
  let colorOf = $derived(branchColors(app.allVersions.length ? app.allVersions : shown))
  let byId = $derived(new Map(app.allVersions.concat(app.versions).map(v => [v.id, v])))
  $effect(() => {
    if (selected && !shown.some(v => v.id === selected?.id)) selected = null // (hidden by "This branch")
  })
  let branched = $derived(new Set(shown.map(v => v.made_on || 'main')).size > 1)

  const LANE = 12 // px between lanes
  const DOT = 20 // the dot's height in a row (3px above it): level with the title
  const x = (k: number) => 7 + k * LANE

  /** Where a version came from, in words: a branch's start, or a merge. */
  function origin(v: Version): string {
    const on = v.made_on || 'main'
    const p = v.parents.map(id => byId.get(id))
    if (p.length > 1 && p[1]) return `Merged ${p[1].made_on || 'main'} into ${on}`
    if (p[0] && (p[0].made_on || 'main') !== on) return `Started ${on} from ${short(p[0].id)} on ${p[0].made_on || 'main'}`
    return ''
  }
</script>

<section class="history">
  <div class="list">
  {#if app.allVersions.length && (branched || !every)}
    <div class="scope" role="radiogroup" aria-label="Which versions">
      <button role="radio" aria-checked={every} class:picked={every} onclick={() => (every = true)}>All branches</button>
      <button role="radio" aria-checked={!every} class:picked={!every} onclick={() => (every = false)}>This branch</button>
    </div>
  {/if}
  <ol class="versions">
    {#each shown as v, i (v.id)}
      {@const row = graph.rows[i]}
      <li>
        <button class="version" class:active={selected?.id === v.id} onclick={() => pick(v)}
          style:padding-left="{x(graph.width - 1) + 16}px">
          <svg class="tree" width={x(graph.width - 1) + 7} aria-hidden="true">
            {#each row.up as s}
              <line x1={x(s.from)} y1="0" x2={x(s.to)} y2={DOT} style:stroke="var(--lane-{s.color})" />
            {/each}
            {#each row.down as s}
              <line x1={x(s.from)} y1={DOT} x2={x(s.to)} y2="100%" style:stroke="var(--lane-{s.color})" />
            {/each}
            <circle cx={x(row.lane)} cy={DOT} r={v.id === here ? 5 : 4} class:merge={isMerge(v)} class:here={v.id === here}
              style:--c="var(--lane-{row.color})" />
          </svg>
          <span class="main">
            <span class="title">{title(v.message) || '(no message)'}</span>
            <span class="meta faint">
              {short(v.id)} · {v.author} · {ago(v.time, app.now)}
              {#if v.branches?.length}
                {#each v.branches as b}<span class="tag" style:--c="var(--lane-{colorOf(b)})">{b}</span>{/each}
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
  </div>

  <aside class="detail">
    {#if selected}
      <h2>{title(selected.message)}</h2>
      {#if details(selected.message)}<p class="body">{details(selected.message)}</p>{/if}
      <p class="faint meta">{short(selected.id)} · {selected.author} · {new Date(selected.time).toLocaleString()}</p>
      {#if origin(selected)}<p class="origin">{origin(selected)}</p>{/if}
      <div class="actions">
        <button class="primary" disabled={selected.id === here || !!app.working} onclick={() => selected && gotoVersion(selected)}>
          {selected.id === app.versions[0]?.id ? 'Go to latest' : 'Go to this version'}
        </button>
        <button disabled={!!app.working} onclick={() => (backingUp = selected)}
          title="Save this version as a Live Set you can open any time">Back up this version…</button>
        {#if selected.parents.length && !app.status?.on_older_version && app.versions.some(v => v.id === selected?.id)}
          <button disabled={!!app.working} onclick={() => (undoing = selected)}
            title="A new version that takes back what this one changed; everything after it stays">Undo this version</button>
        {/if}
      </div>
      <h3>What it changed</h3>
      {#if loadingDiff}
        <p class="muted">Reading…</p>
      {:else if files && files.length}
        {#each files as f (f.path)}
          <div class="file">
            <div class="fname">
              <span class="st {f.status}">{f.status === 'renamed' ? 'moved' : f.status}</span>
              <span class="fpath">{#if f.from}<span class="faint">{f.from} → </span>{/if}{f.path}{#if f.status === 'renamed' && f.edited}<span class="faint"> (and changed)</span>{/if}</span>
              <button class="ghost tiny" aria-expanded={fileOpen === f.path}
                onclick={() => (fileOpen = fileOpen === f.path ? '' : f.path)}>History of this file</button>
            </div>
            {#if fileOpen === f.path}
              <FileHistory path={f.path} onpick={id => { const v = byId.get(id); if (v) void pick(v) }} />
            {/if}
            {#if f.set_changes?.length}<SetChanges lines={f.set_changes} />{/if}
            {#if f.added || f.removed}<div class="faint small">+{f.added ?? 0} −{f.removed ?? 0} lines</div>{/if}
          </div>
        {/each}
      {:else}
        <p class="muted">{selected.parents.length ? 'No file changes.' : 'The first version: the project as it was then.'}</p>
      {/if}
    {:else}
      <p class="muted pick">Pick a version to see what it changed, go back to it, or back it up as a Live Set.</p>
    {/if}
  </aside>
</section>
{#if undoing}
  <UndoDialog version={undoing} onclose={() => (undoing = null)} />
{/if}
{#if backingUp}
  <BackupDialog ref={backingUp.id} id={backingUp.id} message={backingUp.message}
    branch={backingUp.made_on || app.branch} onclose={() => (backingUp = null)} />
{/if}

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
    position: relative;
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

  .list {
    display: grid;
    gap: 6px;
    align-content: start;
    min-height: 0;
  }

  .scope {
    display: flex;
    gap: 4px;
  }

  .scope button {
    font-size: var(--fs-sm);
    padding: 3px 10px;
  }

  .scope button.picked {
    background: var(--accent-soft);
    border-color: var(--accent);
    color: var(--accent-text);
  }

  .tree {
    position: absolute;
    left: 4px;
    top: -3px; /* (past the row's edges: no gaps between rows) */
    height: calc(100% + 6px);
    overflow: visible;
  }

  .tree line {
    stroke-width: 2;
    stroke-linecap: round;
  }

  .tree circle {
    fill: var(--panel);
    stroke: var(--c);
    stroke-width: 2;
  }

  .tree circle.merge {
    fill: var(--c);
    stroke: var(--panel);
    stroke-width: 1.5;
  }

  .tree circle.here {
    fill: var(--c);
    stroke: var(--text);
    stroke-width: 2;
  }

  .origin {
    margin: 4px 0 0;
    font-size: var(--fs-sm);
    color: var(--accent-text);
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
    display: inline-block;
    white-space: nowrap;
    margin-left: 6px;
    padding: 0 6px;
    border-radius: 8px;
    background: color-mix(in srgb, var(--c, var(--accent)) 18%, transparent);
    color: var(--c, var(--accent-text));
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
    display: flex;
    gap: 6px;
    align-items: baseline;
  }

  .fpath {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .tiny {
    font-size: var(--fs-xs);
    padding: 1px 6px;
    white-space: nowrap;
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
