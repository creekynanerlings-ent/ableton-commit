// Small helpers the views share.

import type { Change, Version, Weight } from './types'

export const short = (id: string): string => (id || '').slice(0, 8)

/** A version's title: its message's first line. */
export const title = (message: string): string => (message || '').split('\n', 1)[0].trim()

/** A version's details: the message after its title, blank lines around it left out. */
export function details(message: string): string {
  const i = (message || '').indexOf('\n')
  return i < 0 ? '' : message.slice(i + 1).replace(/^[\r\n]+|[\r\n]+$/g, '')
}

/** "just now", "5 min ago", "3 h ago", "yesterday", else the date. */
export function ago(time: string, now: Date = new Date()): string {
  const t = new Date(time)
  if (isNaN(t.getTime())) return time
  const s = Math.round((now.getTime() - t.getTime()) / 1000)
  if (s < 45) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  // By the calendar here, not by 24 h periods: two days ago at 5 PM is not
  // "yesterday" at 10 AM.
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  if (Math.round((day(now) - day(t)) / 86400000) === 1) return 'yesterday'
  return t.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

export const WEIGHT_LABEL: Record<Weight, string> = {
  noise: 'plugin state',
  tidy: 'tidy',
  mix: 'mix',
  sound: 'sound',
  arrangement: 'arrangement',
}

/** How many files changed, said plainly. */
export function changeSummary(changes: Change[]): string {
  const n = changes.length
  if (n === 0) return 'No changes'
  const sets = changes.filter(c => c.path.toLowerCase().endsWith('.als')).length
  const what = n === 1 ? '1 file changed' : `${n} files changed`
  return sets ? `${what} · ${sets === 1 ? '1 set' : `${sets} sets`}` : what
}

/** A set's change lines grouped: a track line with its details under it. */
export function groupSetChanges(lines: string[]): { head: string; details: string[] }[] {
  const out: { head: string; details: string[] }[] = []
  for (const l of lines) {
    if (l.startsWith('    ') && out.length) out[out.length - 1].details.push(l.trim())
    else out.push({ head: l, details: [] })
  }
  return out
}

/** The mark of a change line: + added, - removed, ~ changed. */
export function mark(line: string): 'add' | 'del' | 'mod' {
  const c = line.trimStart()[0]
  return c === '+' ? 'add' : c === '-' ? 'del' : 'mod'
}

export const isMerge = (v: Version): boolean => v.parents.length > 1

/** A size for people: "740 KB", "3.7 GB". */
export function bytes(n: number): string {
  const units = ['bytes', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  while (n >= 1000 && i < units.length - 1) {
    n /= 1000
    i++
  }
  return i === 0 ? `${n} bytes` : `${n < 10 ? n.toFixed(1) : Math.round(n)} ${units[i]}`
}
