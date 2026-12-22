<script lang="ts">
  // The files changed since the version the project is on: sets unfold into
  // what changed in them.
  import FileHistory from './FileHistory.svelte'
  import SetChanges from './SetChanges.svelte'
  import { WEIGHT_LABEL } from './format'
  import type { Change } from './types'

  let { changes, ondiscard }: { changes: Change[]; ondiscard?: (c: Change) => void } = $props()
  let open = $state<Record<string, boolean>>({})
  let historyOf = $state('') // the file whose earlier versions show

  const LETTER: Record<string, string> = { added: 'A', modified: 'M', deleted: 'D', renamed: 'R', untracked: 'U' }
</script>

<ul class="changes">
  {#each changes as c (c.path)}
    {@const isSet = !!c.set_changes?.length}
    <li>
      <div class="row">
        <button
          class="ghost toggle"
          disabled={!isSet}
          aria-expanded={isSet ? !!open[c.path] : undefined}
          onclick={() => (open[c.path] = !open[c.path])}
          title={isSet ? 'What changed in the set' : ''}>
          <span class="chev" class:on={open[c.path]}>{isSet ? '›' : ''}</span>
          <span class="letter {c.status}">{LETTER[c.status] ?? '?'}</span>
          <span class="path">
            {#if c.from}<span class="faint">{c.from} → </span>{/if}{c.path}
            {#if c.live}<span class="faint live" title="The Live that last saved it">· saved with {c.live.replace(/^Ableton /, '')}</span>{/if}
          </span>
        </button>
        {#if c.weight}
          <span class="weight {c.weight}" title="The biggest kind of change in the set">{WEIGHT_LABEL[c.weight]}</span>
        {/if}
        {#if c.status !== 'added' && c.status !== 'untracked'}
          <button class="ghost hist" aria-expanded={historyOf === c.path} title="The versions that changed this file"
            onclick={() => (historyOf = historyOf === c.path ? '' : c.path)}>History</button>
        {/if}
        {#if ondiscard}
          <button class="ghost discard" title="Throw this change away" onclick={() => ondiscard(c)}>Discard</button>
        {/if}
      </div>
      {#if isSet && open[c.path]}
        <div class="detail"><SetChanges lines={c.set_changes} /></div>
      {/if}
      {#if historyOf === c.path}
        <FileHistory path={c.from || c.path} />
      {/if}
    </li>
  {/each}
</ul>

<style>
  .live {
    margin-left: 6px;
    font-size: var(--fs-xs);
  }

  .hist {
    font-size: var(--fs-xs);
    padding: 2px 6px;
  }

  .changes {
    list-style: none;
    margin: 0;
    padding: 0;
  }

  li + li {
    border-top: 1px solid var(--line-soft);
  }

  .row {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 4px 6px;
  }

  .toggle {
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    gap: 8px;
    text-align: left;
    padding: 3px 4px;
  }

  .toggle:disabled {
    opacity: 1;
  }

  .chev {
    width: 10px;
    color: var(--faint);
    transition: transform .12s;
  }

  .chev.on {
    transform: rotate(90deg);
  }

  .letter {
    font: 700 var(--fs-xs) var(--mono);
    width: 18px;
    height: 18px;
    display: grid;
    place-items: center;
    border-radius: 4px;
  }

  .added { color: var(--add); background: var(--add-soft); }
  .deleted { color: var(--del); background: var(--del-soft); }
  .modified, .renamed { color: var(--mod); background: var(--mod-soft); }
  .untracked { color: var(--faint); background: var(--panel-3); }

  .path {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .weight {
    font-size: var(--fs-xs);
    padding: 1px 7px;
    border-radius: 10px;
    background: var(--accent-soft);
    color: var(--accent-text);
    white-space: nowrap;
  }

  .weight.noise,
  .weight.tidy {
    background: var(--panel-3);
    color: var(--muted);
  }

  .discard {
    font-size: var(--fs-xs);
    color: var(--faint);
    visibility: hidden;
  }

  .row:hover .discard {
    visibility: visible;
  }

  .detail {
    padding: 2px 10px 10px 46px;
  }
</style>
