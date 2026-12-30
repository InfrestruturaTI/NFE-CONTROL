// Banco central no Supabase (tabelas de supabase/INSTALAR-TUDO.sql)
import { createClient } from '@supabase/supabase-js'
import { API_ADMIN, API_ROBO, API_XML, SITE, SUPABASE_ANON_KEY, SUPABASE_URL } from '../config'
import { calcLacunas, type Cancelamento, type RawMes, type RawNote, type Resumo } from './data'
import { gz } from './db'

// Links dos e-mails (convite, recuperação de senha) chegam com #type=...; lido antes do cliente limpar a URL
export const linkInicial = (() => {
  const h = new URLSearchParams(location.hash.slice(1)), q = new URLSearchParams(location.search)
  return { tipo: h.get('type') || q.get('type') || '', erro: h.get('error_description') || q.get('error_description') || '' }
})()
if (linkInicial.erro) history.replaceState(null, '', location.pathname)

export const remoto = !!(SUPABASE_URL && SUPABASE_ANON_KEY)
// A sessão fica guardada por projeto: ao trocar de banco, nenhum login antigo é reaproveitado
const projeto = (SUPABASE_URL.match(/\/\/([^.]+)\./) || [])[1] || 'local'
export const CHAVE_SESSAO = 'nfce-auth-' + projeto
try { localStorage.removeItem('nfce-auth') } catch { /* sem localStorage */ }  // sessão do formato antigo (sem projeto)
export const sb = remoto ? createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: true, storageKey: CHAVE_SESSAO, flowType: 'implicit' } }) : null

// Para onde os links dos e-mails devem voltar
export const urlRetorno = () => location.protocol === 'file:' ? SITE : location.origin + location.pathname

// Chamadas às funções /api/admin e /api/robo (servidor), com a sessão do usuário logado
export const apiAdmin = <T>(corpo: Record<string, unknown>) => apiServidor<T>(API_ADMIN, { redirectTo: urlRetorno(), ...corpo })
export const apiRobo = <T>(corpo: Record<string, unknown>) => apiServidor<T>(API_ROBO, corpo)
async function apiServidor<T>(url: string, corpo: Record<string, unknown>): Promise<T> {
  const { data } = await cliente().auth.getSession()
  let r: Response
  try {
    r = await fetch(url, {
      method: 'POST',
      headers: { 'content-type': 'application/json', authorization: 'Bearer ' + (data.session?.access_token || '') },
      body: JSON.stringify(corpo),
    })
  } catch { throw new Error('Sem conexão com o servidor do painel.') }
  const j = await r.json().catch(() => ({ erro: `Resposta inválida do servidor (${r.status})` }))
  if (!r.ok) throw new Error(j.erro || r.statusText)
  return j as T
}

const POR_PAGINA = 1000
const COLUNAS = 'chave,cnpj,mes,loja,endereco,n,dh,total,descontos,icms,pagamentos,info,itens'

interface Linha {
  chave: string; cnpj: string; mes: string; loja: string; endereco: string; n: number; dh: string
  total: number; descontos: number; icms: number; pagamentos: [string, number][]; info: string
  itens: [string, string, number, number, number][]
}

const cliente = () => { if (!sb) throw new Error('Banco central não configurado'); return sb }
const falhou = (e: { message: string } | null) => { if (e) throw new Error(e.message) }

export function linhasDe(r: Pick<RawMes, 'cnpj' | 'mes' | 'loja' | 'end' | 'prods' | 'notes'>): Linha[] {
  return r.notes.map(n => ({
    chave: n[8], cnpj: r.cnpj, mes: r.mes, loja: r.loja, endereco: r.end, n: n[0], dh: n[1], total: n[2], descontos: n[3], icms: n[4],
    pagamentos: n[5], info: n[6], itens: n[7].map(([p, q, v, d]) => [r.prods[p][0], r.prods[p][1], q, v, d]),
  }))
}

function rawDe(cnpj: string, mes: string, rows: Linha[]): RawMes {
  const prods: [string, string][] = [], idx = new Map<string, number>()
  const notes = rows.map((l): RawNote => [l.n, l.dh, +l.total, +l.descontos, +l.icms, l.pagamentos, l.info,
    l.itens.map(([c, x, q, v, d]) => {
      const k = c + '|' + x
      if (!idx.has(k)) { idx.set(k, prods.length); prods.push([c, x]) }
      return [idx.get(k)!, q, v, d]
    }), l.chave])
  return { cnpj, mes, loja: rows[0]?.loja || '', end: rows[0]?.endereco || '', prods, notes, lacunas: calcLacunas(notes) }
}

