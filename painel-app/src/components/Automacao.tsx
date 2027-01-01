import { useCallback, useEffect, useRef, useState } from 'react'
import { Bot, CircleStop, FileCheck2, LoaderCircle, MonitorCheck, Play, Power, RefreshCw, Store } from 'lucide-react'
import { nf, sum } from '../lib/format'
import { apiRobo } from '../lib/remote'
import { SERVIDORES, siglaDe } from '../lib/servidores'
import { useToast } from './Toast'
import { Badge, Button, Card, CardHeader, Kpi, cx } from './ui'

type Tom = 'neutral' | 'accent' | 'ok' | 'warn'
interface Estado { visto_em: string | null; pc: string; master_control: boolean; bloqueado: boolean; servidores: string[]; ligado: boolean }
interface Execucao {
  id: number; inicio: string; fim: string; status: string; parar: boolean; detalhe: string
  criado_em: string; criado_email: string; iniciado_em: string | null; terminado_em: string | null
}
interface Item {
  servidor: string; status: string; etapa: number; etapa_nome: string; notas: number | null; importadas: number | null
  detalhe: string; iniciado_em: string | null; terminado_em: string | null
}
interface Linha { id: number; em: string; nivel: string; texto: string }
interface Importado { servidor: string; inicio: string; fim: string; notas: number; em: string }
interface Painel { estado: Estado; importados?: Importado[]; historico: Execucao[]; execucao: Execucao | null; itens: Item[]; log: Linha[] }

