<script lang="ts">
  // Saving a version: a title, and details if you like.
  let {
    disabled = false,
    compact = false,
    oncommit,
  }: { disabled?: boolean; compact?: boolean; oncommit: (title: string, details: string) => Promise<unknown> } = $props()

  let title = $state('')
  let details = $state('')
  let busy = $state(false)

  async function submit(e: Event) {
    e.preventDefault()
    if (!title.trim() || busy || disabled) return
    busy = true
    try {
      await oncommit(title.trim(), details.trim())
      title = ''
      details = ''
    } catch {
      /* (said in a toast; the text stays for another try) */
    } finally {
      busy = false
    }
  }
</script>

<form class="commit" class:compact onsubmit={submit}>
  <input
    aria-label="What changed"
    placeholder={compact ? 'What changed? (Enter to commit)' : 'What changed? e.g. “new drum groove”'}
    bind:value={title}
    disabled={disabled || busy} />
  {#if !compact}
    <textarea aria-label="Details" placeholder="Details (optional)" rows="2" bind:value={details} disabled={disabled || busy}></textarea>
  {/if}
  <button class="primary" type="submit" disabled={disabled || busy || !title.trim()}>
    {busy ? 'Committing…' : 'Commit'}
  </button>
</form>

<style>
  .commit {
    display: grid;
    gap: 8px;
  }

  .commit button {
    justify-self: end;
    min-width: 92px;
  }

  textarea {
    resize: vertical;
  }

  .compact {
    grid-template-columns: 1fr auto;
  }
</style>
