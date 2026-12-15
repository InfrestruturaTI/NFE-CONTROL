// Contas do caixa que ficaram sem nota autorizada. Lê o resultado da CONSULTA-CAUSAS-SEM-NOTA.sql
// copiado do SSMS (todas as grades juntas, com ou sem cabeçalho, separado por TAB ou ponto e vírgula).
// Cada grade é reconhecida pelo formato das linhas, então a ordem em que foram coladas não importa.

export type Causa = 'contingencia' | 'recusada' | 'evento' | 'delivery' | 'produto' | 'pane' | 'avulsa'
export const CAUSAS: Record<Causa, { nome: string; explica: string; fazer: string; cor: string }> = {
  evento: { nome: 'Evento ou conta grande', cor: '#E4572E', explica: 'Conta de R$ 3.000 ou mais, sem tentativa de emitir nota.', fazer: 'Confirmar com a contabilidade se foi faturada com outra nota.' },
  pane: { nome: 'Várias falhas no mesmo dia', cor: '#6366F1', explica: 'Sete ou mais contas sem nota no mesmo dia, sem outra causa aparente.', fazer: 'Ver com o suporte do caixa o que parou nesse dia.' },
  produto: { nome: 'Produto novo', cor: '#F59E0B', explica: 'A conta tem produto vendido antes de ele sair na primeira nota.', fazer: 'Conferir o cadastro fiscal do produto.' },
  contingencia: { nome: 'Contingência não autorizada', cor: '#C2341F', explica: 'Cupom emitido sem conexão que não aparece no FiscalGateway.', fazer: 'Consultar a chave na SEFAZ e acionar o suporte do caixa.' },
  recusada: { nome: 'Cupom sem autorização', cor: '#EC4899', explica: 'O caixa tentou emitir, mas não há nota autorizada.', fazer: 'Consultar a chave na SEFAZ e acionar o suporte do caixa.' },
  delivery: { nome: '99 Delivery', cor: '#0EA5E9', explica: 'Pedido do 99 Delivery sem tentativa de emitir nota.', fazer: 'Conferir a integração do aplicativo com o caixa.' },
  avulsa: { nome: 'Avulsa', cor: '#94A3B8', explica: 'Caso isolado, sem padrão claro.', fazer: 'Verificar a conta no caixa.' },
}

export interface Item { codigo: string; produto: string; qtd: number; valor: number }
export interface Conta {
  id: string; dia: string; hora: string; tentou: boolean; vendas: string
  itens: number; desconto: number; servico: number; consumo: number; total: number
  pagamentos: { forma: string; valor: number }[]
  causa: Causa; chave: string; numero: string; produtos: Item[]; novos: string[]
}
export interface Contingencia { mes: string; cupons: number; autorizados: number; pendentes: number }
export interface Produto { codigo: string; produto: string; primeiraVenda: string; primeiraNota: string; semNotaAntes: number; semNota: number; comNota: number }
export interface SemNota { contas: Conta[]; contingencia: Contingencia[]; produtos: Produto[]; temItens: boolean }

export const LIMITE_EVENTO = 3000
export const MINIMO_PANE = 7

const DIA = /^\d{4}-\d\d-\d\d$/, DH = /^\d{4}-\d\d-\d\d \d\d:\d\d/, INT = /^\d+$/
const num = (s: string) => { const t = (s || '').trim(); return Number(t.includes(',') ? t.replace(/\./g, '').replace(',', '.') : t) || 0 }
const r2 = (v: number) => Math.round(v * 100) / 100
const vazio = (s: string) => !s || s === 'NULL' ? '' : s

const pagar = (s: string) => [...vazio(s).matchAll(/(.+?) (-?\d+(?:\.\d+)?)(?:, |$)/g)].map(m => ({ forma: m[1], valor: +m[2] }))

