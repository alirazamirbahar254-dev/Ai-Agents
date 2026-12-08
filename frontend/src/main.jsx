import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import { getValidToken, signupPageUrl } from './services/auth.js'

if (!getValidToken()) {
  window.location.replace(signupPageUrl)
} else {
  createRoot(document.getElementById('root')).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}
