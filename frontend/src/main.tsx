import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { App } from './App'
import { IdentityProvider } from './api/identity'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <IdentityProvider>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </IdentityProvider>
  </React.StrictMode>,
)
