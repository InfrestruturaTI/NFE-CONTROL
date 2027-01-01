// Controle do robô que exporta os XMLs (aba Buscar XMLs). Roda só no servidor, com a chave secret.
// Só administradores e gestores. Ações: painel (situação), criar (nova busca por período), parar e ligar (só no painel local).
// Usa as mesmas variáveis de api/admin.js: SUPABASE_URL, SUPABASE_SECRET_KEY e ADMIN_EMAILS.
import { spawn } from 'node:child_process'
import { createClient } from '@supabase/supabase-js'

const URL = process.env.SUPABASE_URL || process.env.VITE_SUPABASE_URL, SECRET = process.env.SUPABASE_SECRET_KEY
const ADMINS = (process.env.ADMIN_EMAILS || '').toLowerCase().split(/[\s,;]+/).filter(Boolean)
const SEM_SINAL = 90e3          // sem notícia do robô por mais que isso = desligado
const ABERTAS = ['na_fila', 'rodando']

class Recusa extends Error {}
const ok = r => {
  if (r.error) throw new Error(/robo_\w+/.test(r.error.message) && /does not exist|could not find|schema cache/i.test(r.error.message)
    ? 'O banco ainda não tem as tabelas da busca de XMLs (supabase/011_automacao.sql).' : r.error.message)
  return r.data
}
const agora = () => new Date().toISOString()
const ligado = e => !!e.visto_em && Date.now() - new Date(e.visto_em) < SEM_SINAL
const hoje = () => new Date(Date.now() - 3 * 3600e3).toISOString().slice(0, 10)   // horário de Brasília
const dataOk = s => typeof s === 'string' && /^20\d{2}-\d{2}-\d{2}$/.test(s) && !isNaN(new Date(s)) && new Date(s).toISOString().slice(0, 10) === s
const lerEstado = async c => ok(await c.from('robo_estado').select('*').eq('id', 1).single())

async function encerrar(c, id, status, detalhe) {
  ok(await c.from('robo_execucoes').update({ status, detalhe, parar: true, terminado_em: agora() }).eq('id', id).in('status', ABERTAS))
  ok(await c.from('robo_itens').update({ status: 'cancelado', terminado_em: agora() }).eq('execucao', id).eq('status', 'aguardando'))
  ok(await c.from('robo_itens').update({ status: 'falha', detalhe, terminado_em: agora() }).eq('execucao', id).in('status', ['rodando', 'importando']))
}

// Lojas que o robô já importou e de que período. A mesma loja e período importados de novo contam uma vez (a última).
async function lerImportados(c) {
  const itens = ok(await c.from('robo_itens').select('servidor,importadas,detalhe,terminado_em,robo_execucoes(inicio,fim)').in('status', ['ok', 'atencao']).order('terminado_em', { ascending: false }).limit(1000))
  const vistos = new Map()
  for (const { servidor, importadas, detalhe, terminado_em, robo_execucoes: e } of itens) {
    const notas = importadas ?? Number(/(\d+) notas .*no sistema/.exec(detalhe)?.[1] || 0), k = `${servidor}|${e.inicio}|${e.fim}`
    if (notas > 0 && !vistos.has(k)) vistos.set(k, { servidor, inicio: e.inicio, fim: e.fim, notas, em: terminado_em })
  }
  return [...vistos.values()]
}

