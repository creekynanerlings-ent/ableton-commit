// The shapes `acm ... --json` gives (R3V's fields), as the API returns them.

export interface Version {
  id: string
  time: string // RFC 3339
  author: string
  message: string // title, blank line, details
  parents: string[]
  made_on?: string
  branches?: string[]
  merged_count?: number
  wip?: boolean
}

export type Weight = 'noise' | 'tidy' | 'mix' | 'sound' | 'arrangement'

export interface Change {
  path: string
  status: 'added' | 'modified' | 'deleted' | 'renamed' | 'untracked'
  from?: string
  edited?: boolean
  set_changes?: string[] // a Live Set's tracks, devices, clips changed, one line each
  weight?: Weight
  live?: string // a set: the Live that last saved it ("Ableton Live 12.4.17")
}

export interface Parked {
  branch: string
  at?: string
  base: string
  files: number
  bytes: number
  since: string
  merged?: boolean
}

export interface Status {
  project: string
  branch: string
  version: string
  on_older_version: boolean
  latest?: string
  changes: Change[]
  parked?: Parked[]
  in_use?: string[]
  busy?: boolean
  recovered?: { action: string; version: string; relinked: string[] }
}

export interface Branch {
  key: string
  name: string
  head: string
  current: boolean
  latest?: Version
}

export interface Conflict {
  key: string
  file: string
  unit: string
  description: string
  can_keep_both: boolean
  hunk?: number
  // One setting inside a track (key …#track:<id>/<setting>), with its value
  // on each side, for people ("-12.0 dB", "On", "edited automation").
  setting?: string
  ours_value?: string
  theirs_value?: string
}

export interface Move {
  branch: string
  to: string
  older: boolean
  relinked: string[]
  parked?: Parked
  restored?: Parked
  waiting?: Parked
}

export interface CommitResult {
  action: string // local | nothing-changed
  saved: Version | null
  from: string
  to: string
}

export interface MergeResult {
  action: string // merged | up-to-date
  saved: Version | null
  merged: string[]
  relinked: string[]
  kept_work?: boolean
}

export interface UndoPreview {
  action: string // undo | nothing
  version: Version
  changes: Change[]
  conflicts: Conflict[]
  message: string
}

export interface UndoResult {
  action: string // undone
  undone: string
  saved: Version
  merged: string[]
  relinked: string[]
  kept_work?: boolean
}

export interface MergePreview {
  action: string
  versions: Version[]
  changes: Change[]
  conflicts: Conflict[]
  message: string
}

export interface DiffFile {
  path: string
  status: string
  from?: string
  kind: string // set | audio | midi | live | other
  set_changes?: string[]
  added?: number
  removed?: number
  hunks?: { lines: { kind: 'same' | 'add' | 'del'; old: number; new: number; text: string }[] }[]
}

export interface Project {
  path: string
  name: string
  missing: boolean
}

export interface Live {
  running: boolean
  open_set?: string // "" none, "?" can't tell, else the set's file name
}

export type Choice = 'ours' | 'theirs' | 'both'

/** The engine moving Live off the set, rewriting the files and opening the
 * set again (an action from the plug-in while Live has the set open). */
export interface HandOff {
  action: string
  state: 'closing' | 'working' | 'reopening' | 'done' | 'failed' | 'cancelled'
  set: string
  message: string
  ok: boolean
  result: { ok: boolean; result?: any; error?: { message: string } } | null
}

/** acm backup: just the set(s) in the project's vc-backups folder, or a
 * project of its own next to this one with every sample copied in. */
export interface BackupResult {
  kind: 'save' | 'collect'
  version: string
  files: string[] // absolute paths of the sets written
  folder?: string // collect: the copy's folder
}

/** What a backup with every sample copies. */
export interface BackupSize {
  version: string
  files: number
  samples: number
  bytes: number
}

/** A backup with every sample, copying in the background. */
export interface BackupJob {
  ref: string
  state: 'copying' | 'done' | 'failed' | 'stopped'
  folder: string
  done: number
  total: number
  samples: number
  message: string
  result: BackupResult | null
}

/** What one version changed, file by file (acm show). */
export interface Shown {
  version: Version
  changes: Change[]
}

/** A version that changed a file (acm log --file), newest first. */
export interface FileVersion {
  version: Version
  status: 'added' | 'modified' | 'deleted' | 'renamed'
  path: string // where the file was in that version
  from?: string // renamed: where it was before
}

/** The project check (acm check): R3V's Inventory. */
export interface ProjectCheck {
  files: number
  bytes: number
  ignored: number // left out by the rules (Live's .asd files, caches)
  ignored_bytes: number
  sets: { path: string; version: string; creator: string; error: string; plugins: { name: string; format: string }[] }[]
  samples: {
    in_project: number
    pack_refs: number
    packs: string[]
    missing: string[]
    external: { path: string; size: number }[]
  }
}
