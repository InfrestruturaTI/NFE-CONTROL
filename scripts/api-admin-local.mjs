// Funções /api/admin, /api/robo e /api/robo-agente do painel local (npm run dev). Usa as mesmas funções da Vercel (api/*.js), que precisam da chave secret:
// coloque SUPABASE_SECRET_KEY=... em painel-app/.env.local (não vai para o navegador nem para o repositório).
// Sem a chave, o painel abre e reconhece o papel de quem entrou; só a gestão de usuários e a busca de XMLs ficam indisponíveis.
import { pathToFileURL } from 'node:url'

const MAX = 1e6

export function apiAdminLocal({ arquivo, robo, agente, url, chave, secret, admins = '', roboChave = '' }) {
  const funcoes = {}
  return {
    name: 'api-admin-local',
    apply: 'serve',
    configureServer(server) {
      const rota = (caminho, arq) => server.middlewares.use(caminho, async (req, res) => {
        res.status = st => { res.statusCode = st; return res }
        res.json = o => { res.setHeader('content-type', 'application/json'); res.setHeader('cache-control', 'no-store'); res.end(JSON.stringify(o)) }
        try {
          if (req.method !== 'POST' || !/^application\/json/.test(req.headers['content-type'] || '')) return res.status(405).json({ erro: 'Use POST com JSON' })
          const partes = []
          let n = 0
          for await (const p of req) { if ((n += p.length) > MAX) return res.status(413).json({ erro: 'Pedido grande demais' }); partes.push(p) }
          req.body = JSON.parse(Buffer.concat(partes).toString() || '{}')
          if (secret) {
            Object.assign(process.env, { SUPABASE_URL: url, SUPABASE_SECRET_KEY: secret, ADMIN_EMAILS: admins, ...(roboChave && { ROBO_CHAVE: roboChave }), ...(process.platform === 'win32' && { ROBO_LOCAL: '1' }) })
            funcoes[arq] ??= (await import(pathToFileURL(arq).href + '?v=' + Date.now())).default   // sem isso, o Node repete a versão antiga quando o Vite reinicia
            return await funcoes[arq](req, res)
          }
          if (arq !== arquivo) return res.status(503).json({ erro: 'Para usar a busca de XMLs no PC, coloque SUPABASE_SECRET_KEY em painel-app/.env.local e abra o sistema de novo.' })
          if (!url || !req.headers.authorization) return res.status(401).json({ erro: 'Sessão inválida. Entre de novo.' })
          const r = await fetch(url + '/auth/v1/user', { headers: { apikey: chave, authorization: req.headers.authorization } })
          if (!r.ok) return res.status(401).json({ erro: 'Sessão inválida. Entre de novo.' })
          const u = await r.json(), p = u.app_metadata?.papel
          const papel = p === 'admin' || admins.toLowerCase().split(/[\s,;]+/).includes((u.email || '').toLowerCase()) ? 'admin' : p === 'gestor' ? 'gestor' : 'usuario'
          if (req.body.acao === 'eu') return res.json({ admin: papel === 'admin', papel })
          res.status(503).json({ erro: 'Para gerenciar usuários no PC, coloque SUPABASE_SECRET_KEY em painel-app/.env.local e abra o sistema de novo.' })
        } catch (e) { console.error('[' + caminho + ']', e.message); if (!res.writableEnded) res.status(500).json({ erro: 'Falha no servidor local: ' + e.message }) }
      })
      rota('/api/admin', arquivo); rota('/api/robo', robo); rota('/api/robo-agente', agente)
    },
  }
}