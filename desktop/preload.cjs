const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('jarvis', {
  request: (method, path, body) => ipcRenderer.invoke('jarvis:request', method, path, body),
  grantMedia: (kind) => ipcRenderer.invoke('jarvis:grant-media', kind),
  listCaptureSources: () => ipcRenderer.invoke('jarvis:list-capture-sources'),
  captureSource: (id) => ipcRenderer.invoke('jarvis:capture-source', id),
  presence: (value) => ipcRenderer.send('jarvis:presence', value),
  alarm: (on) => ipcRenderer.send('jarvis:alarm', on === true),
  quit: () => ipcRenderer.invoke('jarvis:quit'),
  openExternal: (url) => ipcRenderer.invoke('jarvis:open-external', url),
  e2e: process.argv.includes('--jarvis-e2e'),
})

