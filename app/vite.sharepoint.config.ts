// Bundles the dashboard as one JavaScript file for the SharePoint web part.
import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))

/** Puts the finished stylesheet inside the script, for the shadow root. */
function inlineCss(): Plugin {
  return {
    name: 'inline-css',
    enforce: 'post',
    generateBundle(_options, bundle) {
      let css = ''
      for (const [name, item] of Object.entries(bundle)) {
        if (item.type === 'asset' && name.endsWith('.css')) { css += String(item.source); delete bundle[name] }
      }
      if (!css) this.error('No stylesheet was produced.')
      // rem follows the host page's font size, which is SharePoint's to choose.
      css = css.replace(/(?<![\w.-])(\d*\.?\d+)rem\b/g, (_, n) => `${+(Number(n) * 16).toFixed(4)}px`)
      for (const item of Object.values(bundle)) {
        if (item.type === 'chunk') item.code = item.code.replace(/__APP_CSS__/g, () => JSON.stringify(css))
      }
    },
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), inlineCss()],
  resolve: { alias: { '@': path.resolve(here, './src') } },
  define: { 'process.env.NODE_ENV': '"production"' },
  publicDir: false,
  build: {
    outDir: path.resolve(here, '../sharepoint/vendor'),
    emptyOutDir: false,
    cssCodeSplit: false,
    lib: { entry: path.resolve(here, 'src/sharepoint.tsx'), formats: ['es'], fileName: () => 'salespoint-app.js' },
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
})