const r2 = (v: number) => Math.round(v * 100) / 100
export async function resumoRemoto(): Promise<Resumo[]> {
  const { data, error } = await cliente().from('nfce_resumo').select('*')
  falhou(error)
  // canceladas/repetidas só existem depois da migração 005
  return (data || []).map(r => ({ cnpj: r.cnpj, mes: r.mes, loja: r.loja, end: r.endereco, notas: +r.notas, total: r2(+r.total),
    canceladas: +(r.canceladas || 0), cancelado: r2(+(r.total_cancelado || 0)),
    repetidas: +(r.repetidas || 0), repetido: r2(+(r.total_repetido || 0)) }))
}

// Recalcula no banco as repetidas (mesma venda do PDV em duas notas), uma loja por vez para não estourar o tempo limite
export async function marcarRepetidas(cnpjs: string[], progresso: (m: string) => void) {
  let n = 0
  for (const [i, cnpj] of cnpjs.entries()) {
    progresso(`Conferindo notas repetidas… loja ${i + 1} de ${cnpjs.length}`)
    const { data, error } = await cliente().rpc('nfce_marcar_repetidas', { p_cnpjs: [cnpj] })
    if (error) throw new Error(/nfce_marcar_repetidas|schema cache|function/i.test(error.message)
      ? 'o banco ainda não confere notas repetidas: rode supabase/005_canceladas.sql no SQL Editor do Supabase' : error.message)
    n += +(data || 0)
  }
  return n
}

// Notas válidas = sem cancelamento e sem repetição (view da migração 005). Sem a migração, lê a tabela inteira.
let tabelaNotas: Promise<string> | undefined
const notasAtivas = () => tabelaNotas ||= (async () => {
  const { error } = await cliente().from('nfce_notas_ativas').select('chave', { head: true }).limit(1)
  return error ? 'nfce_notas' : 'nfce_notas_ativas'
})()

// Funções da migração 007 (notas compactas). Sem ela, o painel continua usando as tabelas antigas.
const semFuncao = (e: { code?: string; message: string } | null) => !!e && (e.code === 'PGRST202' || /could not find the function|schema cache/i.test(e.message))

async function mesCompacto(cnpj: string, mes: string): Promise<Linha[] | null> {
  const c = cliente(), ler = (i: number) => c.rpc('nfce_mes', { p_cnpj: cnpj, p_mes: mes, p_limite: POR_PAGINA, p_offset: i * POR_PAGINA })
  const r0 = await ler(0)
  if (semFuncao(r0.error)) return null
  falhou(r0.error)
  const linhas = (r0.data || []) as Linha[]
  if (linhas.length < POR_PAGINA) return linhas
  const { data, error } = await c.from('nfce_resumo').select('notas').eq('cnpj', cnpj).eq('mes', mes).single()
  falhou(error)
  const fila = Array.from({ length: Math.ceil(+data!.notas / POR_PAGINA) - 1 }, (_, i) => i + 1), partes: Linha[][] = []
  await Promise.all(Array.from({ length: 4 }, async () => {
    for (let i; (i = fila.shift());) { const r = await ler(i); falhou(r.error); partes[i] = (r.data || []) as Linha[] }
  }))
  return linhas.concat(...partes.filter(Boolean))
}

// Espaço do banco; null se a migração 007 ainda não foi aplicada
export interface Espaco { usado: number; parar_em: number; limite: number }
export async function espacoRemoto(): Promise<Espaco | null> {
  const { data, error } = await cliente().rpc('nfce_espaco')
  return error ? null : data as Espaco
}

export async function mesRemoto(cnpj: string, mes: string): Promise<RawMes> {
  const compacto = await mesCompacto(cnpj, mes)
  if (compacto?.length) return rawDe(cnpj, mes, compacto)
  if (compacto) throw new Error('Sem notas deste mês para esta loja')
  const c = cliente(), tabela = await notasAtivas()
  const { count, error } = await c.from(tabela).select('chave', { count: 'exact', head: true }).eq('cnpj', cnpj).eq('mes', mes)
  falhou(error)
  if (!count) throw new Error('Sem notas deste mês para esta loja')
  const partes = await Promise.all(Array.from({ length: Math.ceil(count / POR_PAGINA) }, async (_, i) => {
    const r = await c.from(tabela).select(COLUNAS).eq('cnpj', cnpj).eq('mes', mes).order('chave').range(i * POR_PAGINA, (i + 1) * POR_PAGINA - 1)
    falhou(r.error)
    return (r.data || []) as Linha[]
  }))
  return rawDe(cnpj, mes, partes.flat())
}