const EXEC: Record<string, [string, Tom]> = {
  na_fila: ['Na fila', 'warn'], rodando: ['Rodando', 'accent'], concluida: ['Concluída', 'ok'], com_falhas: ['Com pendências', 'warn'],
  cancelada: ['Cancelada', 'neutral'], interrompida: ['Interrompida', 'warn'],
}
const ITEM: Record<string, [string, Tom]> = {
  aguardando: ['Aguardando', 'neutral'], rodando: ['No servidor', 'accent'], importando: ['Importando', 'accent'], ok: ['Concluído', 'ok'],
  atencao: ['Conferir', 'warn'], falha: ['Falhou', 'warn'], cancelado: ['Não executado', 'neutral'],
}
const aberta = (e?: Execucao | null) => !!e && (e.status === 'na_fila' || e.status === 'rodando')
const acabou = (i: Item) => ['ok', 'atencao', 'falha', 'cancelado'].includes(i.status)

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const dataBr = (s: string) => s.split('-').reverse().join('/')
const periodo = (a: string, b: string) => a === b ? dataBr(a) : `${dataBr(a)} a ${dataBr(b)}`
const dataHora = (s: string) => new Date(s).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
function duracao(ini: string | null, fim: string | null) {
  if (!ini) return '—'
  const s = Math.max(0, Math.round(((fim ? new Date(fim).getTime() : Date.now()) - new Date(ini).getTime()) / 1000))
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}min ${s % 60}s` : `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}min`
}
// O dia de hoje fica de fora: a loja ainda está vendendo e o arquivo sairia incompleto
function atalhos(): [string, string, string][] {
  const h = new Date(), a = h.getFullYear(), m = h.getMonth(), ontem = iso(new Date(a, m, h.getDate() - 1))
  const l: [string, string, string][] = [['Ontem', ontem, ontem], ['Mês anterior', iso(new Date(a, m - 1, 1)), iso(new Date(a, m, 0))]]
  if (h.getDate() > 1) l.splice(1, 0, ['Mês atual até ontem', iso(new Date(a, m, 1)), ontem])
  return l
}
// Endereço que o Windows do PC do robô entende como "abra o agente" (robo/Instalar neste PC.bat).
// Num quadro escondido para a página não sair do lugar num PC que não conhece o endereço.
// No painel local quem abre é o servidor local: o navegador do VS Code não deixa a página abrir programas.
async function abrirAgente() {
  if (import.meta.env.DEV) { await apiRobo({ acao: 'ligar' }); return }
  const f = document.createElement('iframe')
  f.style.display = 'none'; f.src = 'nfe-robo:ligar'
  document.body.append(f); setTimeout(() => f.remove(), 60e3)
}
const campoData = 'h-10 w-40 rounded-xl border border-line bg-surface px-3 text-sm font-medium text-fg outline-none focus-visible:border-accent'

export function Automacao({ onTerminou }: { onTerminou: () => void }) {
  const toast = useToast()
  const [p, setP] = useState<Painel | null>(null)
  const [erro, setErro] = useState('')
  const [vendo, setVendo] = useState<number | null>(null)      // execução aberta na tela; null = a mais recente
  const [de, setDe] = useState(() => atalhos()[0][1])
  const [ate, setAte] = useState(() => atalhos()[0][2])
  const [marcados, setMarcados] = useState<Set<string>>(new Set())
  const [ocupado, setOcupado] = useState(false)
  const [ligando, setLigando] = useState<'' | 'sim' | 'falhou'>('')
  const pedido = useRef(0), rodava = useRef(false)
  const avisar = useRef(onTerminou); avisar.current = onTerminou

  const carregar = useCallback(async () => {
    const n = ++pedido.current
    try {
      const r = await apiRobo<Painel>({ acao: 'painel', id: vendo ?? undefined })
      if (n !== pedido.current) return           // já saiu um pedido mais novo
      setP(r); setErro('')
      const ativa = r.historico.some(aberta)
      if (rodava.current && !ativa) avisar.current()   // terminou: os números do painel mudaram
      rodava.current = ativa
    } catch (e) { if (n === pedido.current) setErro((e as Error).message) }
  }, [vendo])

  const estado = p?.estado, ativa = p?.historico.find(aberta)
  useEffect(() => {
    let t: ReturnType<typeof setTimeout>, vivo = true
    const ciclo = async () => {
      if (!document.hidden) await carregar()
      if (vivo) t = setTimeout(ciclo, rodava.current ? 5000 : 15000)
    }
    ciclo()
    return () => { vivo = false; clearTimeout(t) }
  }, [carregar])

  const ligado = !!estado?.ligado
  useEffect(() => {
    if (ligado) { setLigando(''); return }
    if (ligando !== 'sim') return
    const t = setInterval(carregar, 3000), fim = setTimeout(() => setLigando('falhou'), 45e3)
    return () => { clearInterval(t); clearTimeout(fim) }
  }, [ligando, ligado, carregar])

  const execucao = p?.execucao ?? null, itens = p?.itens ?? [], historico = p?.historico ?? []
  // a lista fixa aparece sempre; servidor novo cadastrado no robô entra no fim
  const nomes = SERVIDORES.map(([s]) => s), todos = [...nomes, ...(estado?.servidores ?? []).filter(s => !nomes.includes(s))]
  const grupos = new Map<string, string[]>()
  for (const s of todos) { const g = s.split(' ')[0]; grupos.set(g, [...(grupos.get(g) || []), s]) }
  const escolhidos = todos.filter(s => marcados.has(s)), ontem = atalhos()[0][1]
  const marcar = (l: string[], sim: boolean) => setMarcados(m => { const n = new Set(m); l.forEach(s => sim ? n.add(s) : n.delete(s)); return n })

  const semRobo = erro ? 'Sem resposta do servidor. Veja o aviso no alto da tela.'
    : !estado ? 'Verificando o robô…'
    : !estado.visto_em ? 'O robô ainda não está conectado a este painel.'
    : !estado.ligado ? ligando === 'sim' ? 'Ligando o robô… Se o navegador perguntar, clique em Abrir.'
      : ligando === 'falhou' ? `O robô não ligou. O botão Ligar robô só funciona no PC dele${estado.pc ? ` (${estado.pc})` : ''}. Veja se ele está ligado, com internet e com o Windows aberto.`
      : `O robô está desligado. Ele liga sozinho quando o Windows do PC dele${estado.pc ? ` (${estado.pc})` : ''} é aberto.`
    : estado.bloqueado ? 'A tela do PC do robô está bloqueada. Desbloqueie para ele conseguir trabalhar.'
    : !estado.master_control ? 'O Master Control está fechado no PC do robô. Abra e faça o login.' : ''
  const semPedido = ativa ? 'Já existe uma busca em andamento.'
    : !de || !ate ? 'Escolha a data inicial e a final.' : de > ate ? 'A data inicial é maior que a final.'
    : ate > ontem ? 'Escolha datas até ontem: o dia de hoje ainda não fechou.'
    : !escolhidos.length ? 'Escolha os servidores.' : ''

  async function agir(fn: () => Promise<unknown>, ok: string) {
    setOcupado(true)
    try { await fn(); toast(ok, { tone: 'ok' }); setVendo(null); await carregar() }
    catch (e) { toast((e as Error).message, { tone: 'erro' }) }
    setOcupado(false)
  }
  function iniciar() {
    if (!confirm(`Buscar os XMLs de ${periodo(de, ate)} em ${escolhidos.length} servidor(es)?\n\nO robô vai usar o mouse e o teclado do PC ${estado?.pc || 'dele'}: ninguém deve mexer nesse PC até terminar.`)) return
    agir(() => apiRobo({ acao: 'criar', inicio: de, fim: ate, servidores: escolhidos }), 'Pedido enviado. O robô começa em alguns segundos.')
  }
  async function ligar() {
    setLigando('sim')
    try { await abrirAgente() } catch (e) { setLigando(''); toast((e as Error).message, { tone: 'erro' }) }
  }
  function parar(e: Execucao) {
    if (confirm('Parar a busca? O robô termina a etapa atual e não segue para os próximos servidores.')) agir(() => apiRobo({ acao: 'parar', id: e.id }), 'Parada pedida.')
  }

  const prontos = itens.filter(acabou).length
  const pendentes = itens.filter(i => ['falha', 'atencao', 'cancelado'].includes(i.status)).map(i => i.servidor)
  const daExecucao = execucao ? periodo(execucao.inicio, execucao.fim) : 'nenhuma busca ainda'
  const [rotulo, tom] = execucao ? EXEC[execucao.status] || [execucao.status, 'neutral' as Tom] : ['', 'neutral' as Tom]

  return (
    <div className="anim-entrar flex flex-col gap-5">
      {erro && <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-warn-soft px-4 py-3 text-sm text-warn">
        <span>{erro}</span><Button size="sm" onClick={carregar}><RefreshCw className="size-3.5" />Tentar de novo</Button>
      </div>}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Robô" value={!p ? '—' : !estado?.ligado ? 'Desligado' : ativa ? 'Trabalhando' : 'Pronto'} icon={<Bot className="size-4" />} tone={estado?.ligado ? 'accent' : 'default'}
          sub={estado?.visto_em ? `${estado.pc || 'PC do robô'} · último sinal ${dataHora(estado.visto_em)}` : 'ainda não conectado'} />
        <Kpi label="Master Control" value={!estado?.ligado ? '—' : estado.master_control ? 'Aberto' : 'Fechado'} icon={<MonitorCheck className="size-4" />}
          sub={estado?.ligado && estado.bloqueado ? 'tela do PC bloqueada' : 'acesso aos servidores das lojas'} />
        <Kpi label={execucao ? 'Servidores desta busca' : 'Servidores'} value={execucao ? `${prontos} de ${itens.length}` : nf.format(todos.length)} icon={<Store className="size-4" />} sub={execucao ? `${daExecucao} · ${todos.length} cadastrados` : 'cadastrados'} />
        <Kpi label="Notas importadas" value={nf.format(sum(itens, i => i.importadas || 0))} icon={<FileCheck2 className="size-4" />} sub={daExecucao} />
      </div>

      <Card>
        <CardHeader title="Nova busca" hint="O robô entra em cada servidor escolhido e exporta os XMLs emitidos entre as duas datas." />
        <div className="flex flex-col gap-5 p-5">
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-sm text-muted">De <input type="date" className={campoData} value={de} max={ate && ate < ontem ? ate : ontem} onChange={e => setDe(e.target.value)} /></label>
            <label className="flex items-center gap-2 text-sm text-muted">até <input type="date" className={campoData} value={ate} min={de || undefined} max={ontem} onChange={e => setAte(e.target.value)} /></label>
            <div className="flex flex-wrap gap-2">{atalhos().map(([l, a, b]) => (
              <Button key={l} size="sm" aria-pressed={de === a && ate === b} className={de === a && ate === b ? 'border-accent! text-accent-strong!' : ''} onClick={() => { setDe(a); setAte(b) }}>{l}</Button>
            ))}</div>
          </div>

          <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-sm font-medium">Servidores <span className="num text-muted">({escolhidos.length} de {todos.length})</span></span>
              <Button size="sm" onClick={() => marcar(todos, escolhidos.length < todos.length)}>{escolhidos.length === todos.length ? 'Desmarcar todos' : 'Marcar todos'}</Button>
            </div>
            {[...grupos].map(([g, l]) => (
              <div key={g} className="flex flex-wrap items-center gap-2">
                <button type="button" onClick={() => marcar(l, !l.every(s => marcados.has(s)))} className="w-14 cursor-pointer text-left text-xs font-semibold text-muted hover:text-fg" title={`Marcar ou desmarcar todos ${g}`}>{g}</button>
                {l.map(s => (
                  <button key={s} type="button" aria-pressed={marcados.has(s)} onClick={() => marcar([s], !marcados.has(s))}
                    className={cx('h-9 cursor-pointer rounded-lg border px-3 text-xs transition-colors', marcados.has(s) ? 'border-accent bg-accent-soft text-accent-strong' : 'border-line bg-surface text-fg hover:bg-surface-2')}>
                    <b className="font-semibold">{s}</b>{siglaDe(s) && <span className="ml-1.5 opacity-70">{siglaDe(s)}</span>}
                  </button>
                ))}
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
            <Button variant="primary" onClick={iniciar} disabled={ocupado || !!semRobo || !!semPedido}>
              {ocupado ? <LoaderCircle className="size-4 animate-spin" /> : <Play className="size-4" />}Iniciar busca{escolhidos.length > 0 && ` (${escolhidos.length})`}
            </Button>
            {!erro && estado && !estado.ligado && <Button onClick={ligar} disabled={ligando === 'sim'}>
              {ligando === 'sim' ? <LoaderCircle className="size-4 animate-spin" /> : <Power className="size-4" />}{ligando === 'sim' ? 'Ligando…' : 'Ligar robô'}
            </Button>}
            <span className={cx('text-xs', semRobo ? 'text-warn' : 'text-muted')}>{semRobo || semPedido}</span>
          </div>
        </div>
      </Card>

      <Importados lista={p?.importados ?? []} todos={todos} />

      {execucao && <Card>
        <CardHeader title={<span className="flex flex-wrap items-center gap-2">Busca #{execucao.id} · {daExecucao} <Badge tone={tom}>{rotulo}</Badge>{aberta(execucao) && execucao.parar && <Badge tone="warn">Parando…</Badge>}</span>}
          hint={`Pedida por ${execucao.criado_email || '—'} em ${dataHora(execucao.criado_em)} · duração ${duracao(execucao.iniciado_em, execucao.terminado_em)}${execucao.detalhe ? ' · ' + execucao.detalhe : ''}`}
          action={aberta(execucao)
            ? <Button onClick={() => parar(execucao)} disabled={ocupado || execucao.parar}><CircleStop className="size-4" />Parar</Button>
            : pendentes.length > 0 && <Button onClick={() => { setDe(execucao.inicio); setAte(execucao.fim); setMarcados(new Set(pendentes)); window.scrollTo({ top: 0, behavior: 'smooth' }) }}><RefreshCw className="size-4" />Marcar pendentes ({pendentes.length})</Button>} />
        <div className="px-5 pt-4 pb-5">
          <div className="h-2 overflow-hidden rounded-full bg-surface-3" role="progressbar" aria-label="Servidores terminados" aria-valuenow={prontos} aria-valuemin={0} aria-valuemax={itens.length}>
            <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${itens.length ? prontos / itens.length * 100 : 0}%` }} />
          </div>
        </div>
        <div className="scroll-thin overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm">
            <thead><tr className="border-y border-line bg-surface-2 text-left text-[11px] font-semibold tracking-wider text-muted uppercase">
              <th className="px-5 py-2.5">Servidor</th><th className="px-3 py-2.5">Situação</th><th className="px-3 py-2.5">Etapa</th>
              <th className="px-3 py-2.5 text-right">Exportadas</th><th className="px-3 py-2.5 text-right">Importadas</th><th className="px-3 py-2.5">Tempo</th><th className="px-5 py-2.5">Detalhe</th>
            </tr></thead>
            <tbody>{itens.map(i => {
              const [r, t] = ITEM[i.status] || [i.status, 'neutral' as Tom]
              return (
                <tr key={i.servidor} className="border-b border-line last:border-0">
                  <td className="px-5 py-2.5 whitespace-nowrap"><b className="font-medium">{i.servidor}</b> <span className="text-xs text-muted">{siglaDe(i.servidor)}</span></td>
                  <td className="px-3 py-2.5"><Badge tone={t}>{(i.status === 'rodando' || i.status === 'importando') && <LoaderCircle className="size-3 animate-spin" />}{r}</Badge></td>
                  <td className="px-3 py-2.5 whitespace-nowrap text-muted">{i.etapa ? `${i.etapa} · ${i.etapa_nome}` : '—'}</td>
                  <td className="num px-3 py-2.5 text-right">{i.notas == null ? '—' : nf.format(i.notas)}</td>
                  <td className="num px-3 py-2.5 text-right">{i.importadas == null ? '—' : nf.format(i.importadas)}</td>
                  <td className="px-3 py-2.5 whitespace-nowrap text-muted">{duracao(i.iniciado_em, i.terminado_em)}</td>
                  <td className="max-w-md px-5 py-2.5 text-xs text-muted">{i.detalhe}</td>
                </tr>
              )
            })}</tbody>
          </table>
        </div>
      </Card>}

      {execucao && <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <Card className="min-w-0 self-start">
          <CardHeader title="Registro" hint="O que o robô fez, em ordem (últimas 300 linhas)." />
          <Registro linhas={p?.log ?? []} />
        </Card>
        <Card className="min-w-0 self-start">
          <CardHeader title="Histórico" hint="Últimas 20 buscas" />
          <ul className="mt-4 border-t border-line">{historico.map(e => (
            <li key={e.id} className="border-b border-line last:border-0">
              <button type="button" onClick={() => setVendo(e.id === historico[0].id ? null : e.id)} aria-current={execucao.id === e.id || undefined}
                className={cx('flex w-full cursor-pointer items-center justify-between gap-3 px-5 py-3 text-left hover:bg-surface-2', execucao.id === e.id && 'bg-surface-2')}>
                <span className="min-w-0"><span className="block text-sm font-medium">#{e.id} · {periodo(e.inicio, e.fim)}</span><span className="block truncate text-xs text-muted">{dataHora(e.criado_em)} · {e.criado_email}</span></span>
                <Badge tone={EXEC[e.status]?.[1]}>{EXEC[e.status]?.[0] || e.status}</Badge>
              </button>
            </li>
          ))}</ul>
        </Card>
      </div>}
    </div>
  )
}

