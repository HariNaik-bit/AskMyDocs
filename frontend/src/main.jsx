import { ReleaseGate } from './ReleaseAccess'
import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './styles.css'

createRoot(document.getElementById('root')).render(
  <React.StrictMode><ReleaseGate><App /></ReleaseGate></React.StrictMode>,
)
