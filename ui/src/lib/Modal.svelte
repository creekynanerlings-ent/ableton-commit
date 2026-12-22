<script lang="ts">
  // A dialog over the page: the dimmed backdrop (a click on it closes,
  // unless closable is off) and the panel, with what's given inside.
  import type { Snippet } from 'svelte'

  let {
    label,
    onclose,
    width = 560,
    closable = true,
    children,
  }: { label: string; onclose: () => void; width?: number; closable?: boolean; children: Snippet } = $props()
</script>

<div class="backdrop" role="presentation" onclick={() => closable && onclose()}></div>
<div class="dialog" role="dialog" aria-modal="true" aria-label={label} style:--width="{width}px">
  {@render children()}
</div>

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    background: rgba(5, 0, 15, .55);
    z-index: 30;
  }

  .dialog {
    position: fixed;
    z-index: 31;
    left: 50%;
    top: 8vh;
    transform: translateX(-50%);
    width: min(var(--width), calc(100vw - 24px));
    max-height: 84vh;
    overflow: auto;
    background: var(--panel);
    border: 1px solid var(--line-strong);
    border-radius: var(--r-lg);
    box-shadow: var(--shadow);
    padding: 16px 18px;
  }
</style>