// Envia em lotes; notas que já estão no banco são ignoradas (nada é sobrescrito)
export async function enviarNotas(rows: Linha[], progresso: (m: string) => void) {
  const c = cliente()
  for (let i = 0; i < rows.length; i += 500) {
    progresso(`Enviando notas para o banco… ${Math.min(i + 500, rows.length).toLocaleString('pt-BR')} de ${rows.length.toLocaleString('pt-BR')}`)
    const lote = rows.slice(i, i + 500)
    let { error } = await c.rpc('nfce_importar', { p: lote })
    if (semFuncao(error)) ({ error } = await c.from('nfce_notas').upsert(lote, { onConflict: 'chave', ignoreDuplicates: true }))
    falhou(error)
  }
}

// Cancelamentos ficam numa tabela própria (as notas nunca são alteradas); repetidos são ignorados
export async function enviarCanceladas(rows: Cancelamento[], progresso: (m: string) => void) {
  const c = cliente()
  for (let i = 0; i < rows.length; i += 500) {
    progresso(`Registrando notas canceladas… ${Math.min(i + 500, rows.length).toLocaleString('pt-BR')} de ${rows.length.toLocaleString('pt-BR')}`)
    const { error } = await c.from('nfce_canceladas').upsert(rows.slice(i, i + 500), { onConflict: 'chave', ignoreDuplicates: true })
    if (error && /nfce_canceladas|schema cache|does not exist/i.test(error.message))
      throw new Error('O banco ainda não guarda cancelamentos: rode supabase/005_canceladas.sql no SQL Editor do Supabase e importe de novo.')
    falhou(error)
  }
}

// ---------- XMLs: arquivo compacto (API_XML), nunca nas tabelas do banco ----------
const base64 = async (b: Blob) => {
  const u = new Uint8Array(await b.arrayBuffer())
  let s = ''
  for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000))
  return btoa(s)
}
async function apiXml<T>(corpo: Record<string, unknown>): Promise<T> {
  const { data } = await cliente().auth.getSession()
  let r: Response
  try {
    r = await fetch(API_XML, {
      method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + (data.session?.access_token || '') }, body: JSON.stringify(corpo),
    })
  } catch { throw new Error('O arquivo de XMLs não respondeu. Veja se o sistema local continua aberto.') }
  const j = await r.json().catch(() => ({ erro: `Resposta inválida do arquivo de XMLs (${r.status})` }))
  if (!r.ok) throw new Error(j.erro || r.statusText)
  return j as T
}

export async function enviarXmls(xmls: [string, Blob][], progresso: (m: string) => void) {
  // em ordem de chave (pacotes sem sobreposição) e em lotes que cabem no limite de 4,5 MB por pedido da Vercel
  const ordem = [...xmls].sort((a, b) => a[0] < b[0] ? -1 : 1), limite = 3e6
  for (let i = 0; i < ordem.length;) {
    let j = i, t = 0
    while (j < ordem.length && j - i < 500 && (j === i || t + ordem[j][1].size * 1.4 < limite)) t += ordem[j++][1].size * 1.4
    progresso(`Guardando XMLs no arquivo… ${j.toLocaleString('pt-BR')} de ${ordem.length.toLocaleString('pt-BR')}`)
    await apiXml({ guardar: await Promise.all(ordem.slice(i, j).map(async ([chave, b]) => ({ chave, gz: await base64(b) }))) })
    i = j
  }
}

// Procura no arquivo e, para o que ainda não estiver lá, no banco (XMLs antigos)
export async function xmlsRemotos(chaves: string[]): Promise<Map<string, string>> {
  const mapa = new Map<string, string>(API_XML ? Object.entries((await apiXml<{ xmls: Record<string, string> }>({ chaves })).xmls) : [])
  const faltam = chaves.filter(c => !mapa.has(c))
  if (!faltam.length) return mapa
  const { data, error } = await cliente().from('nfce_xml').select('chave,xml_gz').in('chave', faltam)
  falhou(error)
  for (const r of data || []) mapa.set(r.chave, await gz(new Blob([Uint8Array.from(atob(r.xml_gz), ch => ch.charCodeAt(0))])).text())
  return mapa
}
export const xmlRemoto = async (chave: string): Promise<string | null> => (await xmlsRemotos([chave])).get(chave) ?? null
