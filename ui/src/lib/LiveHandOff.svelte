<script lang="ts">
  // In the plug-in, an action that rewrites the project's files while Live has
  // its set open: ask first (Live will close the set and open it again), then
  // show the hand-off until the set closes (the plug-in's window goes with it).
  import SaveAdvice from './SaveAdvice.svelte'
  import { app } from './state.svelte'

  const steps: Record<string, string> = {
    closing: 'Waiting for Live to close the set…',
    working: 'Rewriting the project’s files…',
    reopening: 'Opening the set again in Live…',
  }
</script>

{#if app.asking}
  <div class="scrim" role="presentation">
    <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="handoff-title">
      <h2 id="handoff-title">{app.asking.what}: Live closes “{app.asking.set}” for a moment</h2>
      <p>
        Live has the set open and would save over the files, so Live closes it, Ableton Commit does this, and Live
        opens the set again. Playback stops.
      </p>
      <SaveAdvice action={app.asking.action} set={app.asking.set} />
      <div class="buttons">
        <button class="ghost" onclick={() => app.asking?.answer(false)}>Cancel</button>
        <button class="primary" onclick={() => app.asking?.answer(true)}>Continue</button>
      </div>
    </div>
  </div>
{/if}

{#if app.handoff}
  <div class="banner handoff" role="status">
    <div class="row">
      <span>{steps[app.handoff.state] ?? 'Working…'}</span>
      {#if app.handoff.state === 'closing'}
        <span class="muted small">Chose Cancel in Live?</span>
        <button class="ghost" onclick={() => app.stopHandOff()}>Stop</button>
      {/if}
    </div>
    {#if app.handoff.state === 'closing'}
      <SaveAdvice compact action={app.handoff.action} set={(app.handoff.set || 'the set').replace(/\.als$/i, '')} />
    {/if}
  </div>
{/if}

<style>
  .scrim {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.5);
    display: grid;
    place-items: center;
    z-index: 40;
  }

  .dialog {
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--r);
    padding: 18px 20px;
    max-width: 460px;
    box-shadow: var(--shadow);
  }

  h2 {
    font-size: 15px;
    margin: 0 0 10px;
  }

  p {
    margin: 0 0 10px;
  }

  .buttons {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 14px;
  }

  .banner.handoff {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 9px 12px;
    border-radius: var(--r);
    margin-bottom: 12px;
    background: var(--info-bg);
    border: 1px solid var(--info-line);
  }

  .banner.handoff .row {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .banner.handoff button {
    margin-left: auto;
  }

  .banner.handoff :global(.advice) {
    margin: 0;
    background: var(--panel);
  }
</style>
