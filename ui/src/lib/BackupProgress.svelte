<script lang="ts">
  // A collect-all backup copying in the engine: how far it is, with Stop.
  // Shown above the tabs, so it is there again when the plugin's window is
  // opened again part way.
  import { bytes, short } from './format'
  import { app } from './state.svelte'

  let job = $derived(app.backup?.state === 'copying' ? app.backup : null)
  let percent = $derived(job && job.total ? Math.min(100, Math.round((job.done / job.total) * 100)) : 0)
  // (a branch's name, or a version's id)
  let what = $derived(job ? (/^[0-9a-f]{12,}$/.test(job.ref) ? short(job.ref) : job.ref) : '')
  let stopping = $state(false)

  async function stop() {
    stopping = true
    try {
      await app.stopBackup()
    } finally {
      stopping = false
    }
  }
</script>

{#if job}
  <div class="banner backup" role="status">
    <div class="row">
      <span>Backing up <b>{what}</b> with all its samples: {bytes(job.done)} of {bytes(job.total)} ({percent}%)</span>
      <button onclick={stop} disabled={stopping}>Stop</button>
    </div>
    <div class="progress"><div class="bar" style:width="{percent}%"></div></div>
  </div>
{/if}

<style>
  .banner.backup {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 9px 12px;
    border-radius: var(--r);
    margin-bottom: 12px;
    background: var(--info-bg);
    border: 1px solid var(--info-line);
  }

  .row {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .row button {
    margin-left: auto;
  }

  .progress {
    height: 6px;
    border-radius: 3px;
    background: var(--line);
    overflow: hidden;
  }

  .bar {
    height: 100%;
    background: var(--accent);
    transition: width .3s;
  }
</style>
