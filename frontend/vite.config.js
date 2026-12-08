import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'

const frontendRoot = fileURLToPath(new URL('.', import.meta.url))

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(),tailwindcss()],
  build: {
    rolldownOptions: {
      input: {
        main: resolve(frontendRoot, 'index.html'),
        'src/pages/signin': resolve(frontendRoot, 'src/pages/signin.html'),
        'src/pages/signup': resolve(frontendRoot, 'src/pages/signup.html'),
      },
    },
  },
})
