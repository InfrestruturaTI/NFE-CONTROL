import { defineConfig, loadEnv, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { viteSingleFile } from 'vite-plugin-singlefile'
import { renameSync } from 'node:fs'
import { resolve } from 'node:path'
// @ts-expect-error script em JavaScript puro
import { apiXmlLocal } from '../scripts/api-xml-local.mjs'
// @ts-expect-error script em JavaScript puro
import { apiAdminLocal } from '../scripts/api-admin-local.mjs'

// O build vira um único arquivo: ../Painel/Painel NFC-e.html (abre com duplo clique, sem servidor).
// Na Vercel fica ../Painel/index.html (servido na raiz do site).
// Os dados continuam em ../Painel/dados, gerados pelo Processar.ps1.
const OUT = resolve(import.meta.dirname, '../Painel')
const renomear = (): Plugin => ({
  name: 'renomear-painel',
  apply: 'build',
  enforce: 'post',
  closeBundle: () => process.env.VERCEL ? undefined : renameSync(resolve(OUT, 'index.html'), resolve(OUT, 'Painel NFC-e.html')),
})

// XMLs em arquivo compacto no PC, fora da pasta publicada (ver scripts/arquivo-xml.mjs)
const ARQUIVO_XML = resolve(import.meta.dirname, '../../backup-compactado')

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, import.meta.dirname), segredo = loadEnv(mode, import.meta.dirname, ['SUPABASE_SECRET_KEY', 'ADMIN_EMAILS', 'ROBO_CHAVE'])   // só no servidor
  return {
  plugins: [react(), tailwindcss(), viteSingleFile(), renomear(),
    apiXmlLocal({ dir: ARQUIVO_XML, url: env.VITE_SUPABASE_URL, chave: env.VITE_SUPABASE_PUBLISHABLE_KEY }) as Plugin,
    apiAdminLocal({ arquivo: resolve(import.meta.dirname, '../api/admin.js'), robo: resolve(import.meta.dirname, '../api/robo.js'), agente: resolve(import.meta.dirname, '../api/robo-agente.js'), url: env.VITE_SUPABASE_URL, chave: env.VITE_SUPABASE_PUBLISHABLE_KEY,
      secret: segredo.SUPABASE_SECRET_KEY, admins: segredo.ADMIN_EMAILS, roboChave: segredo.ROBO_CHAVE }) as Plugin],
  base: './',
  publicDir: command === 'serve' ? '../Painel' : false,
  build: { outDir: OUT, emptyOutDir: false, chunkSizeWarningLimit: 2000 },
  }
})
