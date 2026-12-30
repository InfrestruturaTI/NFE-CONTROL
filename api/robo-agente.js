// Lado do robô na aba Buscar XMLs (a tela usa api/robo.js). O robô roda num PC da empresa e chama aqui a cada
// poucos segundos: diz como está, conta o andamento e recebe o próximo pedido.
// Entra com a chave ROBO_CHAVE (a mesma no servidor e no PC do robô), não com login de usuário.
import { createHash, timingSafeEqual } from 'node:crypto'
import { createClient } from '@supabase/supabase-js'

const URL = process.env.SUPABASE_URL || process.env.VITE_SUPABASE_URL, SECRET = process.env.SUPABASE_SECRET_KEY
const CHAVE = process.env.ROBO_CHAVE || ''
const ABERTAS = ['na_fila', 'rodando']
const CAMPOS_ITEM = ['status', 'etapa', 'etapa_nome', 'notas', 'importadas', 'detalhe', 'iniciado_em', 'terminado_em']

const ok = r => {
  if (r.error) throw new Error(/robo_\w+/.test(r.error.message) && /does not exist|could not find|schema cache/i.test(r.error.message)
    ? 'O banco ainda não tem as tabelas da busca de XMLs (rode supabase/011_automacao.sql no SQL Editor do Supabase).' : r.error.message)
  return r.data
}
const agora = () => new Date().toISOString()
const texto = (s, n) => String(s ?? '').slice(0, n)
const resumo = s => createHash('sha256').update(s).digest()

async function encerrar(c, id, status, detalhe) {
  ok(await c.from('robo_itens').update({ status: 'cancelado', terminado_em: agora() }).eq('execucao', id).eq('status', 'aguardando'))
  ok(await c.from('robo_itens').update({ status: 'falha', detalhe: detalhe || 'Interrompido', terminado_em: agora() }).eq('execucao', id).in('status', ['rodando', 'importando']))
  ok(await c.from('robo_execucoes').update({ status, detalhe, terminado_em: agora() }).eq('id', id).in('status', ABERTAS))
}

// execucao = a busca que o robô está fazendo agora (null = está livre)
async function pulso(c, { estado = {}, execucao, itens = [], log = [], fim }) {
  ok(await c.from('robo_estado').update({
    visto_em: agora(), pc: texto(estado.pc, 60), master_control: !!estado.master_control, bloqueado: !!estado.bloqueado,
    servidores: (Array.isArray(estado.servidores) ? estado.servidores : []).slice(0, 100).map(s => texto(s, 30)),
  }).eq('id', 1))

  if (execucao) {
    const e = ok(await c.from('robo_execucoes').select('id,status,parar').eq('id', Number(execucao)).maybeSingle())
    if (e?.status !== 'rodando') return { parar: true }
    for (const i of itens.slice(0, 100)) {
      const muda = Object.fromEntries(CAMPOS_ITEM.filter(k => i[k] !== undefined).map(k => [k, typeof i[k] === 'string' ? texto(i[k], 500) : i[k]]))
      ok(await c.from('robo_itens').update(muda).eq('execucao', e.id).eq('servidor', texto(i.servidor, 30)))
    }
    if (log.length) ok(await c.from('robo_log').insert(log.slice(0, 500).map(l => ({ execucao: e.id, em: l.em, nivel: texto(l.nivel, 10), texto: texto(l.texto, 500) }))))
    if (fim) {
      const todos = ok(await c.from('robo_itens').select('status').eq('execucao', e.id))
      await encerrar(c, e.id, fim.cancelada ? 'cancelada' : todos.every(i => i.status === 'ok') ? 'concluida' : 'com_falhas', texto(fim.detalhe, 300))
    }
    return { parar: e.parar }
  }

  // o robô está livre: o que ainda consta como "rodando" ficou pelo caminho (PC reiniciado, programa fechado)
  for (const e of ok(await c.from('robo_execucoes').select('id').eq('status', 'rodando'))) await encerrar(c, e.id, 'interrompida', 'O robô foi fechado no meio da busca')
  const [nova] = ok(await c.from('robo_execucoes').update({ status: 'rodando', iniciado_em: agora() }).eq('status', 'na_fila').select('id,inicio,fim'))
  if (!nova) return {}
  const lista = ok(await c.from('robo_itens').select('servidor').eq('execucao', nova.id).order('ordem'))
  return { nova: { ...nova, servidores: lista.map(i => i.servidor) } }
}

// Quantas notas da loja o banco tem no período (os dois dias inclusive)
async function conferir(c, { cnpj, inicio, fim }) {
  if (!/^\d{14}$/.test(cnpj || '') || ![inicio, fim].every(d => /^20\d{2}-\d{2}-\d{2}$/.test(d || ''))) throw new Error('Pedido inválido')
  const e = ok(await c.from('nfce_d_emitente').select('id').eq('cnpj', cnpj).maybeSingle())
  if (!e) return { notas: 0 }
  const depois = new Date(Date.parse(fim) + 864e5).toISOString().slice(0, 10)
  const r = await c.from('nfce_c').select('n', { count: 'exact', head: true }).eq('emit', e.id).gte('dh', inicio).lt('dh', depois)
  if (r.error || r.count == null) throw new Error('Não consegui contar as notas' + (r.error?.message ? ': ' + r.error.message : ''))
  return { notas: r.count }
}
const ACOES = { pulso, conferir }

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store')
  if (req.method !== 'POST') return res.status(405).json({ erro: 'Use POST' })
  if (!URL || !SECRET || CHAVE.length < 32) return res.status(503).json({ erro: 'Servidor sem SUPABASE_URL, SUPABASE_SECRET_KEY ou ROBO_CHAVE.' })
  const dada = (req.headers.authorization || '').replace(/^Bearer\s+/i, '')
  if (!timingSafeEqual(resumo(dada), resumo(CHAVE))) return res.status(401).json({ erro: 'Chave do robô recusada.' })
  const { acao, ...dados } = req.body || {}
  if (!Object.hasOwn(ACOES, acao)) return res.status(400).json({ erro: 'Ação desconhecida' })
  try { return res.status(200).json(await ACOES[acao](createClient(URL, SECRET, { auth: { persistSession: false, autoRefreshToken: false } }), dados)) }
  catch (e) {
    console.error('[robo-agente]', e?.message || e)
    return res.status(500).json({ erro: e?.message || String(e) })
  }
}
