// Static security checks on the built pages and the desktop shell.
// Run after `npm run build`: npm run check:security
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const problems = []

for (const name of ['index.html', 'eye.html']) {
  const pagePath = join(root, 'dist', name)
  if (!existsSync(pagePath)) {
    problems.push('dist/' + name + ' is missing. Run npm run build first.')
    continue
  }
  const page = readFileSync(pagePath, 'utf8')
  const policy = /http-equiv="Content-Security-Policy"\s+content="([^"]*)"/.exec(page)?.[1]
  if (!policy) {
    problems.push(name + ' has no Content-Security-Policy.')
    continue
  }
  if (policy.includes("'unsafe-eval'")) problems.push(name + ": the policy allows 'unsafe-eval'.")
  if (/\bwss?:/.test(policy)) problems.push(name + ': the policy allows a websocket source.')
  if (/https?:\/\//.test(policy)) problems.push(name + ': the policy allows a remote source.')
  if (!policy.includes("default-src 'self'")) problems.push(name + ": the policy does not default to 'self'.")
}

const shell = readFileSync(join(root, 'desktop', 'main.cjs'), 'utf8')
if (/BACKEND_PORT\s*=\s*\d+/.test(shell)) problems.push('desktop/main.cjs uses a fixed worker port.')
if (!shell.includes("'--host', '127.0.0.1'")) problems.push('desktop/main.cjs does not bind the worker to 127.0.0.1.')
if (/0\.0\.0\.0/.test(shell)) problems.push('desktop/main.cjs mentions 0.0.0.0.')
if (!shell.includes('JARVIS_AUTH_TOKEN: token')) problems.push('desktop/main.cjs does not pass an auth token to the worker.')

for (const file of ['main.cjs', 'eye.cjs']) {
  const source = readFileSync(join(root, 'desktop', file), 'utf8')
  for (const setting of ['contextIsolation: true', 'nodeIntegration: false', 'sandbox: true']) {
    if (!source.includes(setting)) problems.push('desktop/' + file + ' is missing ' + setting + '.')
  }
}

// The corner eye must stay cut off from the worker and from every device.
const eyeBridge = readFileSync(join(root, 'desktop', 'eyePreload.cjs'), 'utf8')
for (const forbidden of ['jarvis:request', 'grant-media', 'capture', 'invoke(']) {
  if (eyeBridge.includes(forbidden)) problems.push('desktop/eyePreload.cjs must not expose ' + forbidden + '.')
}

if (problems.length) {
  for (const problem of problems) console.error('FAIL  ' + problem)
  process.exit(1)
}
console.log('Security checks passed.')
