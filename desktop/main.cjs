const { app, BrowserWindow, ipcMain, Tray, Menu, nativeImage, dialog, desktopCapturer, session, shell, globalShortcut } = require('electron')
const { spawn } = require('node:child_process')
const { randomBytes } = require('node:crypto')
const net = require('node:net')
const fs = require('node:fs')
const path = require('node:path')
const { pathToFileURL } = require('node:url')

const ROOT = path.resolve(__dirname, '..')
const devMode = process.argv.includes('--dev')
const e2eMode = process.env.JARVIS_E2E || ''
const { createEye } = require('./eye.cjs')
const distUrl = pathToFileURL(path.join(ROOT, 'dist') + path.sep).href
let backendPort = 0
const token = randomBytes(32).toString('hex')
let backend = null
let mainWindow = null
let tray = null
let eye = null
let quitting = false
let shuttingDown = false
let mediaGrant = { kind: '', until: 0 }

// Windows groups the window, the taskbar pin and the shortcuts by this one identity.
const APP_ID = 'local.jarvis.desktop'
const ICON_ICO = path.join(__dirname, 'icon.ico')
const LAUNCHER = path.join(ROOT, 'scripts', 'start-jarvis.vbs')
if (process.platform === 'win32') app.setAppUserModelId(APP_ID)

/** Start menu and desktop shortcuts that start JARVIS hidden, with its icon. Pin either to the taskbar. */
function installShortcuts() {
  const options = {
    target: path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'wscript.exe'),
    args: '"' + LAUNCHER + '"',
    cwd: ROOT,
    icon: ICON_ICO,
    iconIndex: 0,
    appUserModelId: APP_ID,
    description: 'Start JARVIS',
  }
  const places = [
    path.join(app.getPath('appData'), 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'JARVIS.lnk'),
    path.join(app.getPath('desktop'), 'JARVIS.lnk'),
  ]
  return places.map((place) => ({ place, ok: shell.writeShortcutLink(place, 'create', options) }))
}

if (process.argv.includes('--install-shortcuts')) {
  app.whenReady().then(() => {
    for (const { place, ok } of installShortcuts()) console.log((ok ? 'created ' : 'FAILED ') + place)
    app.exit(0)
  })
} else if (process.argv.includes('--quit') && !app.requestSingleInstanceLock()) {
  // Another JARVIS is running: the second-instance handler there turns it off.
  app.exit(0)
} else if (process.argv.includes('--quit')) {
  app.exit(0) // nothing was running
} else if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', (event, argv) => {
    if (argv.includes('--quit')) {
      void shutDown()
      return
    }
    if (mainWindow) {
      mainWindow.show()
      mainWindow.focus()
    }
  })
}

/** Turn JARVIS off completely: stop the camera and music cleanly, end the worker and everything it started, then exit. */
async function shutDown() {
  if (shuttingDown) return
  shuttingDown = true
  quitting = true
  try { tray?.destroy() } catch { /* already gone */ }
  try { mainWindow?.hide() } catch { /* already gone */ }
  if (backend && backendPort) {
    try {
      await fetch('http://127.0.0.1:' + backendPort + '/system/shutdown', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jarvis-Token': token }, body: '{}',
        signal: AbortSignal.timeout(10000),
      })
    } catch { /* the worker may already be gone */ }
  }
  stopBackendTree()
  app.exit(0)
}

function stopBackendTree() {
  if (!backend || backend.exitCode !== null) return
  try {
    // The worker started the camera process: end the whole tree, not just the worker.
    require('node:child_process').execFileSync('taskkill', ['/PID', String(backend.pid), '/T', '/F'], { stdio: 'ignore', windowsHide: true })
  } catch {
    backend.kill()
  }
}

function freePort() {
  return new Promise((resolve, reject) => {
    const probe = net.createServer()
    probe.unref()
    probe.on('error', reject)
    probe.listen(0, '127.0.0.1', () => {
      const { port } = probe.address()
      probe.close(() => resolve(port))
    })
  })
}

