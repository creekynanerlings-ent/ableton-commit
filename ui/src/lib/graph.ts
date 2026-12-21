// The branch tree beside History: which lane each version sits in and the
// lines into and out of its row, as `git log --graph` draws it, newest first.
import type { Version } from './types'

export const LANES = 8 // colors (--lane-0 … --lane-7)
export const MAX_LANES = 5 // drawn side by side; more share the last one

export interface Seg {
  from: number // lane at the row's top (or the dot), to lane at the dot (or the bottom)
  to: number
  color: number
}

export interface Row {
  lane: number
  color: number
  merge: boolean // more than one parent shown
  up: Seg[] // top edge → dot (or straight through)
  down: Seg[] // dot (or straight through) → bottom edge
}

export interface Graph {
  rows: Row[]
  width: number // lanes used (at most MAX_LANES)
}

/** A branch's color: main the accent, others by name (stable between loads). */
export function branchColors(versions: Version[]): (branch: string) => number {
  const names = [...new Set(versions.map(v => v.made_on || 'main'))].filter(n => n !== 'main').sort()
  return b => {
    const i = names.indexOf(b)
    return i < 0 ? 0 : 1 + (i % (LANES - 1))
  }
}

export function layout(versions: Version[]): Graph {
  const shown = new Set(versions.map(v => v.id))
  const byId = new Map(versions.map(v => [v.id, v]))
  const color = branchColors(versions)
  const colorOf = (id: string) => color(byId.get(id)?.made_on || 'main')
  const clamp = (k: number) => Math.min(k, MAX_LANES - 1)

  let lanes: (string | null)[] = [] // the version each lane waits for
  let colors: number[] = []
  let width = 1
  const rows: Row[] = []

  const free = () => {
    const k = lanes.indexOf(null)
    return k >= 0 ? k : lanes.length
  }

  for (const v of versions) {
    const waiting = lanes.flatMap((id, k) => (id === v.id ? [k] : []))
    const lane = waiting.length ? waiting[0] : free()
    const c = color(v.made_on || 'main')
    const up: Seg[] = []
    lanes.forEach((id, k) => {
      if (id !== null) up.push({ from: clamp(k), to: clamp(id === v.id ? lane : k), color: colors[k] })
    })
    for (const k of waiting) lanes[k] = null

    const parents = (v.parents || []).filter(p => shown.has(p))
    const down: Seg[] = []
    const set = (k: number, id: string, col: number) => {
      lanes[k] = id
      colors[k] = col
    }
    if (parents.length) set(lane, parents[0], c)
    else if (lane < lanes.length) lanes[lane] = null
    const out = parents.length ? [lane] : []
    for (const p of parents.slice(1)) {
      const k = lanes.indexOf(p)
      if (k >= 0) {
        out.push(k)
      } else {
        const f = free()
        set(f, p, colorOf(p))
        out.push(f)
      }
    }
    lanes.forEach((id, k) => {
      if (id === null) return
      if (out.includes(k)) down.push({ from: clamp(lane), to: clamp(k), color: k === lane ? c : colors[k] })
      if (!out.includes(k) || (k !== lane && waitingBefore(up, k))) down.push({ from: clamp(k), to: clamp(k), color: colors[k] })
    })
    while (lanes.length && lanes[lanes.length - 1] === null) {
      lanes.pop()
      colors.pop()
    }
    width = Math.max(width, Math.min(MAX_LANES, Math.max(lane + 1, lanes.length)))
    rows.push({ lane: clamp(lane), color: c, merge: parents.length > 1, up, down })
  }
  return { rows, width }
}

// A lane that already ran through this row from above (and a merge joins it).
function waitingBefore(up: Seg[], k: number): boolean {
  return up.some(s => s.from === k && s.to === k)
}