export function lerSemNota(texto: string): SemNota {
  const base = new Map<string, Conta>()
  const cupons = new Map<string, { chave: string; numero: string }[]>()
  const itens = new Map<string, Item[]>()
  const conting = new Map<string, Contingencia>(), produtos = new Map<string, Produto>()
  let temItens = false

  for (const l of texto.replace(/^\uFEFF/, '').split(/\r?\n/)) {
    const c = l.split(l.includes('\t') ? '\t' : ';').map(x => x.trim().replace(/^"|"$/g, ''))
    if (c.length === 9 && DIA.test(c[0]) && DH.test(c[1]) && /VERIFICAR/.test(c[2])) {
      const [dia, hora, sit, vendas] = c, [it, desconto, servico, total] = c.slice(4, 8).map(num)
      const id = hora + '|' + vendas
      base.set(id, {
        id, dia, hora, vendas, tentou: sit.startsWith('3'), itens: it, desconto, servico, total, consumo: r2(it - desconto),
        pagamentos: pagar(c[8]), causa: 'avulsa', chave: '', numero: '', produtos: [], novos: [],
      })
    } else if (c.length === 7 && DH.test(c[0]) && /^\d{44}$/.test(c[4])) {
      const k = c[0] + '|' + num(c[1]).toFixed(2), lista = cupons.get(k) || []
      if (!lista.some(x => x.chave === c[4])) cupons.set(k, [...lista, { numero: vazio(c[2]), chave: c[4] }])
    } else if (c.length === 7 && DH.test(c[2]) && (c[3] === 'NULL' || DH.test(c[3])) && INT.test(c[4]) && INT.test(c[5]) && INT.test(c[6])) {
      produtos.set(c[0], { codigo: c[0], produto: c[1], primeiraVenda: c[2], primeiraNota: vazio(c[3]), semNotaAntes: +c[4], semNota: +c[5], comNota: +c[6] })
    } else if (c.length === 4 && /^\d{4}-\d\d$/.test(c[0]) && c.slice(1).every(x => INT.test(x)) && +c[1] === +c[2] + +c[3]) {
      conting.set(c[0], { mes: c[0], cupons: +c[1], autorizados: +c[2], pendentes: +c[3] })
    } else if (c.length === 10 && DIA.test(c[0]) && DH.test(c[1]) && INT.test(c[2])) {
      temItens = true
      const k = c[1] + '|' + c[2]
      itens.set(k, [...(itens.get(k) || []), { codigo: c[4], produto: c[5], qtd: num(c[6]), valor: num(c[7]) }])
    }
  }
  if (!base.size) throw new Error('Não encontrei a lista de contas sem nota. Copie todas as grades da CONSULTA-CAUSAS-SEM-NOTA.sql, incluindo a grade 6.')

  const contas = [...base.values()].sort((a, b) => b.hora.localeCompare(a.hora))
  for (const a of contas) {
    const cupom = a.tentou ? cupons.get(a.hora + '|' + a.total.toFixed(2))?.shift() : undefined
    if (cupom) { a.chave = cupom.chave; a.numero = cupom.numero }
    for (const [, venda] of a.vendas.matchAll(/(\d+) \(ficha/g)) a.produtos.push(...(itens.get(a.hora + '|' + venda) || []))
    a.novos = [...new Set(a.produtos.map(i => i.codigo))].filter(cod => {
      const p = produtos.get(cod)
      return !!p && (!p.primeiraNota || a.hora < p.primeiraNota)
    })
    a.causa = a.tentou ? (a.chave[34] === '9' ? 'contingencia' : 'recusada')
      : a.consumo >= LIMITE_EVENTO ? 'evento'
        : a.pagamentos.some(p => /^99\b/.test(p.forma)) ? 'delivery'
          : a.novos.length ? 'produto' : 'avulsa'
  }
  // o que sobrou sem explicação e se concentra num dia só é falha de emissão daquele dia
  const porDia = new Map<string, number>()
  for (const a of contas) if (a.causa === 'avulsa') porDia.set(a.dia, (porDia.get(a.dia) || 0) + 1)
  for (const a of contas) if (a.causa === 'avulsa' && porDia.get(a.dia)! >= MINIMO_PANE) a.causa = 'pane'

  return {
    contas, temItens, contingencia: [...conting.values()].sort((a, b) => a.mes.localeCompare(b.mes)),
    produtos: [...produtos.values()].sort((a, b) => b.primeiraVenda.localeCompare(a.primeiraVenda)),
  }
}
