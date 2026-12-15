// XMLs compactados no Storage do Supabase (bucket privado "xml" + índice nfce_pacotes, migração 008).
// Só roda no servidor: precisa da chave secret. Mesmo formato de scripts/arquivo-xml.mjs.
import { randomUUID } from 'node:crypto'
import { abrirBloco, montarPack } from './arquivo-xml.mjs'

const LIMITE = 900e6   // para antes de 1 GB (plano gratuito)
const falhou = (e, onde) => { if (e) throw new Error(onde + ': ' + e.message) }

export async function pacotesDe(c, meses) {
  const out = []
  for (let i = 0; ; i += 1000) {
    const { data, error } = await c.from('nfce_pacotes').select('nome,blocos,ultima,mes').in('mes', meses).order('nome').range(i, i + 999)
    falhou(error, 'índice de XMLs'); out.push(...data)
    if (data.length < 1000) return out
  }
}

export function armazem(c, url, secret) {
  async function ler(chaves) {
    const pacotes = await pacotesDe(c, [...new Set(chaves.map(k => k.slice(2, 6)))]), blocos = new Map(), achados = new Map()
    for (const k of new Set(chaves)) for (const p of pacotes) {
      if (p.mes !== k.slice(2, 6) || k > p.ultima || k < p.blocos[0][0] || (/_\d$/.test(p.nome) && p.nome.slice(-1) !== k.slice(-1))) continue
      const b = p.blocos.findLast(x => x[0] <= k), id = p.nome + '|' + b[1]
      if (!blocos.has(id)) blocos.set(id, { nome: p.nome, b, quais: new Set() })
      blocos.get(id).quais.add(k)
    }
    const fila = [...blocos.values()]
    await Promise.all(Array.from({ length: 6 }, async () => {
      for (let x; (x = fila.shift());) {
        const r = await fetch(`${url}/storage/v1/object/authenticated/xml/${x.nome}.pack`, { headers: { apikey: secret, authorization: 'Bearer ' + secret, range: `bytes=${x.b[1]}-${x.b[1] + x.b[2] - 1}` } })
        if (!r.ok) throw new Error('Storage respondeu ' + r.status)
        let buf = Buffer.from(await r.arrayBuffer())
        if (r.status === 200) buf = buf.subarray(x.b[1], x.b[1] + x.b[2])   // servidor ignorou o Range
        for (const d of abrirBloco(buf)) if (x.quais.has(d.chave)) achados.set(d.chave, d.xml.toString('utf8'))
      }
    }))
    return achados
  }

  async function enviarPack(nome, tudo, info, ultima) {
    const { data: usado, error } = await c.rpc('nfce_espaco_xml'); falhou(error, 'espaço dos XMLs')
    if (usado + tudo.length > LIMITE) throw new Error('Importação bloqueada: o armazenamento de XMLs passou de 900 MB (limite gratuito: 1 GB).')
    const up = await c.storage.from('xml').upload(nome + '.pack', tudo, { contentType: 'application/octet-stream', upsert: true }); falhou(up.error, 'enviar ' + nome)
    // o índice só é gravado depois do arquivo: pacote pela metade nunca aparece
    const r = await c.from('nfce_pacotes').insert({ nome, mes: nome.slice(4, 8), ...info, ultima }); falhou(r.error, 'índice ' + nome)
  }

  async function guardar(docs, por) {
    const tem = await ler(docs.map(d => d.chave)), meses = new Map(), vistos = new Set()
    for (const { chave, xml } of docs) {
      if (!/^\d{44}$/.test(chave) || !xml.includes('NFe' + chave)) throw new Error('XML não confere com a chave ' + chave)
      if (tem.has(chave) || vistos.has(chave)) continue
      vistos.add(chave)
      const m = chave.slice(2, 6)
      if (!meses.has(m)) meses.set(m, [])
      meses.get(m).push({ chave, xml: Buffer.from(xml), em: new Date().toISOString(), por })
    }
    for (const [m, l] of meses) {
      l.sort((a, b) => a.chave < b.chave ? -1 : 1)
      const { tudo, info } = montarPack(l)
      await enviarPack(`xml_${m}_n${randomUUID()}`, tudo, info, l.at(-1).chave)
    }
    return vistos.size
  }
  return { ler, guardar, enviarPack }
}
