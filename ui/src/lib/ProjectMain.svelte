<script lang="ts">
  // One project: its header, what Live has open, and the Changes, History
  // and Branches tabs. The app shows it beside the project list; the plugin
  // shows it alone.
  import BackupProgress from './BackupProgress.svelte'
  import BranchesView from './BranchesView.svelte'
  import ChangesView from './ChangesView.svelte'
  import HistoryView from './HistoryView.svelte'
  import LiveHandOff from './LiveHandOff.svelte'
  import OlderVersionNotice from './OlderVersionNotice.svelte'
  import ProjectCheck from './ProjectCheck.svelte'
  import { short } from './format'
  import { app } from './state.svelte'
  import { bridge } from './bridge'

  let { onchange }: { onchange?: () => void } = $props()

  type Tab = 'changes' | 'history' | 'branches'
  const askedTab = new URLSearchParams(location.search).get('tab')
  let tab = $state<Tab>(askedTab === 'history' || askedTab === 'branches' ? askedTab : 'changes')
  let changes = $derived(app.status?.changes.length ?? 0)
  let checking = $state(false)
</script>

<header class="top">
  <div>
    <h1>{app.current?.name ?? app.status?.project ?? ''}</h1>
    <div class="faint small">
      on <span class="branch">{app.branch}</span>
      {#if app.status?.version} · version {short(app.status.version)}{/if}
      {#if app.status?.on_older_version}<span class="past-tag">older version</span>{/if}
      {#if app.loading} · reading…{/if}
      {#if app.working && !app.asking} · {app.working}…{/if}
    </div>
  </div>
  <div class="actions">
    {#if onchange}<button class="ghost" onclick={onchange}>Change project…</button>{/if}
    <button class="ghost" onclick={() => (checking = true)}
      title="The sets, the Live that saved them, their plugins, and where the samples are">Project check</button>
    <button class="ghost" onclick={() => app.refresh()} title="Read the project again">↻ Refresh</button>
  </div>
</header>

{#if app.error?.code === 'unreachable'}
  <div class="banner error">
    {app.reviving ? 'Starting Ableton Commit again…' : app.error.message}
  </div>
{:else if app.error}
  <div class="banner error">{app.error.message}</div>
{/if}
<LiveHandOff />
<BackupProgress />
{#if app.liveBlocks}
  <div class="banner live">
    {app.liveBlocks === '?'
      ? 'Ableton Live is running. Save and close the set before switching, going back or merging: Live would save over the files.'
      : bridge.present
        ? `${app.liveBlocks.replace(/\.als$/i, '')} is open in Live: switching, going back or merging closes it for a moment and opens it again.`
        : `${app.liveBlocks} is open in Live. Save and close it before switching, going back or merging.`}
  </div>
{/if}
{#if app.status?.recovered}
  <div class="banner info">A switch that stopped half-way was put back: your files are as version {short(app.status.recovered.version)}.</div>
{/if}

{#if app.status?.on_older_version}
  <div class="older-slot"><OlderVersionNotice /></div>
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

{#if checking}
  <ProjectCheck onclose={() => (checking = false)} />
{/if}

<style>
  .top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    margin-bottom: 12px;
  }

  .actions {
    display: flex;
    gap: 4px;
  }

  h1 {
    margin: 0;
    font-size: var(--fs-xl);
  }

  .small {
    font-size: var(--fs-sm);
  }

  .older-slot {
    margin-bottom: 12px;
  }

  .past-tag {
    margin-left: 6px;
    padding: 1px 7px;
    border-radius: 8px;
    font-size: var(--fs-xs);
    color: var(--warn);
    background: var(--warn-bg);
    border: 1px solid var(--warn-line);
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

  .banner.error {
    background: var(--danger-bg);
    border: 1px solid var(--danger-line);
  }

  .banner.info {
    background: var(--info-bg);
    border: 1px solid var(--info-line);
  }
</style>
