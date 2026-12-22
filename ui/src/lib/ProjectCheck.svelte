<script lang="ts">
  // The project check (R3V's Inventory): the sets, the Live that saved each
  // and the plugins it uses, and where the samples are, missing ones first.
  // It only reads the folder: nothing changes.
  import { api } from './api'
  import { bytes } from './format'
  import { app } from './state.svelte'
  import type { ProjectCheck } from './types'

  let { onclose }: { onclose: () => void } = $props()

  let check = $state<ProjectCheck | null>(null)
  let failed = $state('')

  $effect(() => {
    api.check(app.project).then(c => (check = c), e => (failed = (e as Error).message))
  })

  const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`
  const fileName = (p: string) => p.split(/[\\/]/).pop()
</script>

<div class="backdrop" role="presentation" onclick={onclose}></div>
<div class="dialog" role="dialog" aria-modal="true" aria-label="Project check">
  <h2>Project check</h2>
  {#if failed}
    <p class="error">{failed}</p>
  {:else if !check}
    <p class="muted">Looking through the project…</p>
  {:else}
    {@const s = check.samples}
    <p class="muted small">
      {plural(check.files, 'file')} kept in versions ({bytes(check.bytes)}){#if check.ignored}; {plural(check.ignored, 'file')}
      left out ({bytes(check.ignored_bytes)}): Live's analysis files and caches{/if}.
    </p>

    {#if s.missing.length}
      <section class="missing" role="alert">
        <h3>{plural(s.missing.length, 'sample')} missing</h3>
        <p class="small">Your sets use these, but they aren't where the sets say. In Live, use
          <b>File › Manage Files</b> to find them.</p>
        <ul>{#each s.missing as m}<li title={m}>{fileName(m)} <span class="faint">{m}</span></li>{/each}</ul>
      </section>
    {/if}

    <section>
      <h3>Sets</h3>
      {#each check.sets as set (set.path)}
        <div class="set">
          <div><b>{set.path}</b>
            {#if set.error}<span class="error"> can't be read: {set.error}</span>
            {:else}<span class="faint"> · saved with {(set.creator || 'Live ' + set.version).replace(/^Ableton /, '')}</span>{/if}
          </div>
          {#if set.plugins.length}
            <div class="plugins">
              {#each set.plugins as p}<span class="plugin">{p.name} <span class="faint">{p.format}</span></span>{/each}
            </div>
          {:else if !set.error}
            <div class="faint small">No third-party plugins: only Live's own devices.</div>
          {/if}
        </div>
      {:else}
        <p class="muted small">No Live Sets in this project.</p>
      {/each}
    </section>

    <section>
      <h3>Samples</h3>
      <ul class="counts">
        <li><b>{s.in_project}</b> in the project folder</li>
        <li><b>{s.external.length}</b> outside it ({bytes(s.external.reduce((n, e) => n + e.size, 0))}): kept with
          your versions, so they come back even if moved</li>
        <li><b>{s.pack_refs}</b> from {plural(s.packs.length, 'Live pack')}{#if s.packs.length}: {s.packs.join(', ')}{/if}
          <span class="faint">(not kept: every computer with Live has its packs)</span></li>
      </ul>
    </section>
  {/if}
  <div class="buttons"><button onclick={onclose}>Close</button></div>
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
    width: min(560px, calc(100vw - 24px));
    max-height: 84vh;
    overflow: auto;
    background: var(--panel);
    border: 1px solid var(--line-strong);
    border-radius: var(--r-lg);
    box-shadow: var(--shadow);
    padding: 16px 18px;
  }

  h2 {
    margin: 0 0 6px;
    font-size: var(--fs-lg);
  }

  h3 {
    margin: 14px 0 6px;
    font-size: var(--fs-md, 1rem);
  }

  .small {
    font-size: var(--fs-sm);
    margin: 0;
  }

  .error {
    color: var(--del);
  }

  .missing {
    margin-top: 12px;
    padding: 8px 12px;
    border-radius: var(--r);
    background: var(--danger-bg);
    border: 1px solid var(--danger-line);
  }

  .missing h3 {
    margin-top: 0;
  }

  ul {
    margin: 6px 0 0;
    padding-left: 18px;
    font-size: var(--fs-sm);
  }

  .missing li .faint {
    display: block;
    overflow-wrap: anywhere;
    font-size: var(--fs-xs);
  }

  .set + .set {
    margin-top: 8px;
  }

  .plugins {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin-top: 4px;
  }

  .plugin {
    font-size: var(--fs-xs);
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--accent-soft);
    border: 1px solid var(--accent-line);
  }

  .counts li + li {
    margin-top: 4px;
  }

  .buttons {
    display: flex;
    justify-content: flex-end;
    margin-top: 14px;
  }
</style>
