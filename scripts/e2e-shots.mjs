// Takes screenshots of the real app in each state, so the interface can be looked at and critiqued.
// Uses a throwaway data folder and the real local model.
//
// Usage: npm run build && node scripts/e2e-shots.mjs [output-folder]
import { spawn } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const electron = createRequire(import.meta.url)(join(root, 'node_modules', 'electron'))
const data = mkdtempSync(join(tmpdir(), 'jarvis-shots-'))
const shots = resolve(process.argv[2] || join(root, 'docs', 'screens'))
const { ELECTRON_RUN_AS_NODE, ...env } = process.env

const child = spawn(electron, ['.', '--user-data-dir=' + data], {
  cwd: root,
  env: { ...env, JARVIS_E2E: 'shots', JARVIS_SHOTS_DIR: shots },
  stdio: ['ignore', 'pipe', 'pipe'],
})
let output = ''
child.stdout.on('data', (chunk) => { output += chunk })
child.stderr.on('data', (chunk) => { output += chunk })
const timer = setTimeout(() => { console.error('Timed out.\n' + output.slice(-3000)); child.kill(); process.exit(1) }, 300000)

child.on('exit', () => {
  clearTimeout(timer)
  const line = output.split(/\r?\n/).find((text) => text.startsWith('E2E_RESULT '))
  if (!line) {
    console.error('The app did not report a result.\n' + output.slice(-3000))
    process.exit(1)
  }
  const report = JSON.parse(line.slice('E2E_RESULT '.length))
  console.log(JSON.stringify(report, null, 2))
  if (report.error) process.exit(1)
  console.log('Screenshots saved to ' + shots)
})
