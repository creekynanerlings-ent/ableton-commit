<script lang="ts">
  // The projects the app knows: pick one, or add a project folder.
  import { ApiError, api } from './api'
  import { app } from './state.svelte'

  let adding = $state(false)
  let path = $state('')
  let init = $state(true)
  let error = $state('')

  async function add(e: Event) {
    e.preventDefault()
    error = ''
    try {
      app.projects = await api.addProject(path.trim(), init)
      const added = app.projects[app.projects.length - 1]
      adding = false
      path = ''
      if (added) await app.open(added.path)
    } catch (err) {
      error = (err as ApiError).message
    }
  }

  async function remove(p: string) {
    if (!confirm('Take this project off the list? Its folder and versions stay as they are.')) return
    app.projects = await api.removeProject(p)
    if (app.project === p) await app.open(app.projects.find(x => !x.missing)?.path ?? '')
  }
</script>

<nav class="side">
  <div class="brand">
    <span class="logo" aria-hidden="true"></span>
    <span>Ableton Commit</span>
  </div>
  <div class="label faint">Projects</div>
  <ul>
    {#each app.projects as p (p.path)}
      <li>
        <button class="project" class:active={p.path === app.project} disabled={p.missing}
          title={p.missing ? `${p.path} isn't there any more` : p.path} onclick={() => app.open(p.path)}>
          {p.name}{#if p.missing}<span class="faint"> (gone)</span>{/if}
        </button>
        <button class="ghost x" aria-label="Take {p.name} off the list" onclick={() => remove(p.path)}>×</button>
      </li>
    {/each}
  </ul>
  {#if adding}
    <form class="add" onsubmit={add}>
      <input bind:value={path} placeholder="/Users/you/Music/My Song Project" aria-label="Project folder" />
      <label class="faint small"><input type="checkbox" bind:checked={init} /> Start tracking it (acm init)</label>
      {#if error}<div class="error small">{error}</div>{/if}
      <div class="row">
        <button type="button" onclick={() => ((adding = false), (error = ''))}>Cancel</button>
        <button class="primary" type="submit" disabled={!path.trim()}>Add</button>
      </div>
    </form>
  {:else}
    <button class="addbtn" onclick={() => (adding = true)}>+ Add project</button>
  {/if}
</nav>

<style>
  .side {
    background: var(--bg-sunken);
    border-right: 1px solid var(--line);
    padding: 14px 10px;
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-width: 0;
    overflow: auto;
  }

  .brand {
    display: flex;
    align-items: center;
    gap: 9px;
    font-weight: 700;
    padding: 0 6px 12px;
  }

  .logo {
    width: 18px;
    height: 18px;
    border-radius: 5px;
    background: linear-gradient(135deg, var(--purple-2), var(--purple-5));
    box-shadow: 0 0 0 3px var(--accent-soft);
  }

  .label {
    font-size: var(--fs-xs);
    text-transform: uppercase;
    letter-spacing: .06em;
    padding: 0 6px;
  }

  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }

  li {
    display: flex;
    align-items: center;
  }

  .project {
    flex: 1;
    min-width: 0;
    text-align: left;
    border-color: transparent;
    background: transparent;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .project.active {
    background: var(--accent-soft);
    color: var(--accent-text);
    border-color: var(--accent-line);
  }

  .x {
    visibility: hidden;
    padding: 2px 6px;
  }

  li:hover .x {
    visibility: visible;
  }

  .addbtn {
    margin-top: 4px;
    background: transparent;
    border-style: dashed;
    color: var(--muted);
  }

  .add {
    display: grid;
    gap: 6px;
  }

  .row {
    display: flex;
    gap: 6px;
    justify-content: flex-end;
  }

  .small {
    font-size: var(--fs-xs);
  }

  .error {
    color: var(--danger);
  }
</style>
