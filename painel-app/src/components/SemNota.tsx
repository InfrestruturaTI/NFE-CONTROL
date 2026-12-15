import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Banknote, ChevronLeft, ChevronRight, CircleAlert, ClipboardPaste, Copy, FileSpreadsheet, FileWarning, FileX2, RefreshCw, Search, Upload, WifiOff, X } from 'lucide-react'
import { csv, carimbo } from '../lib/busca'
import { brl, mesCurto, mesLabel, nf, pct, qf, sum } from '../lib/format'
import { baixar } from '../lib/pdf'
import { CAUSAS, lerSemNota, type Causa, type Conta } from '../lib/semnota'
import { Barras } from './charts'
import { useToast } from './Toast'
import { Badge, Button, Card, CardHeader, Kpi, Segmented, Select, cx } from './ui'

const POR_PAGINA = 25
const ORDEM: Causa[] = ['contingencia', 'recusada', 'evento', 'pane', 'produto', 'delivery', 'avulsa']
const data = (s: string) => `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}`
const dataHora = (s: string) => s ? `${data(s)} ${s.slice(11, 16)}` : '—'
const formas = (c: Conta) => [...new Set(c.pagamentos.map(p => p.forma))].join(' + ') || '—'

function Etiqueta({ causa }: { causa: Causa }) {
  return <span className="inline-flex items-center gap-1.5 text-xs font-medium whitespace-nowrap"><span className="size-2 rounded-full" style={{ background: CAUSAS[causa].cor }} />{CAUSAS[causa].nome}</span>
}

function Carregar({ onTexto, onCancelar }: { onTexto: (t: string) => void; onCancelar?: () => void }) {
  const [texto, setTexto] = useState('')
  const arq = useRef<HTMLInputElement>(null)
  return (
    <Card className="flex flex-col gap-4 p-5">
      <div>
        <h2 className="text-[15px] font-semibold tracking-tight">Carregar o resultado da consulta</h2>
        <p className="mt-1 text-sm text-muted">Rode <span className="font-mono text-xs">CONSULTA-CAUSAS-SEM-NOTA.sql</span> no SSMS, copie todas as grades e cole abaixo, ou escolha um arquivo .txt com o resultado. O resultado carregado substitui o anterior e fica guardado só neste navegador.</p>
      </div>
      <textarea value={texto} onChange={e => setTexto(e.target.value)} rows={6} aria-label="Resultado da consulta" placeholder="Cole aqui o resultado do SSMS"
        className="scroll-thin w-full rounded-xl border border-line bg-surface-2 p-3 font-mono text-xs outline-none placeholder:text-subtle focus:border-accent focus:bg-surface" />
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" disabled={!texto.trim()} onClick={() => onTexto(texto)}><ClipboardPaste className="size-4" />Carregar texto colado</Button>
        <Button onClick={() => arq.current?.click()}><Upload className="size-4" />Escolher arquivo</Button>
        {onCancelar && <Button variant="ghost" onClick={onCancelar}>Cancelar</Button>}
        <input ref={arq} type="file" accept=".txt,.csv" hidden onChange={async e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onTexto(await lerArquivo(f)) }} />
      </div>
    </Card>
  )
}

// O SSMS salva em UTF-8, UTF-16 ou na codificação do Windows
async function lerArquivo(f: File) {
  const b = new Uint8Array(await f.arrayBuffer())
  if (b[0] === 0xFF && b[1] === 0xFE) return new TextDecoder('utf-16le').decode(b)
  try { return new TextDecoder('utf-8', { fatal: true }).decode(b) } catch { return new TextDecoder('windows-1252').decode(b) }
}