const ACOES = {
  async painel(c, { id }) {
    const [estado, historico, importados] = await Promise.all([lerEstado(c), c.from('robo_execucoes').select('*').order('id', { ascending: false }).limit(20).then(ok), lerImportados(c)])
    const alvo = historico.find(e => e.id === id) || historico[0]
    const [itens, log] = alvo ? await Promise.all([
      c.from('robo_itens').select('*').eq('execucao', alvo.id).order('ordem').then(ok),
      c.from('robo_log').select('id,em,nivel,texto').eq('execucao', alvo.id).order('id', { ascending: false }).limit(300).then(ok),
    ]) : [[], []]
    return { estado: { ...estado, ligado: ligado(estado) }, historico, importados, execucao: alvo || null, itens, log: log.reverse() }
  },

  async criar(c, { inicio, fim, servidores }, user) {
    if (!dataOk(inicio) || !dataOk(fim)) throw new Recusa('Escolha a data inicial e a final.')
    if (inicio > fim) throw new Recusa('A data inicial é maior que a final.')
    if (fim >= hoje()) throw new Recusa('Escolha datas até ontem: o dia de hoje ainda não fechou.')
    const lista = [...new Set(Array.isArray(servidores) ? servidores.map(String) : [])]
    if (!lista.length) throw new Recusa('Escolha pelo menos um servidor.')
    const estado = await lerEstado(c)
    if (!ligado(estado)) throw new Recusa('O robô está desligado. Abra o agente no PC do robô e tente de novo.')
    const fora = lista.filter(s => !estado.servidores.includes(s))
    if (fora.length) throw new Recusa('O robô não conhece: ' + fora.join(', ').slice(0, 200))
    const nova = await c.from('robo_execucoes').insert({ inicio, fim, criado_por: user.id, criado_email: user.email || '' }).select('id').single()
    if (nova.error?.code === '23505') throw new Recusa('Já existe uma busca em andamento.')
    const { id } = ok(nova)
    const itens = await c.from('robo_itens').insert(lista.map((servidor, ordem) => ({ execucao: id, servidor, ordem })))
    if (itens.error) { await encerrar(c, id, 'cancelada', 'Não foi possível gravar os servidores'); ok(itens) }
    return { id }
  },

  async parar(c, { id }) {
    const e = ok(await c.from('robo_execucoes').select('id,status').eq('id', Number(id) || 0).maybeSingle())
    if (!e || !ABERTAS.includes(e.status)) throw new Recusa('Essa busca já terminou.')
    if (e.status === 'na_fila') await encerrar(c, e.id, 'cancelada', 'Cancelada antes de começar')
    else if (!ligado(await lerEstado(c))) await encerrar(c, e.id, 'interrompida', 'O robô parou de responder')
    else ok(await c.from('robo_execucoes').update({ parar: true }).eq('id', e.id))
    return { ok: true }
  },

  // Painel local, no PC do robô: abre o agente pelo registro feito por robo/Instalar neste PC.bat.
  // Pelo Explorer, para o agente continuar aberto quando o painel local fechar.
  async ligar() {
    if (!process.env.ROBO_LOCAL) throw new Recusa('Só o painel aberto no PC do robô consegue ligar o robô.')
    await new Promise((certo, erro) => {
      const p = spawn('explorer.exe', ['nfe-robo:ligar'], { detached: true, stdio: 'ignore' })
      p.on('error', erro); p.on('spawn', () => { p.unref(); certo() })
    })
    return { ok: true }
  },
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store')
  if (req.method !== 'POST') return res.status(405).json({ erro: 'Use POST' })
  if (!URL || !SECRET) return res.status(500).json({ erro: 'Servidor sem SUPABASE_URL / SUPABASE_SECRET_KEY nas variáveis de ambiente da Vercel.' })
  const c = createClient(URL, SECRET, { auth: { persistSession: false, autoRefreshToken: false } })
  const token = (req.headers.authorization || '').replace(/^Bearer\s+/i, '')
  const { data: { user } = {}, error } = token ? await c.auth.getUser(token) : { error: true }
  if (error || !user) return res.status(401).json({ erro: 'Sessão inválida. Entre de novo.' })
  if (!['admin', 'gestor'].includes(user.app_metadata?.papel) && !ADMINS.includes((user.email || '').toLowerCase())) return res.status(403).json({ erro: 'Apenas administradores e gestores.' })
  const { acao, ...dados } = req.body || {}
  if (!Object.hasOwn(ACOES, acao)) return res.status(400).json({ erro: 'Ação desconhecida' })
  try { return res.status(200).json(await ACOES[acao](c, dados, user)) }
  catch (e) {
    if (e instanceof Recusa) return res.status(400).json({ erro: e.message })
    console.error('[robo]', acao, e?.message || e)
    return res.status(500).json({ erro: e?.message || String(e) })
  }
}
