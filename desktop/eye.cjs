// The corner eye window: JARVIS when the main window is hidden or minimised.
const { BrowserWindow, Menu, ipcMain, screen } = require('electron')
const path = require('node:path')
const { place } = require('./eyePlacement.cjs')

const SIZE = { width: 132, height: 132 }
const MARGIN = 18
const MOODS = ['idle', 'listening', 'thinking', 'speaking', 'alert']

function createEye({ root, devMode, distUrl, openMain, quit }) {
  const window = new BrowserWindow({
    ...SIZE,
    ...place(screen.getPrimaryDisplay().workArea, SIZE, MARGIN),
    show: false,
    frame: false,
    transparent: true,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    skipTaskbar: true,
    focusable: false,
    hasShadow: false,
    alwaysOnTop: true,
    title: 'JARVIS',
    webPreferences: {
      preload: path.join(__dirname, 'eyePreload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  })
  window.setAlwaysOnTop(true, 'screen-saver')
  window.setIgnoreMouseEvents(true, { forward: true })
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.webContents.on('will-navigate', (event, url) => {
    const allowed = devMode ? url.startsWith('http://127.0.0.1:5173/') : url.startsWith(distUrl)
    if (!allowed) event.preventDefault()
  })
  if (devMode) window.loadURL('http://127.0.0.1:5173/eye.html')
  else window.loadFile(path.join(root, 'dist', 'eye.html'))

  let presence = { mood: 'idle', level: 0, attention: false, look: null }
  let lookTimer = null

  function send(channel, value) {
    if (!window.isDestroyed()) window.webContents.send(channel, value)
  }

  function look() {
    if (window.isDestroyed() || !window.isVisible()) return
    // The owner's face, when the camera sees it; otherwise the pointer.
    if (presence.look) {
      send('eye:look', presence.look)
      return
    }
    const cursor = screen.getCursorScreenPoint()
    const bounds = window.getBounds()
    const dx = cursor.x - (bounds.x + bounds.width / 2)
    const dy = cursor.y - (bounds.y + bounds.height / 2)
    // Full deflection at about a third of a screen away.
    send('eye:look', { x: Math.max(-1, Math.min(1, dx / 600)), y: Math.max(-1, Math.min(1, dy / 400)) })
  }

  function appear() {
    if (window.isDestroyed()) return
    const spot = place(screen.getPrimaryDisplay().workArea, SIZE, MARGIN)
    window.setBounds({ ...spot, ...SIZE })
    window.showInactive()
    send('eye:presence', presence)
    if (!lookTimer) lookTimer = setInterval(look, 120)
  }

  function vanish() {
    if (lookTimer) clearInterval(lookTimer)
    lookTimer = null
    if (!window.isDestroyed()) window.hide()
  }

  const fromEye = (event) => !window.isDestroyed() && event.sender === window.webContents
  ipcMain.on('eye:hover', (event, over) => {
    if (fromEye(event)) window.setIgnoreMouseEvents(over !== true, { forward: true })
  })
  ipcMain.on('eye:open', (event) => {
    if (fromEye(event)) openMain()
  })
  ipcMain.on('eye:menu', (event) => {
    if (!fromEye(event)) return
    Menu.buildFromTemplate([
      { label: 'Open JARVIS', click: openMain },
      { type: 'separator' },
      { label: 'Quit JARVIS', click: quit },
    ]).popup({ window })
  })

  return {
    window,
    appear,
    vanish,
    /** Accepts presence from the main window. Anything malformed is dropped. */
    setPresence(value) {
      if (!value || typeof value !== 'object' || !MOODS.includes(value.mood)) return
      const level = Number(value.level)
      const look = value.look && Number.isFinite(Number(value.look.x)) && Number.isFinite(Number(value.look.y))
        ? { x: Math.max(-1, Math.min(1, Number(value.look.x))), y: Math.max(-1, Math.min(1, Number(value.look.y))) }
        : null
      presence = { mood: value.mood, level: Number.isFinite(level) ? Math.max(0, Math.min(1, level)) : 0, attention: value.attention === true, look }
      send('eye:presence', presence)
    },
    /** For the screenshot script: show the eye in a given state. */
    show(value) {
      appear()
      this.setPresence(value)
    },
  }
}

module.exports = { createEye }
