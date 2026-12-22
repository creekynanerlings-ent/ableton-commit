<script lang="ts">
  // Backing up a version as a Live Set: just the .als in the project's
  // vc-backups folder, or a project of its own next to this one with every
  // sample copied in (Live's Collect All and Save). Nothing in the project
  // changes, so Live can keep the song open.
  import { api } from './api'
  import { bytes, short, title } from './format'
  import { app, AppState } from './state.svelte'
  import type { BackupResult, BackupSize } from './types'

  let {
    ref,
    id,
    message,
    branch,
    onclose,
  }: { ref: string; id: string; message: string; branch: string; onclose: () => void } = $props()

  let kind = $state<'save' | 'collect'>('save')
  let openAfter = $state(false)
  let busy = $state(false)
  let size = $state<BackupSize | null>(null)

  // A synced folder (Google Drive, Dropbox, iCloud) uploads all of it too.
  const BIG = 1e9

  $effect(() => {
    api.backupSize(app.project, ref).then(s => (size = s), () => {})
  })

  async function backUp() {
    busy = true
    try {
      if (kind === 'save') {
        const r = await app.act('Backing up', () => api.backup(app.project, ref, false) as Promise<BackupResult>,
          AppState.backupNote)
        if (r) {
          if (openAfter) await app.openBackup(r)
          onclose()
        }
        return
      }
      // (it goes on in the engine; the banner above the tabs shows how far)
      await app.startBackup(ref, openAfter)
      onclose()
    } catch (e) {
      app.toast('error', (e as Error).message)
    } finally {
      busy = false
    }
  }
</script>

<div class="backdrop" role="presentation" onclick={() => !busy && onclose()}></div>
<div class="dialog" role="dialog" aria-modal="true" aria-label="Back up {title(message) || short(id)}">
  <h2>Back up <span class="accent">{short(id)}</span> · {title(message)}</h2>
  <p class="muted small">On {branch}. Saves it as a Live Set you can open any time; your project doesn't change.</p>

  <div class="kinds" role="radiogroup" aria-label="What to save">
    <button role="radio" aria-checked={kind === 'save'} class:picked={kind === 'save'} onclick={() => (kind = 'save')}>
      <b>Just save the set</b>
      <span>One .als in this project's <b>vc-backups</b> folder. It uses the project's samples, so it stays small.</span>
    </button>
    <button role="radio" aria-checked={kind === 'collect'} class:picked={kind === 'collect'} onclick={() => (kind = 'collect')}>
      <b>Save and collect all</b>
      <span>A project of its own next to this one, with every sample copied in, like Live's <i>Collect All and Save</i>.
        You can move it, share it, or open it on another computer.</span>
      {#if size}
        <span class="size">Copies {size.samples} sample{size.samples === 1 ? '' : 's'} · about {bytes(size.bytes)}</span>
      {/if}
    </button>
  </div>
  {#if kind === 'collect' && size && size.bytes >= BIG}
    <p class="muted small big">
      That's a lot to copy: it can take a while, and into a folder Google Drive, Dropbox or iCloud syncs, all of it is
      uploaded too. You can stop it part way; nothing is left behind.
    </p>
  {/if}

  <label class="open">
    <input type="checkbox" bind:checked={openAfter} />
    Open it in Live afterwards
  </label>
  {#if openAfter}
    <p class="muted small note">Live closes the song you have open to open the backup. If Live asks to save it, choose <b>Save</b>.</p>
  {/if}

  {#if kind === 'collect'}
    <p class="muted small">It copies in the background: you can close this and keep working. A bar above the tabs shows
      how far it is, with <b>Stop</b>.</p>
  {/if}

  <div class="buttons">
    <button onclick={onclose} disabled={busy}>Cancel</button>
    <button class="primary" disabled={busy || app.backup?.state === 'copying'} onclick={backUp}
      title={app.backup?.state === 'copying' ? 'Another backup of this project is copying' : undefined}
      >{busy ? 'Backing up…' : 'Back up'}</button>
  </div>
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
    margin: 0 0 4px;
    font-size: var(--fs-lg);
  }

  .accent {
    color: var(--accent-text);
  }

  .small {
    font-size: var(--fs-sm);
    margin: 0;
  }

  .kinds {
    display: grid;
    gap: 8px;
    margin: 14px 0 12px;
  }

  .kinds button {
    display: grid;
    gap: 3px;
    text-align: left;
    padding: 10px 12px;
    border: 1px solid var(--line);
    border-radius: var(--r);
    background: transparent;
  }

  .kinds button span {
    color: var(--muted);
    font-size: var(--fs-sm);
    font-weight: 400;
  }

  .kinds button.picked {
    border-color: var(--accent);
    background: var(--accent-soft);
    box-shadow: 0 0 0 1px var(--accent-line);
  }

  .size {
    color: var(--text) !important;
    margin-top: 2px;
  }

  .big {
    margin: -4px 0 12px;
    color: var(--warn);
  }

  .open {
    display: flex;
    gap: 8px;
    align-items: center;
  }

  .note {
    margin-top: 6px;
  }

  .buttons {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 14px;
  }
</style>
