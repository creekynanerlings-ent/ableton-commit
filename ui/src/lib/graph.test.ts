import { describe, expect, it } from 'vitest'
import { branchColors, layout, MAX_LANES } from './graph'
import type { Version } from './types'

const v = (id: string, parents: string[], made_on = 'main'): Version =>
  ({ id, parents, made_on, time: '', author: '', message: id })

describe('layout', () => {
  it('draws one straight lane for one branch', () => {
    const g = layout([v('c', ['b']), v('b', ['a']), v('a', [])])
    expect(g.width).toBe(1)
    expect(g.rows.map(r => r.lane)).toEqual([0, 0, 0])
    expect(g.rows[0].up).toEqual([]) // the newest: nothing above
    expect(g.rows[0].down).toEqual([{ from: 0, to: 0, color: 0 }])
    expect(g.rows[1].up).toEqual([{ from: 0, to: 0, color: 0 }])
    expect(g.rows[2].down).toEqual([]) // the first version: nothing below
  })

  it('forks: a branch gets its own lane and joins where it started', () => {
    // idea: i2 → i1 → a; main: m1 → a
    const g = layout([v('i2', ['i1'], 'idea'), v('m1', ['a']), v('i1', ['a'], 'idea'), v('a', [])])
    expect(g.width).toBe(2)
    expect(g.rows.map(r => r.lane)).toEqual([0, 1, 0, 0])
    const idea = branchColors([v('x', [], 'idea')])('idea')
    expect(g.rows[0].color).toBe(idea)
    expect(g.rows[1].color).toBe(0)
    // At a, both lanes come in to its dot.
    expect(g.rows[3].up.map(s => [s.from, s.to]).sort()).toEqual([[0, 0], [1, 0]])
  })

  it('merges: the merged branch comes into the merge version', () => {
    // main: M (merge of m1 and i1) → m1 → a; idea: i1 → a
    const g = layout([v('M', ['m1', 'i1']), v('i1', ['a'], 'idea'), v('m1', ['a']), v('a', [])])
    const [merge] = g.rows
    expect(merge.merge).toBe(true)
    expect(merge.down.map(s => [s.from, s.to])).toEqual([[0, 0], [0, 1]])
    expect(merge.down[1].color).toBe(branchColors([v('x', [], 'idea')])('idea'))
    expect(g.rows[1].lane).toBe(1)
    expect(g.rows[3].up.map(s => s.to)).toEqual([0, 0])
  })

  it('keeps two branches side by side, each in its own color', () => {
    const vs = [v('b2', ['b1'], 'b'), v('a2', ['a1'], 'a'), v('b1', ['r'], 'b'), v('a1', ['r'], 'a'), v('r', [])]
    const g = layout(vs)
    expect(g.rows.map(r => r.lane)).toEqual([0, 1, 0, 1, 0])
    const color = branchColors(vs)
    expect(new Set([color('a'), color('b'), color('main')]).size).toBe(3)
    // a2's row: b's lane runs straight past it.
    expect(g.rows[1].up).toContainEqual({ from: 0, to: 0, color: color('b') })
  })

  it('leaves out parents that are not shown (one branch on its own)', () => {
    const g = layout([v('M', ['m1', 'gone']), v('m1', [])])
    expect(g.rows[0].merge).toBe(false)
    expect(g.width).toBe(1)
  })

  it('draws at most a few lanes', () => {
    const tips = Array.from({ length: 8 }, (_, i) => v('t' + i, ['r'], 'b' + i))
    const g = layout([...tips, v('r', [])])
    expect(g.width).toBe(MAX_LANES)
    expect(Math.max(...g.rows.map(r => r.lane))).toBe(MAX_LANES - 1)
  })
})

describe('branchColors', () => {
  it('gives main the accent and others stable colors by name', () => {
    const c = branchColors([v('1', [], 'zeta'), v('2', [], 'main'), v('3', [], 'alpha')])
    expect(c('main')).toBe(0)
    expect(c('alpha')).toBe(1)
    expect(c('zeta')).toBe(2)
    expect(c('unknown')).toBe(0)
  })
})
