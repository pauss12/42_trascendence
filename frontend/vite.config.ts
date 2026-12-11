import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backendOrigin = 'https://localhost:8443'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/api': {
        target: backendOrigin,
        changeOrigin: true,
        secure: false,
        headers: {
          Origin: backendOrigin,
          Referer: `${backendOrigin}/`,
        },
      },
      '/ws': {
        target: backendOrigin,
        changeOrigin: true,
        secure: false,
        ws: true,
        headers: {
          Origin: backendOrigin,
        },
      },
    },
  },
})