export function SemNota({ uid, arquivo }: { uid: string; arquivo: File | null }) {
  const toast = useToast()
  const chaveLocal = 'semnota-' + uid
  const [texto, setTexto] = useState(() => { try { return localStorage.getItem(chaveLocal) || '' } catch { return '' } })
  const [carregando, setCarregando] = useState(false)
  const [causa, setCausa] = useState<Causa | ''>('')
  const [mes, setMes] = useState('')
  const [forma, setForma] = useState('')
  const [q, setQ] = useState('')
  const [ordem, setOrdem] = useState<'recentes' | 'maior'>('recentes')
  const [met, setMet] = useState<'n' | 'v'>('n')
  const [page, setPage] = useState(0)
  const [aberta, setAberta] = useState<Conta | null>(null)
  const fechar = useCallback(() => setAberta(null), [])

  const D = useMemo(() => { try { return texto ? lerSemNota(texto) : null } catch { return null } }, [texto])

  const receber = useCallback((t: string) => {
    let n: number
    try { n = lerSemNota(t).contas.length } catch (e) { toast((e as Error).message, { tone: 'erro', fixo: true }); return }
    let guardou = true
    try { localStorage.setItem(chaveLocal, t) } catch { guardou = false }
    setTexto(t); setCarregando(false); setCausa(''); setMes(''); setForma(''); setQ(''); setPage(0)
    toast(guardou ? <><b>{nf.format(n)} contas sem nota carregadas.</b></> : <><b>{nf.format(n)} contas carregadas</b>, mas não couberam no navegador: será preciso carregar de novo na próxima vez.</>, { tone: guardou ? 'ok' : 'erro' })
  }, [chaveLocal, toast])
  useEffect(() => { if (arquivo) lerArquivo(arquivo).then(receber) }, [arquivo, receber])

  const contas = D?.contas || []
  const valor = (cs: Conta[]) => met === 'v' ? sum(cs, c => c.consumo) : cs.length
  const meses = useMemo(() => {
    const ms = contas.map(c => c.dia.slice(0, 7)).sort(), r: string[] = []
    if (!ms.length) return r
    for (let [a, m] = ms[0].split('-').map(Number); ;) {
      const k = `${a}-${String(m).padStart(2, '0')}`
      r.push(k)
      if (k >= ms[ms.length - 1]) return r
      if (++m > 12) { m = 1; a++ }
    }
  }, [contas])
  const listaFormas = useMemo(() => [...new Set(contas.flatMap(c => c.pagamentos.map(p => p.forma)))].sort(), [contas])

  // cada quadro ignora o próprio filtro, para continuar mostrando as outras opções
  const passa = (c: Conta, fora?: 'causa' | 'mes') => {
    const t = q.trim().toLowerCase()
    return (fora === 'causa' || !causa || c.causa === causa) && (fora === 'mes' || !mes || c.dia.startsWith(mes))
      && (!forma || c.pagamentos.some(p => p.forma === forma))
      && (!t || c.vendas.toLowerCase().includes(t) || c.numero.includes(t) || c.chave.includes(t) || data(c.dia).includes(t)
        || c.produtos.some(i => i.produto.toLowerCase().includes(t) || i.codigo === t))
  }
  const lista = contas.filter(c => passa(c))
  if (ordem === 'maior') lista.sort((a, b) => b.total - a.total)
  const doMes = contas.filter(c => passa(c, 'mes')), dasCausas = contas.filter(c => passa(c, 'causa'))
  const porCausa = ORDEM.map(k => ({ k, cs: dasCausas.filter(c => c.causa === k) })).filter(x => x.cs.length || x.k === causa)
  const maior = Math.max(1, ...porCausa.map(x => valor(x.cs)))
  const pages = Math.max(1, Math.ceil(lista.length / POR_PAGINA)), pg = Math.min(page, pages - 1)
  const filtrado = !!(causa || mes || forma || q.trim())
  const urgentes = lista.filter(c => c.tentou)
  const filtrar = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(0) }

  if (!D) return <div className="anim-entrar"><Carregar onTexto={receber} /></div>

  function exportar() {
    const n = (v: number) => v.toFixed(2).replace('.', ',')
    baixar(`contas-sem-nota-${carimbo()}.csv`, csv([
      ['Dia', 'Fechamento', 'Causa provável', 'Tentou emitir', 'Vendas', 'Itens', 'Desconto', 'Serviço', 'Total', 'Pagamentos', 'Nº do cupom', 'Chave', 'Produtos'],
      ...lista.map(c => [data(c.dia), dataHora(c.hora), CAUSAS[c.causa].nome, c.tentou ? 'Sim' : 'Não', c.vendas, n(c.itens), n(c.desconto), n(c.servico), n(c.total),
        c.pagamentos.map(p => `${p.forma} ${n(p.valor)}`).join(' + '), c.numero, c.chave ? `="${c.chave}"` : '', c.produtos.map(i => `${qf.format(i.qtd)}x ${i.produto}`).join(', ')]),
    ]), 'text/csv;charset=utf-8')
  }

  return (
    <div className="anim-entrar flex flex-col gap-5">
      {carregando && <Carregar onTexto={receber} onCancelar={() => setCarregando(false)} />}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted">
          {filtrado ? <>Mostrando <b className="text-fg">{nf.format(lista.length)}</b> de {nf.format(contas.length)} contas</> : <>Contas de {data(contas[contas.length - 1].dia)} a {data(contas[0].dia)}</>}
          {filtrado && <button className="ml-3 cursor-pointer font-medium text-accent hover:underline" onClick={() => { setCausa(''); setMes(''); setForma(''); setQ(''); setPage(0) }}>Limpar filtros</button>}
        </p>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => setCarregando(true)}><RefreshCw className="size-4" />Atualizar dados</Button>
          <Button onClick={exportar} disabled={!lista.length}><FileSpreadsheet className="size-4" />CSV</Button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Contas sem nota" value={nf.format(lista.length)} sub="pagas no caixa, sem nota autorizada" icon={<FileX2 className="size-4" />} tone="accent" />
        <Kpi label="Consumo sem nota" value={brl.format(sum(lista, c => c.consumo))} sub={`mais ${brl.format(sum(lista, c => c.servico))} de serviço`} icon={<Banknote className="size-4" />} />
        <Kpi label="Eventos e contas grandes" value={brl.format(sum(lista.filter(c => c.causa === 'evento'), c => c.consumo))} sub={`${nf.format(lista.filter(c => c.causa === 'evento').length)} contas de R$ 3.000 ou mais`} icon={<FileWarning className="size-4" />} />
        <Kpi label="Cupons sem autorização" value={nf.format(urgentes.length)} sub={`${brl.format(sum(urgentes, c => c.total))} · conferir na SEFAZ`} icon={<WifiOff className="size-4" />} />
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader title="Por causa provável" hint="Clique em uma causa para filtrar" action={<Segmented size="sm" value={met} onChange={setMet} options={[['n', 'Contas'], ['v', 'Valor']]} />} />
          <ul className="flex flex-col gap-1 p-3">
            {porCausa.map(({ k, cs }) => (
              <li key={k}>
                <button onClick={() => filtrar(setCausa)(causa === k ? '' : k)} aria-pressed={causa === k} title={CAUSAS[k].explica}
                  className={cx('flex w-full cursor-pointer flex-col gap-1.5 rounded-xl px-3 py-2 text-left transition-colors hover:bg-surface-2', causa === k && 'bg-surface-2 ring-1 ring-line', causa && causa !== k && 'opacity-50')}>
                  <span className="flex w-full items-baseline justify-between gap-3 text-sm">
                    <span className="font-medium">{CAUSAS[k].nome}</span>
                    <span className="num text-right text-xs text-muted"><b className="text-sm text-fg">{met === 'v' ? brl.format(valor(cs)) : nf.format(cs.length)}</b> · {met === 'v' ? `${nf.format(cs.length)} ${cs.length === 1 ? 'conta' : 'contas'}` : brl.format(sum(cs, c => c.consumo))}</span>
                  </span>
                  <span className="h-1.5 w-full overflow-hidden rounded-full bg-surface-3"><span className="block h-full rounded-full" style={{ width: `${valor(cs) / maior * 100}%`, background: CAUSAS[k].cor }} /></span>
                </button>
              </li>
            ))}
          </ul>
          {causa && <p className="mx-5 mb-5 rounded-xl bg-surface-2 p-3 text-xs text-muted"><b className="text-fg">{CAUSAS[causa].explica}</b> {CAUSAS[causa].fazer}</p>}
        </Card>
        <Card>
          <CardHeader title={met === 'v' ? 'Consumo sem nota por mês' : 'Contas sem nota por mês'} hint="Clique em um mês para filtrar" />
          <div className="p-3 pt-4">
            <Barras altura={290} selecionado={mes || null} onSelect={k => filtrar(setMes)(mes === k ? '' : k)} data={meses.map(m => {
              const cs = doMes.filter(c => c.dia.startsWith(m))
              return { key: m, label: mesCurto(m), value: valor(cs), tip: <><b>{mesLabel(m)}</b><div className="num">{nf.format(cs.length)} contas · {brl.format(sum(cs, c => c.consumo))}</div></> }
            })} />
          </div>
        </Card>
      </div>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5 pb-4">
          <h2 className="text-[15px] font-semibold tracking-tight">Contas <span className="font-normal text-muted">· {nf.format(lista.length)}</span></h2>
          <div className="flex w-full flex-wrap items-center gap-2 lg:w-auto">
            <label className="relative w-full sm:w-72">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
              <input value={q} onChange={e => filtrar(setQ)(e.target.value)} aria-label="Buscar conta" placeholder="Venda, ficha, produto, data ou chave"
                className="h-10 w-full rounded-xl border border-line bg-surface-2 pr-3 pl-9 text-sm outline-none placeholder:text-subtle focus:border-accent focus:bg-surface" />
            </label>
            <Select className="min-w-0 flex-1 sm:w-48 sm:flex-none" value={forma} onChange={e => filtrar(setForma)(e.target.value)} aria-label="Forma de pagamento">
              <option value="">Todo pagamento</option>{listaFormas.map(f => <option key={f}>{f}</option>)}
            </Select>
            <Select className="min-w-0 flex-1 sm:w-40 sm:flex-none" value={ordem} onChange={e => filtrar(setOrdem)(e.target.value as typeof ordem)} aria-label="Ordem">
              <option value="recentes">Mais recentes</option><option value="maior">Maior valor</option>
            </Select>
          </div>
        </div>
        <div className="scroll-thin overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm">
            <thead>
              <tr className="border-y border-line bg-surface-2 text-left text-[11px] font-semibold tracking-wider text-muted uppercase">
                <th className="px-5 py-2.5">Fechamento</th><th className="px-3 py-2.5">Venda</th><th className="px-3 py-2.5">Causa provável</th>
                <th className="px-3 py-2.5">Pagamento</th><th className="px-3 py-2.5 text-right">Serviço</th><th className="px-5 py-2.5 text-right">Total</th>
              </tr>
            </thead>
            <tbody>
              {lista.slice(pg * POR_PAGINA, (pg + 1) * POR_PAGINA).map(c => (
                <tr key={c.id} onClick={() => setAberta(c)} tabIndex={0} onKeyDown={e => e.key === 'Enter' && setAberta(c)} className="cursor-pointer border-b border-line last:border-0 hover:bg-surface-2">
                  <td className="px-5 py-3 font-mono text-xs whitespace-nowrap text-muted">{dataHora(c.hora)}</td>
                  <td className="max-w-56 truncate px-3 py-3" title={c.vendas}>{c.vendas}</td>
                  <td className="px-3 py-3"><Etiqueta causa={c.causa} /></td>
                  <td className="max-w-56 truncate px-3 py-3 text-muted">{formas(c)}</td>
                  <td className="num px-3 py-3 text-right text-muted">{brl.format(c.servico)}</td>
                  <td className="num px-5 py-3 text-right font-semibold">{brl.format(c.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!lista.length && <p className="py-12 text-center text-sm text-muted">Nenhuma conta com esses filtros.</p>}
        </div>
        <div className="flex items-center justify-between gap-3 border-t border-line px-5 py-3 text-sm text-muted">
          <span>Página {pg + 1} de {pages}</span>
          <div className="flex gap-2">
            <Button size="sm" disabled={pg === 0} onClick={() => setPage(pg - 1)}><ChevronLeft className="size-4" />Anterior</Button>
            <Button size="sm" disabled={pg >= pages - 1} onClick={() => setPage(pg + 1)}>Próxima<ChevronRight className="size-4" /></Button>
          </div>
        </div>
      </Card>

      {(D.contingencia.length > 0 || D.produtos.length > 0) && <p className="-mb-2 text-xs text-muted">Os quadros abaixo mostram o período inteiro e não seguem os filtros.</p>}
      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-5">
        {D.contingencia.length > 0 && (
          <Card className="xl:col-span-2">
            <CardHeader title="Cupons em contingência por mês" hint="Emitidos sem conexão com a SEFAZ. Muitos cupons indicam queda de conexão." />
            <div className="p-3 pt-4">
              <Barras altura={240} data={D.contingencia.map(m => ({
                key: m.mes, label: mesCurto(m.mes), value: m.cupons,
                tip: <><b>{mesLabel(m.mes)}</b><div className="num">{nf.format(m.cupons)} em contingência</div><div className="num">{nf.format(m.autorizados)} autorizados depois</div>{m.pendentes > 0 && <div className="num font-semibold text-danger">{nf.format(m.pendentes)} sem autorização</div>}</>,
              }))} />
            </div>
            {D.contingencia.filter(m => m.pendentes).map(m => (
              <p key={m.mes} className="mx-5 mb-5 flex items-start gap-2 rounded-xl bg-accent-soft p-3 text-xs text-danger"><CircleAlert className="size-4 shrink-0" />{mesLabel(m.mes)}: {nf.format(m.pendentes)} de {nf.format(m.cupons)} cupons ({pct(m.pendentes / m.cupons)}) continuam sem autorização.</p>
            ))}
          </Card>
        )}
        {D.produtos.length > 0 && (
          <Card className="xl:col-span-3">
            <CardHeader title={<>Produtos vendidos antes da primeira nota <span className="font-normal text-muted">· {nf.format(D.produtos.length)}</span></>} hint="Provável cadastro fiscal incompleto no lançamento do produto" />
            <div className="scroll-thin mt-4 max-h-[340px] overflow-auto">
              <table className="w-full min-w-[560px] text-sm">
                <thead className="sticky top-0">
                  <tr className="bg-surface-2 text-left text-[11px] font-semibold tracking-wider text-muted uppercase">
                    <th className="px-5 py-2.5">Produto</th><th className="px-3 py-2.5">Primeira venda</th><th className="px-3 py-2.5">Primeira nota</th><th className="px-5 py-2.5 text-right">Contas sem nota</th>
                  </tr>
                </thead>
                <tbody>
                  {[...D.produtos].sort((a, b) => +!!a.primeiraNota - +!!b.primeiraNota).map(p => (
                    <tr key={p.codigo} className="border-b border-line last:border-0">
                      <td className="px-5 py-2.5"><div className="font-medium">{p.produto}</div><div className="font-mono text-[11px] text-subtle">cód {p.codigo}</div></td>
                      <td className="px-3 py-2.5 font-mono text-xs whitespace-nowrap text-muted">{dataHora(p.primeiraVenda)}</td>
                      <td className="px-3 py-2.5 font-mono text-xs whitespace-nowrap text-muted">{p.primeiraNota ? dataHora(p.primeiraNota) : <Badge tone="warn">nunca saiu em nota</Badge>}</td>
                      <td className="num px-5 py-2.5 text-right">{nf.format(p.semNota)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )}
      </div>

      {aberta && <Gaveta conta={aberta} temItens={D.temItens} onClose={fechar} />}
    </div>
  )
}

function Gaveta({ conta: c, temItens, onClose }: { conta: Conta; temItens: boolean; onClose: () => void }) {
  const toast = useToast()
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', k)
    return () => document.removeEventListener('keydown', k)
  }, [onClose])
  const copiar = () => navigator.clipboard.writeText(c.chave).then(() => toast('Chave copiada.', { tone: 'ok' }), () => toast('Não foi possível copiar a chave.', { tone: 'erro' }))
  const resumo: [string, number][] = [['Itens', c.itens], ['Desconto', -c.desconto], ['Serviço', c.servico]]

  return createPortal(<>
    <div className="anim-fade fixed inset-0 z-40 bg-black/30 backdrop-blur-[2px]" onClick={onClose} />
    <aside className="anim-gaveta fixed inset-y-0 right-0 z-40 flex w-full max-w-md flex-col border-l border-line bg-surface shadow-2xl" role="dialog" aria-label="Conta sem nota">
      <header className="flex items-start justify-between gap-3 border-b border-line p-6">
        <div className="flex min-w-0 flex-col gap-1.5">
          <span className="font-mono text-[11px] tracking-wider text-muted uppercase">Venda {c.vendas}</span>
          <span className="num text-3xl font-semibold tracking-tight">{brl.format(c.total)}</span>
          <span className="text-sm text-muted">Fechada em {dataHora(c.hora)}</span>
        </div>
        <button aria-label="Fechar" autoFocus onClick={onClose} className="cursor-pointer rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-fg"><X className="size-5" /></button>
      </header>
      <div className="scroll-thin flex-1 overflow-y-auto p-6">
        <div className="flex flex-col gap-1.5 rounded-xl bg-surface-2 p-4 text-sm">
          <Etiqueta causa={c.causa} />
          <p className="text-muted">{CAUSAS[c.causa].explica}</p>
          <p>{CAUSAS[c.causa].fazer}</p>
        </div>
        {c.chave && (
          <div className="mt-4 rounded-xl border border-line p-4 text-sm">
            <div className="flex items-center justify-between gap-3"><span className="font-medium">Cupom nº {c.numero}</span><Button size="sm" onClick={copiar}><Copy className="size-3.5" />Copiar chave</Button></div>
            <p className="mt-2 font-mono text-[11px] break-all text-muted">{c.chave}</p>
          </div>
        )}
        <dl className="mt-4 flex flex-col gap-2 rounded-xl bg-surface-2 p-4 text-sm">
          {resumo.map(([k, v]) => <div key={k} className="flex justify-between gap-3"><dt className="text-muted">{k}</dt><dd className="num">{brl.format(v || 0)}</dd></div>)}
          <div className="my-1 border-t border-line" />
          {c.pagamentos.map((p, i) => <div key={i} className="flex justify-between gap-3"><dt className="text-muted">{p.forma}</dt><dd className="num font-medium">{brl.format(p.valor)}</dd></div>)}
        </dl>
        <h3 className="mt-6 text-sm font-semibold">Produtos</h3>
        {!c.produtos.length && <p className="mt-2 text-sm text-muted">{temItens ? 'Nenhum produto encontrado para esta conta.' : 'O resultado carregado não traz os produtos. Rode a versão atual da consulta.'}</p>}
        <ul>
          {c.produtos.map((i, k) => (
            <li key={k} className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 border-b border-line py-3 text-sm last:border-0">
              <span className="font-medium">{i.produto} {c.novos.includes(i.codigo) && <Badge tone="warn">ainda sem nota</Badge>}</span>
              <span className="num text-right">{brl.format(i.valor)}</span>
              <span className="font-mono text-[11px] text-muted">{qf.format(i.qtd)} un · cód {i.codigo}</span>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  </>, document.body)
}
