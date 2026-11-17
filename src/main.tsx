import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import './styles/base.css'
import './styles/flow.css'
import './styles/engine.css'
import './styles/weather.css'

if (window.jarvis?.e2e) {
  void import('./e2e')
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
