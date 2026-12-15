// /api/admin do painel local (npm run dev). Usa a mesma função da Vercel (api/admin.js), que precisa da chave secret:
// coloque SUPABASE_SECRET_KEY=... em painel-app/.env.local (não vai para o navegador nem para o repositório).
// Sem a chave, o painel abre e reconhece o papel de quem entrou; só a gestão de usuários fica indisponível.
import { pathToFileURL } from 'node:url'

const MAX = 1e6

export function apiAdminLocal({ arquivo, url, chave, secret, admins = '' }) {
  let funcao
  return {
    name: 'api-admin-local',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use('/api/admin', async (req, res) => {
        res.status = st => { res.statusCode = st; return res }
        res.json = o => { res.setHeader('content-type', 'application/json'); res.setHeader('cache-control', 'no-store'); res.end(JSON.stringify(o)) }
        try {
          if (req.method !== 'POST' || !/^application\/json/.test(req.headers['content-type'] || '')) return res.status(405).json({ erro: 'Use POST com JSON' })
          const partes = []
          let n = 0
          for await (const p of req) { if ((n += p.length) > MAX) return res.status(413).json({ erro: 'Pedido grande demais' }); partes.push(p) }
          req.body = JSON.parse(Buffer.concat(partes).toString() || '{}')
          if (secret) {
            Object.assign(process.env, { SUPABASE_URL: url, SUPABASE_SECRET_KEY: secret, ADMIN_EMAILS: admins })
            funcao ??= (await import(pathToFileURL(arquivo).href)).default
            return await funcao(req, res)
          }
          if (!url || !req.headers.authorization) return res.status(401).json({ erro: 'Sessão inválida. Entre de novo.' })
          const r = await fetch(url + '/auth/v1/user', { headers: { apikey: chave, authorization: req.headers.authorization } })
          if (!r.ok) return res.status(401).json({ erro: 'Sessão inválida. Entre de novo.' })
          const u = await r.json(), p = u.app_metadata?.papel
          const papel = p === 'admin' || admins.toLowerCase().split(/[\s,;]+/).includes((u.email || '').toLowerCase()) ? 'admin' : p === 'gestor' ? 'gestor' : 'usuario'
          if (req.body.acao === 'eu') return res.json({ admin: papel === 'admin', papel })
          res.status(503).json({ erro: 'Para gerenciar usuários no PC, coloque SUPABASE_SECRET_KEY em painel-app/.env.local e abra o sistema de novo.' })
        } catch (e) { console.error('[api/admin]', e.message); if (!res.writableEnded) res.status(500).json({ erro: 'Falha no servidor local: ' + e.message }) }
      })
    },
  }
}