async function startBackend() {
  backendPort = await freePort()
  const python = path.join(ROOT, '.venv312', 'Scripts', 'python.exe')
  if (!fs.existsSync(python)) {
    throw new Error('Python environment missing. Run: py -3.12 -m venv .venv312 and pip install --no-deps --require-hashes -r backend/requirements.txt')
  }
  const dataPath = path.join(app.getPath('userData'), 'data')
  fs.mkdirSync(dataPath, { recursive: true })
  const logPath = path.join(app.getPath('userData'), 'worker.log')
  const log = fs.createWriteStream(logPath, { flags: 'a' })
  backend = spawn(python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(backendPort), '--no-access-log'], {
    cwd: path.join(ROOT, 'backend'),
    env: { ...process.env, JARVIS_AUTH_TOKEN: token, JARVIS_DATA_DIR: dataPath },
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  backend.stdout.pipe(log)
  backend.stderr.pipe(log)
  backend.on('exit', (code) => {
    if (!quitting) dialog.showErrorBox('JARVIS worker stopped', 'The local worker exited with code ' + code + '. See ' + logPath)
  })
}

async function waitForBackend() {
  for (let attempt = 0; attempt < 50; attempt++) {
    try {
      const response = await fetch('http://127.0.0.1:' + backendPort + '/health', {
        headers: { 'X-Jarvis-Token': token },
        signal: AbortSignal.timeout(500),
      })
      if (response.ok) return
    } catch {}
    await new Promise((resolve) => setTimeout(resolve, 200))
  }
  throw new Error('Local worker did not become ready. See worker.log in JARVIS app data.')
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 950,
    minHeight: 650,
    backgroundColor: '#101719',
    title: 'JARVIS',
    icon: path.join(__dirname, 'icon.png'),
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      additionalArguments: e2eMode ? ['--jarvis-e2e'] : [],
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      // The alarm and the health checks must keep running while the window is hidden in the tray.
      backgroundThrottling: false,
    },
  })
  if (process.platform === 'win32') {
    // Pinning the open window to the taskbar relaunches JARVIS the proper way, with its own icon.
    mainWindow.setAppDetails({ appId: APP_ID, appIconPath: ICON_ICO, appIconIndex: 0, relaunchCommand: 'wscript.exe "' + LAUNCHER + '"', relaunchDisplayName: 'JARVIS' })
  }
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  mainWindow.webContents.on('will-navigate', (event, url) => {
    if (devMode) {
      if (!url.startsWith('http://127.0.0.1:5173/')) event.preventDefault()
    } else if (!url.startsWith(distUrl)) {
      event.preventDefault()
    }
  })
  mainWindow.webContents.on('did-finish-load', async () => {
    try {
      const result = await mainWindow.webContents.executeJavaScript("window.jarvis?.request('GET', '/health')")
      if (!result?.ok) throw new Error('Local bridge did not return a health result')
      console.log('JARVIS UI and local worker ready')
      if (e2eMode) {
        // Self-tests for the end-to-end scripts. They print one result line and quit.
        try {
          await require('./e2e.cjs').run(e2eMode, { mainWindow, eye })
        } catch (error) {
          console.log('E2E_RESULT ' + JSON.stringify({ error: String(error) }))
        }
        // End the way the owner's Turn off button does: through the page, the bridge and the clean shutdown.
        mainWindow.webContents.executeJavaScript('window.jarvis.quit()').catch(() => void shutDown())
      }
    } catch (error) {
      dialog.showErrorBox('JARVIS UI connection failed', String(error))
    }
  })
  if (devMode) mainWindow.loadURL('http://127.0.0.1:5173')
  else mainWindow.loadFile(path.join(ROOT, 'dist', 'index.html'))
  mainWindow.on('close', (event) => {
    if (!quitting) {
      event.preventDefault()
      mainWindow.hide()
    }
  })
  // While the main window is away, JARVIS lives on as the corner eye.
  mainWindow.on('hide', () => eye?.appear())
  mainWindow.on('minimize', () => eye?.appear())
  mainWindow.on('show', () => eye?.vanish())
  mainWindow.on('restore', () => eye?.vanish())
}

function openMain() {
  if (!mainWindow) return
  if (mainWindow.isMinimized()) mainWindow.restore()
  mainWindow.show()
  mainWindow.focus()
}

function createTray() {
  const icon = nativeImage.createFromPath(path.join(__dirname, 'icon.png'))
  tray = new Tray(icon)
  tray.setToolTip('JARVIS')
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Open JARVIS', click: openMain },
    { type: 'separator' },
    { label: 'Turn off JARVIS', click: () => void shutDown() },
  ]))
  tray.on('double-click', openMain)
}

function requestTimeout(apiPath) {
  if (apiPath.endsWith('/run')) return 1810000
  // An agent turn can run several model calls and tools, or wait in the GPU queue.
  if (apiPath === '/command' || apiPath.startsWith('/agent/')) return 600000
  // The first spoken or heard sentence may wait for a model download.
  if (apiPath === '/speak' || apiPath === '/transcribe') return 600000
  if (apiPath === '/vision') return 160000
  return 120000
}

function trustedSender(event) {
  if (event.sender !== mainWindow?.webContents) throw new Error('Invalid window')
}

let alarmOn = false
ipcMain.on('jarvis:alarm', (event, on) => {
  if (event.sender !== mainWindow?.webContents) return
  if (on && !alarmOn) {
    openMain()
    mainWindow.setAlwaysOnTop(true, 'screen-saver')
    mainWindow.flashFrame(true)
  } else if (!on && alarmOn) {
    mainWindow.setAlwaysOnTop(false)
    mainWindow.flashFrame(false)
  }
  alarmOn = on === true
})

