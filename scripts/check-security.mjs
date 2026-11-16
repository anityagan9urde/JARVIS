// Static security checks on the built page and the desktop shell.
// Run after `npm run build`: npm run check:security
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const problems = []

const pagePath = join(root, 'dist', 'index.html')
if (!existsSync(pagePath)) {
  problems.push('dist/index.html is missing. Run npm run build first.')
} else {
  const page = readFileSync(pagePath, 'utf8')
  const policy = /http-equiv="Content-Security-Policy"\s+content="([^"]*)"/.exec(page)?.[1]
  if (!policy) problems.push('The built page has no Content-Security-Policy.')
  else {
    if (policy.includes("'unsafe-eval'")) problems.push("The built page's policy allows 'unsafe-eval'.")
    if (/\bwss?:/.test(policy)) problems.push("The built page's policy allows a websocket source.")
    if (/https?:\/\//.test(policy)) problems.push("The built page's policy allows a remote source.")
    if (!policy.includes("default-src 'self'")) problems.push("The built page's policy does not default to 'self'.")
  }
}

const shell = readFileSync(join(root, 'desktop', 'main.cjs'), 'utf8')
if (/BACKEND_PORT\s*=\s*\d+/.test(shell)) problems.push('desktop/main.cjs uses a fixed worker port.')
if (!shell.includes("'--host', '127.0.0.1'")) problems.push('desktop/main.cjs does not bind the worker to 127.0.0.1.')
if (/0\.0\.0\.0/.test(shell)) problems.push('desktop/main.cjs mentions 0.0.0.0.')
for (const setting of ['contextIsolation: true', 'nodeIntegration: false', 'sandbox: true']) {
  if (!shell.includes(setting)) problems.push('desktop/main.cjs is missing ' + setting + '.')
}
if (!shell.includes('JARVIS_AUTH_TOKEN: token')) problems.push('desktop/main.cjs does not pass an auth token to the worker.')

if (problems.length) {
  for (const problem of problems) console.error('FAIL  ' + problem)
  process.exit(1)
}
console.log('Security checks passed.')
