import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import PrivacyPolicy from './components/PrivacyPolicy.jsx'
import { getValidToken, signupPageUrl } from './services/auth.js'

const root = createRoot(document.getElementById('root'))

if (window.location.pathname === '/privacy-policy') {
  root.render(<StrictMode><PrivacyPolicy /></StrictMode>)
} else if (!getValidToken()) {
  window.location.replace(signupPageUrl)
} else {
  root.render(<StrictMode><App /></StrictMode>)
}