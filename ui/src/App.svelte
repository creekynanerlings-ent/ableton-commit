<script lang="ts">
  import DeviceView from './lib/DeviceView.svelte'
  import PluginView from './lib/PluginView.svelte'
  import ProjectMain from './lib/ProjectMain.svelte'
  import Sidebar from './lib/Sidebar.svelte'
  import Toasts from './lib/Toasts.svelte'
  import { app } from './lib/state.svelte'

  // ?view=plugin: the VST3's window (one project, the plugin's);
  // ?view=device: the strip Live's device view shows; else the whole app
  // (also when the window is about as small as a device view).
  const asked = new URLSearchParams(location.search).get('view')
  const plugin = asked === 'plugin'
  let height = $state(window.innerHeight)
  let device = $derived(asked === 'device' || (asked !== 'app' && !plugin && height < 260))

  $effect(() => {
    if (!plugin) app.start() // (the plugin view opens its own project)
    // While the page is visible, the status follows what you save in Live.
    const timer = setInterval(() => {
      app.now = new Date()
      if (document.visibilityState === 'visible') app.poll(device) // (the device follows the set open in Live)
    }, 5000)
    // Shown again, or clicked into (a plug-in's window behind Live's is
    // "hidden" to the page): read the project at once.
    const onShow = () => document.visibilityState === 'visible' && app.poll()
    const onFocus = () => app.poll()
    document.addEventListener('visibilitychange', onShow)
    window.addEventListener('focus', onFocus)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onShow)
      window.removeEventListener('focus', onFocus)
    }
  })
</script>

<svelte:window bind:innerHeight={height} />

{#if plugin}
  <PluginView />
{:else if device}
  <DeviceView />
{:else}
  <div class="shell">
    <Sidebar />
    <main>
      {#if app.error?.code === 'unreachable' && !app.project}
        <div class="banner error">{app.error.message}</div>
      {/if}
      {#if !app.project}
        <div class="welcome">
          <h1>Version control for your Live projects</h1>
          <p class="muted">Add a project folder (the one with “Ableton Project Info” in it) to start keeping versions of it.</p>
        </div>
      {:else}
        <ProjectMain />
      {/if}
    </main>
  </div>
{/if}
<Toasts />

<style>
  .shell {
    display: grid;
    grid-template-columns: 220px 1fr;
    height: 100%;
  }

  @media (max-width: 640px) {
    .shell {
      grid-template-columns: 1fr;
    }
  }

  main {
    padding: 18px 22px;
    overflow: auto;
    min-width: 0;
  }

  h1 {
    margin: 0;
    font-size: var(--fs-xl);
  }

  .banner {
    padding: 9px 12px;
    border-radius: var(--r);
    margin-bottom: 12px;
  }

  .banner.error {
    background: var(--danger-bg);
    border: 1px solid var(--danger-line);
  }

  .welcome {
    max-width: 520px;
    margin: 12vh auto;
    text-align: center;
  }
</style>
