import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import './index.css'
import App from './App'
import { THEMES, applyTheme, storedTheme } from './lib/theme'

const urlTheme = new URLSearchParams(location.search).get('theme')
if (urlTheme && THEMES.some(t => t.id === urlTheme)) localStorage.setItem('theme', urlTheme)
applyTheme(storedTheme())

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
