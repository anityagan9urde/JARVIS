// The corner eye's bridge. Deliberately tiny: it can receive state and ask to open the main window.
// It has no route to the worker, the microphone, the camera, or any file.
const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('eye', {
  onPresence: (listener) => ipcRenderer.on('eye:presence', (_event, value) => listener(value)),
  onLook: (listener) => ipcRenderer.on('eye:look', (_event, value) => listener(value)),
  hover: (over) => ipcRenderer.send('eye:hover', over === true),
  open: () => ipcRenderer.send('eye:open'),
  menu: () => ipcRenderer.send('eye:menu'),
})
