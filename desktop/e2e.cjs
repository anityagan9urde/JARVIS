// Self-tests the app runs on itself when started by an end-to-end script.
// Never loaded in normal use: main.cjs requires this only when JARVIS_E2E is set.
const fs = require('node:fs')
const path = require('node:path')

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

async function ready(window) {
  for (let attempt = 0; attempt < 50; attempt += 1) {
    if (await window.webContents.executeJavaScript('Boolean(window.__jarvisE2E)')) return
    await wait(100)
  }
  throw new Error('The end-to-end hooks did not load')
}

async function voice({ mainWindow }) {
  await ready(mainWindow)
  const report = await mainWindow.webContents.executeJavaScript('window.__jarvisVoiceSelfTest()')
  console.log('E2E_RESULT ' + JSON.stringify(report))
}

async function shots({ mainWindow, eye }) {
  const folder = process.env.JARVIS_SHOTS_DIR
  if (!folder) throw new Error('JARVIS_SHOTS_DIR is not set')
  fs.mkdirSync(folder, { recursive: true })
  await ready(mainWindow)
  mainWindow.setSize(1440, 920)
  const run = (code) => mainWindow.webContents.executeJavaScript('(async () => { const E = window.__jarvisE2E; ' + code + ' })()')
  const save = async (name, settle = 1300) => {
    await wait(settle)
    fs.writeFileSync(path.join(folder, name + '.png'), (await mainWindow.webContents.capturePage()).toPNG())
    console.log('shot ' + name)
  }
  const report = { shots: [] }
  const step = async (name, code, settle) => {
    await run(code)
    await save(name, settle)
    report.shots.push(name)
  }

  await step('flow-resting', "await E.seed(); E.layout('flow'); E.show(null)", 2500)
  await step('flow-turn-off-ask', "document.querySelector('.turn-off').click()", 600)
  await run("document.querySelector('.turn-off-ask button:last-of-type').click()")
  await step('flow-tasks', "E.show('tasks')")
  await step('flow-goals', "E.show('goals')")
  await step('flow-stats', "E.show('stats')", 1800)
  await step('flow-weather', "E.show('weather')", 14000)
  await step('flow-feeds', "E.show('feeds')", 1200)
  await step('flow-music', "E.show('music')", 1500)
  await step('flow-health', "E.show('health')", 1500)
  await step('flow-room', "E.show('room')", 1500)
  await step('flow-watching-off', "E.show('watching')", 1500)
  if (process.env.JARVIS_SHOTS_WATCH) {
    await step('flow-watching-on', "await window.jarvis.request('POST', '/perception/settings', { enabled: true, camera_index: " + Number(process.env.JARVIS_SHOTS_WATCH) + " }); E.show('watching')", 25000)
    await step('flow-health-live', "E.show('health')", 40000)
    await run("await window.jarvis.request('POST', '/perception/settings', { enabled: false })")
  }
  await step('flow-speaking', "E.show(null); E.presence('speaking', 0.85)")
  await step('flow-listening', "E.presence('listening', 0)")
  await step('flow-reply', "E.presence('idle', 0); await E.say('In one sentence, what should I do first today?')", 1500)
  await step('flow-formatted', "await E.say('Give me three steps to prepare for a job interview as a numbered list, with the key phrase of each step in bold. No tools.')", 1500)
  await step('flow-approval', "await E.say('Delete the task about the dentist.')", 1500)
  report.approval = await run('return E.state().waiting')
  await step('engine', "await E.answer(false); E.layout('engine')", 1800)
  await step('engine-stats', "E.show('stats')", 1500)
  await step('engine-weather', "E.show('weather')", 2500)
  await run("E.show(null); E.layout('flow')")

  if (eye) {
    const capture = async (name, mood, level, attention) => {
      eye.show({ mood, level, attention: Boolean(attention) })
      await wait(900)
      fs.writeFileSync(path.join(folder, name + '.png'), (await eye.window.webContents.capturePage()).toPNG())
      report.shots.push(name)
      console.log('shot ' + name)
    }
    await capture('eye-idle', 'idle', 0)
    await capture('eye-thinking', 'thinking', 0)
    await capture('eye-speaking', 'speaking', 0.8)
    await capture('eye-listening', 'listening', 0)
    await capture('eye-alert', 'alert', 0, true)
    report.eyeBounds = eye.window.getBounds()
  }
  console.log('E2E_RESULT ' + JSON.stringify(report))
}

async function run(mode, context) {
  // Warnings and errors from the page are part of the evidence.
  context.mainWindow.webContents.on('console-message', (_event, level, message) => {
    if (level >= 2) console.log('page: ' + message)
  })
  if (mode === 'voice') return voice(context)
  if (mode === 'shots') return shots(context)
  throw new Error('Unknown end-to-end mode: ' + mode)
}

module.exports = { run }
