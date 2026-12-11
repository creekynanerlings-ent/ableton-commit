<script lang="ts">
  import { app } from './state.svelte'
</script>

<div class="toasts" role="status" aria-live="polite">
  {#each app.toasts as t (t.id)}
    <div class="toast {t.kind}">
      <div>
        <div>{t.text}</div>
        {#if t.hint}<div class="hint">{t.hint}</div>{/if}
      </div>
      <button class="ghost" aria-label="Dismiss" onclick={() => app.dismiss(t.id)}>×</button>
    </div>
  {/each}
</div>

<style>
  .toasts {
    position: fixed;
    right: 14px;
    bottom: 14px;
    display: grid;
    gap: 8px;
    z-index: 50;
    max-width: min(420px, calc(100vw - 28px));
  }

  .toast {
    display: flex;
    gap: 10px;
    align-items: flex-start;
    padding: 10px 10px 10px 14px;
    border-radius: var(--r);
    background: var(--panel-2);
    border: 1px solid var(--line);
    box-shadow: var(--shadow);
    white-space: pre-line;
  }

  .toast.ok { border-left: 3px solid var(--ok); }
  .toast.error { border-left: 3px solid var(--danger); }
  .toast.info { border-left: 3px solid var(--accent); }

  .hint {
    margin-top: 4px;
    color: var(--muted);
    font-size: var(--fs-sm);
  }

  .toast button {
    padding: 0 6px;
    font-size: 16px;
    line-height: 1;
  }
</style>
