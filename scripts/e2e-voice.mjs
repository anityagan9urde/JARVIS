// End-to-end check of JARVIS's voice in the real app, muted.
// Launches the built app with a throwaway data folder, lets it list speakers,
// synthesise a sentence, play it at zero volume, and confirms the microphone
// and camera stay closed without a grant.
//
// Usage: npm run build && node scripts/e2e-voice.mjs
import { spawn } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const electron = createRequire(import.meta.url)(join(root, 'node_modules', 'electron'))
const data = mkdtempSync(join(tmpdir(), 'jarvis-e2e-'))
const { ELECTRON_RUN_AS_NODE, ...env } = process.env

const child = spawn(electron, ['.', '--user-data-dir=' + data], {
  cwd: root,
  env: { ...env, JARVIS_E2E: 'voice' },
  stdio: ['ignore', 'pipe', 'pipe'],
})
let output = ''
child.stdout.on('data', (chunk) => { output += chunk })
child.stderr.on('data', (chunk) => { output += chunk })
const timer = setTimeout(() => { console.error('Timed out.\n' + output.slice(-2000)); child.kill(); process.exit(1) }, 240000)

child.on('exit', () => {
  clearTimeout(timer)
  const line = output.split(/\r?\n/).find((text) => text.startsWith('E2E_RESULT '))
  if (!line) {
    console.error('The app did not report a result.\n' + output.slice(-2000))
    process.exit(1)
  }
  const report = JSON.parse(line.slice('E2E_RESULT '.length))
  console.log(JSON.stringify(report, null, 2))
  const problems = []
  if (report.error) problems.push('self-test error: ' + report.error)
  if (!(report.outputs > 0)) problems.push('no audio outputs were listed')
  if (!(report.named > 0)) problems.push('speaker names were not readable')
  if (!(report.peakLevel > 0.01)) problems.push('no loudness was measured while speaking')
  if (!report.bargeHeardAudio) problems.push('the long answer never started playing')
  if (!(report.bargeStopMs < 400) || report.bargeStillSpeaking) problems.push('stopping did not silence the voice quickly')
  if (report.switchError) problems.push('could not switch speaker: ' + report.switchError)
  if (report.microphoneOpenedWithoutGrant) problems.push('the microphone opened without a grant')
  if (report.cameraOpenedWithoutGrant) problems.push('the camera opened without a grant')
  for (const problem of problems) console.error('FAIL  ' + problem)
  console.log(problems.length ? 'Voice check failed.' : 'Voice check passed.')
  process.exit(problems.length ? 1 : 0)
})