ipcMain.on('jarvis:presence', (event, value) => {
  if (event.sender === mainWindow?.webContents) eye?.setPresence(value)
})

ipcMain.handle('jarvis:open-external', async (event, url) => {
  trustedSender(event)
  // Only ordinary web links, opened in the system browser, never inside JARVIS.
  let parsed
  try {
    parsed = new URL(String(url))
  } catch {
    throw new Error('Not a valid link')
  }
  if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) throw new Error('Only plain web links can be opened')
  await shell.openExternal(parsed.href)
  return true
})

ipcMain.handle('jarvis:grant-media', (event, kind) => {
  trustedSender(event)
  if (!['audio', 'video'].includes(kind)) throw new Error('Invalid media kind')
  mediaGrant = { kind, until: Date.now() + 15000 }
  return true
})

ipcMain.handle('jarvis:list-capture-sources', async (event) => {
  trustedSender(event)
  const sources = await desktopCapturer.getSources({
    types: ['screen', 'window'],
    thumbnailSize: { width: 0, height: 0 },
  })
  return sources.map(({ id, name }) => ({ id, name }))
})

ipcMain.handle('jarvis:capture-source', async (event, id) => {
  trustedSender(event)
  if (typeof id !== 'string' || id.length > 200) throw new Error('Invalid capture source')
  const sources = await desktopCapturer.getSources({
    types: ['screen', 'window'],
    thumbnailSize: { width: 1600, height: 900 },
  })
  const source = sources.find((item) => item.id === id)
  if (!source || source.thumbnail.isEmpty()) throw new Error('Capture source is unavailable')
  return source.thumbnail.toDataURL()
})

ipcMain.handle('jarvis:request', async (event, method, apiPath, body) => {
  trustedSender(event)
  if (!['GET', 'POST', 'PATCH', 'DELETE'].includes(method) || typeof apiPath !== 'string' || !apiPath.startsWith('/') || apiPath.startsWith('//')) {
    throw new Error('Invalid local request')
  }
  const response = await fetch('http://127.0.0.1:' + backendPort + apiPath, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Jarvis-Token': token },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(requestTimeout(apiPath)),
  })
  const result = await response.json()
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Request failed')
  return result
})

app.whenReady().then(async () => {
  session.defaultSession.setPermissionCheckHandler((webContents, permission, origin, details) => {
    if (webContents !== mainWindow?.webContents) return false
    // Choosing a speaker and reading speaker names. Neither opens the microphone or camera:
    // capture still goes through the request handler below, which needs an explicit grant.
    if (permission === 'speaker-selection') return true
    if (permission === 'media' && details?.mediaType === 'audio') return true
    return permission === 'media' && Date.now() < mediaGrant.until
  })
  session.defaultSession.setPermissionRequestHandler((webContents, permission, callback, details) => {
    const kinds = details?.mediaTypes || []
    if (webContents === mainWindow?.webContents && permission === 'speaker-selection') return callback(true)
    const approved = webContents === mainWindow?.webContents &&
      permission === 'media' &&
      Date.now() < mediaGrant.until &&
      (kinds.length === 0 || kinds.every((kind) => kind === mediaGrant.kind))
    callback(approved)
  })
  try {
    await startBackend()
    await waitForBackend()
    createWindow()
    createTray()
    eye = createEye({ root: ROOT, devMode, distUrl, openMain, quit: () => void shutDown() })
    // Pause or resume watching from anywhere, even when JARVIS is hidden.
    // Stop the alarm from anywhere.
    globalShortcut.register('CommandOrControl+Alt+S', () => {
      fetch('http://127.0.0.1:' + backendPort + '/wellbeing/alarm/stop', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jarvis-Token': token }, body: '{}',
        signal: AbortSignal.timeout(5000),
      }).catch(() => undefined)
    })
    globalShortcut.register('CommandOrControl+Alt+P', () => {
      fetch('http://127.0.0.1:' + backendPort + '/perception/toggle', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jarvis-Token': token }, body: '{}',
        signal: AbortSignal.timeout(5000),
      }).catch(() => undefined)
    })
  } catch (error) {
    dialog.showErrorBox('JARVIS could not start', String(error))
    quitting = true
    app.quit()
  }
})

app.on('will-quit', () => globalShortcut.unregisterAll())

app.on('before-quit', (event) => {
  // Every way out goes through the clean shutdown, so the camera is always released properly.
  if (shuttingDown) return
  event.preventDefault()
  void shutDown()
})

ipcMain.handle('jarvis:quit', (event) => {
  trustedSender(event)
  void shutDown()
})

app.on('window-all-closed', () => {
  // Keep the tray and local scheduler active.
})

