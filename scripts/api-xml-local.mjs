// /api/xml do painel local (npm run dev): lê e grava os XMLs no arquivo compacto do PC, sem usar o Supabase.
// Exige o mesmo login do painel, porque o XML pode ter CPF do consumidor (LGPD).
import path from 'node:path'
import { guardarXmls, lerIndice, lerXmls } from './arquivo-xml.mjs'
import { atender } from './pedido-xml.mjs'

const MAX = 64e6

export function apiXmlLocal({ dir, url, chave }) {
  const sessoes = new Map()   // token -> { id, ate }
  async function usuario(req) {
    const token = (req.headers.authorization || '').replace(/^Bearer\s+/i, '')
    if (!token || !url) return null
    const s = sessoes.get(token)
    if (s && s.ate > Date.now()) return s.id
    const r = await fetch(url + '/auth/v1/user', { headers: { apikey: chave, authorization: 'Bearer ' + token } })
    if (!r.ok) return null
    const { id } = await r.json()
    sessoes.clear(); sessoes.set(token, { id, ate: Date.now() + 5 * 60e3 })
    return id
  }
  return {
    name: 'api-xml-local',
    apply: 'serve',
    configureServer(server) {
      console.log(`  Arquivo de XMLs: ${path.resolve(dir)} (${Object.values(lerIndice(dir).arquivos).reduce((s, a) => s + a.notas, 0)} notas)`)
      server.middlewares.use('/api/xml', async (req, res) => {
        const ok = (st, o) => { res.statusCode = st; res.setHeader('content-type', 'application/json'); res.setHeader('cache-control', 'no-store'); res.end(JSON.stringify(o)) }
        try {
          if (req.method !== 'POST' || !/^application\/json/.test(req.headers['content-type'] || '')) return ok(405, { erro: 'Use POST com JSON' })
          const id = await usuario(req)
          if (!id) return ok(401, { erro: 'Sessão inválida. Entre de novo.' })
          const partes = []
          let n = 0
          for await (const p of req) { if ((n += p.length) > MAX) return ok(413, { erro: 'Lote grande demais' }); partes.push(p) }
          const corpo = JSON.parse(Buffer.concat(partes).toString())
          ok(...await atender(corpo, id, { ler: c => lerXmls(dir, c), guardar: (d, por) => guardarXmls(dir, d, por) }))
        } catch (e) { console.error('[api/xml]', e.message); ok(500, { erro: 'Arquivo de XMLs: ' + e.message }) }
      })
    },
  }
}
