<script lang="ts">
  // The page in the VST3's window: one project, the one the plugin remembers
  // in the Live set. The first time, it asks which: the project whose set is
  // open in Live, or a folder picked in the system's dialog; a folder not
  // tracked yet can be, there and then.
  import ProjectMain from './ProjectMain.svelte'
  import { ApiError, api } from './api'
  import { bridge } from './bridge'
  import { app } from './state.svelte'

  type Step = 'loading' | 'choose' | 'track' | 'ready'
  let step = $state<Step>('loading')
  let suggested = $state('') // the project whose set Live has open
  let pending = $state('') // a folder picked, not tracked yet
  let error = $state('')
  let busy = $state(false)

  const name = (p: string) => p.split(/[\\/]/).filter(Boolean).pop()?.replace(/ Project$/, '') ?? p

  $effect(() => {
    start()
  })

  async function start() {
    await app.loadProjects()
    const bound = await bridge.project()
    if (bound && (await use(bound, false))) return
    suggested = await api.current().catch(() => '')
    step = 'choose'
  }

  /** Shows folder as the plugin's project; false when it isn't tracked
   * (then it offers to start). */
  async function use(folder: string, remember = true): Promise<boolean> {
    error = ''
    try {
      app.projects = await api.addProject(folder)
    } catch (e) {
      const err = e as ApiError
      if (err.code === 'not_a_project') {
        pending = folder
        step = 'track'
      } else {
        error = err.message
        step = 'choose'
      }
      return false
    }
    if (remember) await bridge.setProject(folder)
    await app.open(folder)
    step = 'ready'
    return true
  }

  async function choose() {
    const folder = await bridge.chooseFolder()
    if (folder) await use(folder)
  }

  async function track() {
    busy = true
    error = ''
    try {
      app.projects = await api.addProject(pending, true)
      await bridge.setProject(pending)
      await app.open(pending)
      step = 'ready'
    } catch (e) {
      error = (e as ApiError).message
    } finally {
      busy = false
    }
  }

  function change() {
    pending = ''
    step = 'choose'
  }
</script>

<main class="plugin">
  {#if step === 'ready'}
    <ProjectMain onchange={change} />
  {:else if step === 'loading'}
    <p class="muted center">Opening…</p>
  {:else}
    <div class="first">
      <span class="logo" aria-hidden="true"></span>
      {#if step === 'track'}
        <h1>Start keeping versions of {name(pending)}?</h1>
        <p class="muted">{pending}</p>
        <p class="muted">Ableton Commit adds a hidden <code>.r3v</code> folder there and commits the project as it is now.</p>
        <div class="buttons">
          <button onclick={change}>Back</button>
          <button class="primary" disabled={busy} onclick={track}>{busy ? 'Starting…' : 'Start tracking it'}</button>
        </div>
      {:else}
        <h1>Which project is this?</h1>
        <p class="muted">Pick the Live project folder this set belongs to (the one with “Ableton Project Info” in it). The plugin remembers it in the set.</p>
        <div class="choices">
          {#if suggested}
            <button class="primary" onclick={() => use(suggested)}>Use {name(suggested)} <span class="faint">(open in Live)</span></button>
          {/if}
          {#if bridge.present}
            <button class:primary={!suggested} onclick={choose}>Choose folder…</button>
          {/if}
          {#each app.projects.filter(p => !p.missing && p.path !== suggested) as p}
            <button onclick={() => use(p.path)}>{p.name}</button>
          {/each}
        </div>
      {/if}
      {#if error}<p class="error">{error}</p>{/if}
    </div>
  {/if}
</main>

<style>
  .plugin {
    padding: 16px 20px;
    height: 100%;
    overflow: auto;
  }

  .center {
    text-align: center;
    margin-top: 20vh;
  }

  .first {
    max-width: 520px;
    margin: 8vh auto 0;
    text-align: center;
    display: grid;
    gap: 6px;
    justify-items: center;
  }

  .logo {
    width: 28px;
    height: 28px;
    border-radius: 8px;
    background: linear-gradient(135deg, var(--purple-2), var(--purple-5));
    box-shadow: 0 0 0 4px var(--accent-soft);
    margin-bottom: 6px;
  }

  h1 {
    margin: 0;
    font-size: var(--fs-xl);
  }

  p {
    margin: 0;
  }

  .choices,
  .buttons {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    justify-content: center;
    margin-top: 10px;
  }

  .error {
    color: var(--danger);
  }
</style>
