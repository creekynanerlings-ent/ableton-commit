<script lang="ts">
  // A Live Set's changes as R3V words them: a line per track (added,
  // removed, changed) with what changed in it underneath.
  import { groupSetChanges, mark } from './format'

  let { lines = [] }: { lines?: string[] } = $props()
  let groups = $derived(groupSetChanges(lines))
</script>

<ul class="set">
  {#each groups as g}
    <li>
      <span class="line {mark(g.head)}">{g.head.replace(/^[+~-]\s/, '')}</span>
      {#if g.details.length}
        <ul>
          {#each g.details as d}
            <li class="line {mark(d)}">{d}</li>
          {/each}
        </ul>
      {/if}
    </li>
  {/each}
</ul>

<style>
  .set,
  .set ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }

  .set > li {
    padding: 3px 0;
  }

  .set ul {
    padding-left: 16px;
    border-left: 1px solid var(--line);
    margin: 3px 0 2px 5px;
  }

  .line {
    font-size: var(--fs-sm);
  }

  .line::before {
    display: inline-block;
    width: 14px;
    font-weight: 700;
  }

  .add::before {
    content: "+";
    color: var(--add);
  }

  .del::before {
    content: "−";
    color: var(--del);
  }

  .mod::before {
    content: "•";
    color: var(--mod);
  }
</style>
