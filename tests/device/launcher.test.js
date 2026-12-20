// The device's launcher (src/abletoncommit/device/acm-launcher.js), with
// Node's own test runner: node --test tests/device/launcher.test.js
'use strict'
const test = require('node:test')
const assert = require('node:assert')
const fs = require('fs')
const os = require('os')
const path = require('path')
const L = require('../../src/abletoncommit/device/acm-launcher.js')

function tmpdir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'acm-device-'))
}

test('the path acm device install wrote comes first', () => {
  const dir = tmpdir()
  fs.writeFileSync(path.join(dir, 'acm-path.json'), JSON.stringify({ acm: '/x/acm' }))
  const c = L.candidates(dir, { ACM_BIN: '/env/acm' }, 'darwin', '/home/yi')
  assert.deepStrictEqual(c.slice(0, 3), ['/x/acm', '/env/acm', path.join('/home/yi', '.local', 'bin', 'acm')])
  assert.ok(c.includes('/opt/homebrew/bin/acm'))
})

test('Windows places', () => {
  const c = L.candidates(tmpdir(), { USERPROFILE: 'C:\\Users\\yi', APPDATA: 'C:\\AppData' }, 'win32', 'C:\\Users\\yi')
  assert.ok(c[0].endsWith(path.join('.local', 'bin', 'acm.exe')))
  assert.ok(c.some(p => p.includes('Scripts')))
})

test('a running server is just shown', async () => {
  const shown = []
  const started = []
  const r = await L.launch({ dir: tmpdir(), isUp: async () => true, start: (...a) => started.push(a), show: u => shown.push(u) })
  assert.strictEqual(r, 'running')
  assert.deepStrictEqual(shown, [L.PAGE])
  assert.strictEqual(started.length, 0)
})

test('starts acm serve, then shows the page once it answers', async () => {
  const dir = tmpdir()
  let up = false
  const started = []
  const shown = []
  const r = await L.launch({
    dir, env: { ACM_BIN: '/bin/acm' }, platform: 'darwin', home: '/nowhere',
    exists: p => p === '/bin/acm',
    isUp: async () => up,
    start: (acm, args) => { started.push([acm, args]); setTimeout(() => (up = true), 30) },
    show: u => shown.push(u), stepMs: 10, waitMs: 1000,
  })
  assert.strictEqual(r, 'started')
  assert.deepStrictEqual(started, [['/bin/acm', ['serve', '--port', '8765']]])
  assert.deepStrictEqual(shown, [L.PAGE])
})

test('no acm: the help page, and why in the console', async () => {
  const dir = tmpdir()
  const logs = []
  const shown = []
  const r = await L.launch({ dir, env: {}, platform: 'darwin', home: '/nowhere', exists: () => false,
    isUp: async () => false, start: () => assert.fail('nothing to start'), show: u => shown.push(u), log: m => logs.push(m) })
  assert.strictEqual(r, 'failed')
  assert.ok(shown[0].startsWith('file://') && shown[0].endsWith('device-help.html'))
  assert.match(logs[0], /acm not found/)
})

test('a server that never answers: the help page', async () => {
  const shown = []
  const r = await L.launch({ dir: tmpdir(), env: { ACM_BIN: '/bin/acm' }, platform: 'darwin', home: '/x',
    exists: () => true, isUp: async () => false, start: () => {}, show: u => shown.push(u), stepMs: 5, waitMs: 20 })
  assert.strictEqual(r, 'failed')
  assert.ok(shown[0].endsWith('device-help.html'))
})

test('answering: a real request to a port with nothing on it', async () => {
  const fake = (opts, cb) => {
    const handlers = {}
    setTimeout(() => handlers.error && handlers.error(new Error('ECONNREFUSED')), 1)
    return { on: (ev, f) => { handlers[ev] = f }, destroy() {} }
  }
  assert.strictEqual(await L.answering(fake), false)
  const ok = (opts, cb) => { setTimeout(() => cb({ statusCode: 200, resume() {} }), 1); return { on() {}, destroy() {} } }
  assert.strictEqual(await L.answering(ok), true)
})
