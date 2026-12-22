<script lang="ts">
  // Which button to choose in Live's "Save changes before closing?" prompt
  // during a hand-off: a small copy of Live's prompt with that button marked.
  import { saveAdvice } from './state.svelte'

  let { action, set, compact = false }: { action: string; set: string; compact?: boolean } = $props()

  let advice = $derived(saveAdvice(action))
  let label = $derived(advice.pick === 'save' ? 'Save' : 'Don’t Save')
</script>

<div class="advice" class:compact>
  <p class="lead">
    {#if compact}
      If Live asks <q>Save changes to “{set}”?</q>, choose <b>{label}</b>.
    {:else}
      Live may now ask <q>Save changes to “{set}” before closing?</q> Choose <b>{label}</b>.
    {/if}
  </p>
  <div class="live" aria-hidden="true" title="Live's buttons, for reference: the choice is made in Live">
    <span class="in-live">In Live:</span>
    <span class="btn" class:pick={advice.pick === 'dont'}>Don’t Save</span>
    <span class="gap"></span>
    <span class="btn">Cancel</span>
    <span class="btn" class:pick={advice.pick === 'save'}>Save</span>
  </div>
  <p class="why">{advice.why} Live asks even if you changed nothing; the answer is the same.</p>
  {#if !compact}
    <p class="why"><b>Cancel</b> in Live stops here, and nothing changes.</p>
  {/if}
</div>

<style>
  .advice {
    border: 1px solid var(--info-line);
    background: var(--info-bg);
    border-radius: var(--r);
    padding: 10px 12px;
    margin: 0 0 10px;
  }

  .lead {
    margin: 0 0 8px;
  }

  q {
    quotes: none;
    font-style: italic;
  }

  .live {
    display: flex;
    gap: 6px;
    align-items: center;
    margin: 0 0 8px;
    padding: 6px 8px;
    border: 1px dashed var(--line);
    border-radius: var(--r);
    cursor: default;
    user-select: none;
  }

  .in-live {
    font-size: 12px;
    color: var(--muted);
  }

  .gap {
    flex: 1;
  }

  .btn {
    pointer-events: none;
    font-size: 12px;
    padding: 2px 12px;
    border-radius: 999px;
    border: 1px solid var(--line);
    color: var(--muted);
    white-space: nowrap;
  }

  .btn.pick {
    color: var(--text);
    border-color: var(--accent);
    background: var(--accent-soft);
    font-weight: 600;
    box-shadow: 0 0 0 2px var(--accent-line);
  }

  .btn.pick::after {
    content: ' ← choose this';
    font-weight: 400;
  }

  .why {
    margin: 0;
    font-size: 12px;
    color: var(--muted);
  }

  .why + .why {
    margin-top: 4px;
  }

  .compact .lead {
    margin-bottom: 6px;
  }
</style>