function Importados({ lista, todos }: { lista: Importado[]; todos: string[] }) {
  const feitos = [...new Set([...todos, ...lista.map(i => i.servidor)])].filter(s => lista.some(i => i.servidor === s)), faltam = todos.filter(s => !feitos.includes(s))
  return (
    <Card>
      <CardHeader title="Servidores já importados" hint={`${feitos.length} de ${todos.length} servidores têm notas importadas pelo robô.`} />
      <div className="scroll-thin mt-4 max-h-96 overflow-auto">
        <table className="w-full min-w-[640px] text-sm">
          <thead><tr className="border-y border-line bg-surface-2 text-left text-[11px] font-semibold tracking-wider text-muted uppercase">
            <th className="px-5 py-2.5">Servidor</th><th className="px-3 py-2.5">Período extraído</th><th className="px-3 py-2.5 text-right">Notas no sistema</th><th className="px-5 py-2.5">Importado em</th>
          </tr></thead>
          <tbody>{feitos.flatMap(s => lista.filter(i => i.servidor === s).sort((a, b) => b.fim.localeCompare(a.fim) || a.inicio.localeCompare(b.inicio)).map((i, n) => (
            <tr key={`${s}|${i.inicio}|${i.fim}`} className={cx('border-line', n ? '' : 'border-t')}>
              <td className="px-5 py-2.5 whitespace-nowrap">{!n && <><b className="font-medium">{s}</b> <span className="text-xs text-muted">{siglaDe(s)}</span></>}</td>
              <td className="num px-3 py-2.5 whitespace-nowrap">{periodo(i.inicio, i.fim)}</td>
              <td className="num px-3 py-2.5 text-right">{nf.format(i.notas)}</td>
              <td className="px-5 py-2.5 whitespace-nowrap text-muted">{i.em ? dataHora(i.em) : '—'}</td>
            </tr>
          )))}</tbody>
        </table>
        {!lista.length && <p className="px-5 py-4 text-sm text-muted">Nenhum servidor importado pelo robô ainda.</p>}
      </div>
      {faltam.length > 0 && <p className="border-t border-line px-5 py-3 text-xs text-muted"><b className="font-medium text-fg">Ainda sem importação:</b> {faltam.join(', ')}</p>}
    </Card>
  )
}

function Registro({ linhas }: { linhas: Linha[] }) {
  const caixa = useRef<HTMLDivElement>(null), noFim = useRef(true)
  useEffect(() => { const c = caixa.current; if (c && noFim.current) c.scrollTop = c.scrollHeight }, [linhas])   // acompanha, menos se a pessoa subiu para ler
  return (
    <div ref={caixa} onScroll={e => { const c = e.currentTarget; noFim.current = c.scrollHeight - c.scrollTop - c.clientHeight < 40 }}
      className="scroll-thin mx-5 mt-4 mb-5 h-80 overflow-auto rounded-xl bg-surface-2 p-3 font-mono text-xs leading-relaxed">
      {linhas.length ? linhas.map(l => (
        <div key={l.id} className={cx('break-words', l.nivel === 'ERRO' ? 'text-danger' : l.nivel === 'WARN' ? 'text-warn' : 'text-muted')}>
          <span className="text-subtle">{new Date(l.em).toLocaleTimeString('pt-BR')}</span> {l.texto}
        </div>
      )) : <span className="text-subtle">Sem registro para mostrar.</span>}
    </div>
  )
}
