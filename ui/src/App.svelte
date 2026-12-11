<script lang="ts">
  import BranchesView from './lib/BranchesView.svelte'
  import ChangesView from './lib/ChangesView.svelte'
  import DeviceView from './lib/DeviceView.svelte'
  import HistoryView from './lib/HistoryView.svelte'
  import Sidebar from './lib/Sidebar.svelte'
  import Toasts from './lib/Toasts.svelte'
  import { short } from './lib/format'
  import { app } from './lib/state.svelte'

  // ?view=device: the strip Live's device view shows; else the whole app
  // (also when the window is about as small as a device view).
  const asked = new URLSearchParams(location.search).get('view')
  let height = $state(window.innerHeight)
  let device = $derived(asked === 'device' || (asked !== 'app' && height < 260))

  type Tab = 'changes' | 'history' | 'branches'
  const askedTab = new URLSearchParams(location.search).get('tab')
  let tab = $state<Tab>(askedTab === 'history' || askedTab === 'branches' ? askedTab : 'changes')

  $effect(() => {
    app.start()
    // While the page is visible, the status follows what you save in Live.
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') app.poll()
    }, 5000)
    const onShow = () => document.visibilityState === 'visible' && app.poll()
    document.addEventListener('visibilitychange', onShow)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onShow)
    }
  })

  let changes = $derived(app.status?.changes.length ?? 0)
</script>

<svelte:window bind:innerHeight={height} />

{#if device}
  <DeviceView />
{:else}
  <div class="shell">
    <Sidebar />
    <main>
      {#if app.error?.code === 'unreachable'}
        <div class="banner error">{app.error.message}</div>
      {/if}
      {#if !app.project}
        <div class="welcome">
          <h1>Version control for your Live projects</h1>
          <p class="muted">Add a project folder (the one with “Ableton Project Info” in it) to start keeping versions of it.</p>
        </div>
      {:else}
        <header class="top">
          <div>
            <h1>{app.current?.name ?? ''}</h1>
            <div class="faint small">
              on <span class="branch">{app.branch}</span>
              {#if app.status?.version} · version {short(app.status.version)}{/if}
              {#if app.loading} · reading…{/if}
              {#if app.working} · {app.working}…{/if}
            </div>
          </div>
          <button class="ghost" onclick={() => app.refresh()} title="Read the project again">↻ Refresh</button>
        </header>

        {#if app.liveBlocks}
          <div class="banner live">
            {app.liveBlocks === '?'
              ? 'Ableton Live is running. Save and close the set before switching, going back or merging: Live would save over the files.'
              : `${app.liveBlocks} is open in Live. Save and close it before switching, going back or merging.`}
          </div>
        {/if}
        {#if app.status?.recovered}
          <div class="banner info">A switch that stopped half-way was put back: your files are as version {short(app.status.recovered.version)}.</div>
        {/if}

        <div class="tabs" role="tablist">
          <button role="tab" aria-selected={tab === 'changes'} class:on={tab === 'changes'} onclick={() => (tab = 'changes')}>
            Changes {#if changes}<span class="count">{changes}</span>{/if}
          </button>
          <button role="tab" aria-selected={tab === 'history'} class:on={tab === 'history'} onclick={() => (tab = 'history')}>History</button>
          <button role="tab" aria-selected={tab === 'branches'} class:on={tab === 'branches'} onclick={() => (tab = 'branches')}>
            Branches <span class="count soft">{app.branches.length}</span>
          </button>
        </div>

        <div class="content">
          {#if tab === 'changes'}
            <ChangesView />
          {:else if tab === 'history'}
            <HistoryView />
          {:else}
            <BranchesView />
          {/if}
        </div>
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

  .top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    margin-bottom: 12px;
  }

  h1 {
    margin: 0;
    font-size: var(--fs-xl);
  }

  .small {
    font-size: var(--fs-sm);
  }

  .branch {
    color: var(--accent-text);
    font-weight: 600;
  }

  .tabs {
    display: flex;
    gap: 4px;
    border-bottom: 1px solid var(--line);
    margin-bottom: 14px;
  }

  .tabs button {
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    background: transparent;
    color: var(--muted);
    padding: 7px 12px;
  }

  .tabs button.on {
    color: var(--text);
    border-bottom-color: var(--accent);
  }

  .count {
    margin-left: 4px;
    padding: 0 6px;
    border-radius: 8px;
    font-size: var(--fs-xs);
    background: var(--accent);
    color: var(--accent-ink);
  }

  .count.soft {
    background: var(--panel-3);
    color: var(--muted);
  }

  .banner {
    padding: 9px 12px;
    border-radius: var(--r);
    margin-bottom: 12px;
  }

  .banner.live {
    background: var(--warn-bg);
    border: 1px solid var(--warn-line);
  }

  .banner.info {
    background: var(--info-bg);
    border: 1px solid var(--info-line);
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
