// XMLs das notas no site (Vercel): lê e grava os pacotes compactados no Storage do Supabase. Exige login.
// Usa as mesmas variáveis de api/admin.js: SUPABASE_URL e SUPABASE_SECRET_KEY.
import { createClient } from '@supabase/supabase-js'
import { armazem } from '../scripts/armazem-supabase.mjs'
import { atender } from '../scripts/pedido-xml.mjs'

const URL = process.env.SUPABASE_URL || process.env.VITE_SUPABASE_URL, SECRET = process.env.SUPABASE_SECRET_KEY
export const config = { maxDuration: 60 }

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store')
  if (req.method !== 'POST') return res.status(405).json({ erro: 'Use POST' })
  if (!URL || !SECRET) return res.status(500).json({ erro: 'Servidor sem SUPABASE_URL / SUPABASE_SECRET_KEY nas variáveis de ambiente da Vercel.' })
  const c = createClient(URL, SECRET, { auth: { persistSession: false, autoRefreshToken: false } })
  const token = (req.headers.authorization || '').replace(/^Bearer\s+/i, '')
  const { data: { user } = {}, error } = token ? await c.auth.getUser(token) : { error: true }
  if (error || !user) return res.status(401).json({ erro: 'Sessão inválida. Entre de novo.' })
  try {
    const [st, o] = await atender(req.body, user.id, armazem(c, URL, SECRET))
    return res.status(st).json(o)
  } catch (e) {
    console.error('[xml]', e?.message || e)
    return res.status(500).json({ erro: 'Arquivo de XMLs: ' + (e?.message || e) })
  }
}
