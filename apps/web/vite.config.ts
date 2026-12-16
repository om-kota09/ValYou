import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

const apiTarget = process.env.VALYOU_API_URL ?? 'http://127.0.0.1:8000'

// Link previews (Open Graph, Twitter) need absolute URLs, so index.html writes %SITE_URL% and this
// fills it in, in dev and in builds. Set VITE_SITE_URL to point previews at another host.
const siteUrl = (process.env.VITE_SITE_URL || 'https://valyou-1027048341798.us-central1.run.app').replace(/\/+$/, '')
const siteUrlPlugin: Plugin = {
  name: 'site-url',
  transformIndexHtml: (html) => html.replaceAll('%SITE_URL%', siteUrl),
}

// Vendor chunks keep every file under 300 kB. Chart libraries are only reached from the
// lazy-loaded pages, so they are still fetched on demand.
const vendorGroups = [
  { name: 'react', test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/ },
  { name: 'router', test: /node_modules[\\/](react-router|react-router-dom)[\\/]/ },
  { name: 'query', test: /node_modules[\\/]@tanstack[\\/]/ },
  { name: 'ui', test: /node_modules[\\/](@radix-ui|@floating-ui|lucide-react|clsx)[\\/]/ },
  { name: 'chart-scales', test: /node_modules[\\/](d3-[^\\/]+|victory-vendor|internmap|decimal\.js-light)[\\/]/ },
  {
    name: 'chart-state',
    test: /node_modules[\\/](@reduxjs|redux|redux-thunk|immer|reselect|react-redux|use-sync-external-store|es-toolkit|eventemitter3|tiny-invariant)[\\/]/,
  },
  { name: 'recharts-core', test: /node_modules[\\/]recharts[\\/][^\\/]+[\\/](state|util|context|animation)[\\/]/ },
  { name: 'recharts', test: /node_modules[\\/]recharts[\\/]/ },
]

export default defineConfig({
  plugins: [react(), tailwindcss(), siteUrlPlugin],
  server: { port: 5173, proxy: { '/api': apiTarget } },
  preview: { port: 4173, proxy: { '/api': apiTarget } },
  build: {
    chunkSizeWarningLimit: 300,
    rolldownOptions: { output: { codeSplitting: { groups: vendorGroups } } },
  },
})
