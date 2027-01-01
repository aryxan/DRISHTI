import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { buildInfo } from './build-info.ts'

const metadata = JSON.stringify(buildInfo())

export default defineConfig({
  define: { __DRISHTI_BUILD__: metadata },
  plugins: [react(), tailwindcss(), {
    name: 'drishti-version',
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: 'version.json', source: metadata })
    },
    configureServer(server) {
      server.middlewares.use('/version.json', (_req, res) => {
        res.setHeader('Content-Type', 'application/json')
        res.setHeader('Cache-Control', 'no-store')
        res.end(metadata)
      })
    },
  }],
})
