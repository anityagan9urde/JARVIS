import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import './styles.css'

if (window.jarvis?.e2e) {
  void import('./voiceSelfTest').then((module) => {
    ;(window as unknown as { __jarvisVoiceSelfTest: unknown }).__jarvisVoiceSelfTest = module.voiceSelfTest
  })
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
