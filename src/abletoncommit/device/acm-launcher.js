// Ableton Commit's device: starts the app's server (acm serve) when it
// isn't running, then shows its page in the device (jweb, through this
// script's first outlet: "url ...").
//
// Run by Max's node.script in the device; the logic is in launch() so it
// can be tested with plain Node (node --test).

'use strict'

const fs = require('fs')
const http = require('http')
const os = require('os')
const path = require('path')
const { spawn } = require('child_process')

const PORT = 8765
const PAGE = `http://127.0.0.1:${PORT}/?view=device`

/** Where acm may be: what `acm device install` wrote beside the device,
 * ACM_BIN, then the usual places (Live doesn't run with your shell's PATH). */
function candidates(dir, env = process.env, platform = process.platform, home = os.homedir()) {
  const out = []
  try {
    const saved = JSON.parse(fs.readFileSync(path.join(dir, 'acm-path.json'), 'utf8'))
    if (saved && saved.acm) out.push(saved.acm)
  } catch (_) { /* not installed by acm device install */ }
  if (env.ACM_BIN) out.push(env.ACM_BIN)
  if (platform === 'win32') {
    const profile = env.USERPROFILE || home
    out.push(path.join(profile, '.local', 'bin', 'acm.exe'))
    if (env.APPDATA) out.push(path.join(env.APPDATA, 'Python', 'Scripts', 'acm.exe'))
  } else {
    out.push(path.join(home, '.local', 'bin', 'acm'), '/opt/homebrew/bin/acm', '/usr/local/bin/acm')
  }
  return out
}

/** Whether the server answers (GET /api/version). */
function answering(get = http.get) {
  return new Promise(resolve => {
    const req = get({ host: '127.0.0.1', port: PORT, path: '/api/version', timeout: 1500,
      headers: { Host: `127.0.0.1:${PORT}` } }, res => {
      res.resume()
      resolve(res.statusCode === 200)
    })
    req.on('error', () => resolve(false))
    req.on('timeout', () => { req.destroy(); resolve(false) })
  })
}

const sleep = ms => new Promise(r => setTimeout(r, ms))

/**
 * Makes sure the server runs and tells the page to show it.
 * deps: { dir, exists, isUp, start, show, log, waitMs, stepMs }
 * Returns "running" (it was), "started", or "failed".
 */
async function launch(deps) {
  const { dir, exists = fs.existsSync, isUp = answering, start, show, log = () => {} } = deps
  const waitMs = deps.waitMs ?? 20000
  const stepMs = deps.stepMs ?? 400
  if (await isUp()) {
    show(PAGE)
    return 'running'
  }
  const acm = candidates(dir, deps.env, deps.platform, deps.home).find(p => exists(p))
  if (!acm) {
    log('Ableton Commit: acm not found. Run `acm device install` again, or set ACM_BIN.')
    show(helpPage(dir))
    return 'failed'
  }
  log(`Ableton Commit: starting ${acm} serve`)
  start(acm, ['serve', '--port', String(PORT)])
  for (let waited = 0; waited < waitMs; waited += stepMs) {
    await sleep(stepMs)
    if (await isUp()) {
      show(PAGE)
      return 'started'
    }
  }
  log('Ableton Commit: the server did not start (is port 8765 taken?)')
  show(helpPage(dir))
  return 'failed'
}

function helpPage(dir) {
  return 'file://' + path.join(dir, 'device-help.html').split(path.sep).join('/')
}

/** Starts acm serve on its own: it outlives this script (and Live). */
function startDetached(acm, args) {
  const child = spawn(acm, args, { detached: true, stdio: 'ignore', windowsHide: true })
  child.on('error', () => {})
  child.unref()
}

module.exports = { candidates, answering, launch, helpPage, PAGE, PORT }

// In Max: run once the device loads, and again on "start".
if (require.main === module) {
  let maxApi = null
  try {
    maxApi = require('max-api')
  } catch (_) { /* plain Node */ }
  if (maxApi) {
    const run = () => launch({
      dir: __dirname,
      start: startDetached,
      show: url => maxApi.outlet('url', url),
      log: msg => maxApi.post(msg),
    })
    maxApi.addHandler('start', run)
    run()
  }
}
