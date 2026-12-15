// Arquivo compacto dos XMLs, fora do Supabase (cerca de 11x menor que os CSVs do backup).
//   node scripts/arquivo-xml.mjs baixar <id-da-pasta-do-Drive> <destino>   baixa, confere, compacta e apaga o CSV baixado
//   node scripts/arquivo-xml.mjs conferir <destino>                        relê o arquivo inteiro e confere tudo
//   node scripts/arquivo-xml.mjs ler <destino> <chave>                     mostra o XML de uma nota
//   node scripts/arquivo-xml.mjs restaurar <destino> <xml_AAMM>            recria o CSV (formato da tabela nfce_xml)
// Pode ser interrompido e rodado de novo: continua de onde parou. Nada é apagado no Drive nem no Supabase.
//
// Formato: cada <nome>.pack é uma sequência de blocos brotli independentes. Um bloco aberto tem uma linha
// JSON [[chave, tamanho, importado_em, importado_por], ...] seguida dos XMLs, na mesma ordem. O indice.json
// guarda [primeira chave, posição, tamanho] de cada bloco, então abrir uma nota lê só um bloco (~125 KB).
import fs from 'node:fs'
import path from 'node:path'
import { createHash } from 'node:crypto'
import { Readable } from 'node:stream'
import { pipeline } from 'node:stream/promises'
import { fileURLToPath } from 'node:url'
import zlib from 'node:zlib'

const POR_BLOCO = 256, PARALELO = 3
const sha = b => createHash('sha256').update(b).digest('hex')
const mb = n => (n / 1e6).toFixed(1) + ' MB'

export const lerIndice = dir => { const f = path.join(dir, 'indice.json'); return fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : { versao: 1, arquivos: {} } }
function gravarIndice(dir, ind) {
  const f = path.join(dir, 'indice.json')
  fs.writeFileSync(f + '.tmp', JSON.stringify(ind)); fs.renameSync(f + '.tmp', f)
}

function lerCsv(arq) {
  const l = fs.readFileSync(arq, 'utf8').split(/\r?\n/)
  if (l[0] !== 'chave,xml_gz,importado_em,importado_por') throw new Error('cabeçalho inesperado')
  const docs = []
  for (let i = 1; i < l.length; i++) {
    if (!l[i]) continue
    const c = l[i].split(',')
    if (c.length !== 4 || !/^\d{44}$/.test(c[0])) throw new Error(`linha ${i + 1} inválida`)
    const xml = zlib.gunzipSync(Buffer.from(c[1], 'base64'))   // o gzip confere o próprio CRC
    if (!xml.includes('NFe' + c[0])) throw new Error(`linha ${i + 1}: o XML não é da chave ${c[0]}`)
    docs.push({ chave: c[0], xml, em: c[2], por: c[3] })
  }
  docs.sort((a, b) => a.chave < b.chave ? -1 : a.chave > b.chave ? 1 : 0)
  for (let i = 1; i < docs.length; i++) if (docs[i].chave === docs[i - 1].chave) throw new Error('chave repetida ' + docs[i].chave)
  return docs
}

export function abrirBloco(buf) {
  const b = zlib.brotliDecompressSync(buf), fim = b.indexOf(10)
  let p = fim + 1
  return JSON.parse(b.subarray(0, fim).toString()).map(([chave, n, em, por]) => ({ chave, xml: b.subarray(p, p += n), em, por }))
}
function* lerPack(dir, nome, info) {
  const buf = fs.readFileSync(path.join(dir, nome + '.pack'))
  if (buf.length !== info.bytes || sha(buf) !== info.sha256) throw new Error(`${nome}.pack está danificado`)
  for (const [, pos, tam] of info.blocos) yield* abrirBloco(buf.subarray(pos, pos + tam))
}

const compactar = (csv, dir, nome) => empacotar(lerCsv(csv), dir, nome)
// docs em ordem de chave -> conteúdo do .pack e os dados do índice
export function montarPack(docs) {
  const partes = [], blocos = []
  let pos = 0
  for (let i = 0; i < docs.length; i += POR_BLOCO) {
    const d = docs.slice(i, i + POR_BLOCO)
    const bruto = Buffer.concat([Buffer.from(JSON.stringify(d.map(x => [x.chave, x.xml.length, x.em, x.por])) + '\n'), ...d.map(x => x.xml)])
    const c = zlib.brotliCompressSync(bruto, { params: { [zlib.constants.BROTLI_PARAM_QUALITY]: 9, [zlib.constants.BROTLI_PARAM_LGWIN]: 24 } })
    // cópia da chave: o pedaço de string original manteria o CSV inteiro preso na memória
    blocos.push([Buffer.from(d[0].chave).toString(), pos, c.length]); partes.push(c); pos += c.length
  }
  const tudo = Buffer.concat(partes)
  return { tudo, info: { notas: docs.length, bytes: tudo.length, sha256: sha(tudo), blocos } }
}
function empacotar(docs, dir, nome) {
  const { tudo, info } = montarPack(docs), destino = path.join(dir, nome + '.pack')
  fs.writeFileSync(destino + '.tmp', tudo); fs.renameSync(destino + '.tmp', destino)
  // relê do disco e compara cada XML com o original antes de liberar a exclusão do CSV
  let i = 0
  for (const x of lerPack(dir, nome, info)) {
    const o = docs[i++]
    if (!o || x.chave !== o.chave || x.em !== o.em || x.por !== o.por || !x.xml.equals(o.xml)) throw new Error(`conferência falhou em ${x.chave}`)
  }
  if (i !== docs.length) throw new Error('conferência: faltam notas')
  return info
}

async function baixarArquivo(id, destino) {
  for (let t = 1; ; t++) {
    try {
      const r = await fetch(`https://drive.usercontent.google.com/download?id=${id}&export=download&confirm=t`, { signal: AbortSignal.timeout(20 * 60e3) })
      if (!r.ok) throw new Error('HTTP ' + r.status)
      if (/text\/html/.test(r.headers.get('content-type') || '')) throw new Error('o Drive devolveu uma página em vez do arquivo (limite de downloads ou pasta restrita)')
      await pipeline(Readable.fromWeb(r.body), fs.createWriteStream(destino))
      const esperado = +r.headers.get('content-length'), veio = fs.statSync(destino).size
      if (esperado && esperado !== veio) throw new Error(`download incompleto (${veio} de ${esperado})`)
      return veio
    } catch (e) {
      fs.rmSync(destino, { force: true })
      if (t === 5) throw e
      await new Promise(r => setTimeout(r, 5000 * t))
    }
  }
}

async function baixar(pasta, dir) {
  const tmp = path.join(dir, '_tmp')
  fs.mkdirSync(tmp, { recursive: true })
  const html = await (await fetch(`https://drive.google.com/embeddedfolderview?id=${pasta}#list`)).text()
  const lista = [...html.matchAll(/id="entry-([\w-]+)"[\s\S]*?flip-entry-title">(.*?)</g)].map(m => ({ id: m[1], nome: m[2] }))
  const csvs = lista.filter(a => /^xml_\d{4}(_\d)?\.csv$/.test(a.nome)).sort((a, b) => a.nome.localeCompare(b.nome))
  if (!csvs.length) throw new Error('nenhum xml_AAMM.csv encontrado na pasta')
  const ind = lerIndice(dir)

  const conf = lista.find(a => a.nome === 'xml_conferencia.csv')
  if (conf) {
    await baixarArquivo(conf.id, path.join(tmp, 'conf.csv'))
    ind.esperado = Object.fromEntries([...fs.readFileSync(path.join(tmp, 'conf.csv'), 'utf8').matchAll(/"(\d{4})","(\d+)"/g)].map(m => [m[1], +m[2]]))
  }
  const dump = lista.find(a => a.nome === 'nfe_control_sem_xml.dump'), dDump = path.join(dir, 'nfe_control_sem_xml.dump')
  if (dump && !fs.existsSync(dDump)) {
    const t = path.join(tmp, 'banco.dump'), n = await baixarArquivo(dump.id, t)
    const fd = fs.openSync(t, 'r'), m = Buffer.alloc(5); fs.readSync(fd, m, 0, 5, 0); fs.closeSync(fd)
    if (m.toString() !== 'PGDMP') throw new Error('nfe_control_sem_xml.dump não é um backup do Postgres')
    fs.renameSync(t, dDump); console.log('banco sem XML:', mb(n))
  }

  const fila = csvs.filter(a => !ind.arquivos[a.nome.slice(0, -4)]), erros = []
  let feitos = csvs.length - fila.length
  await Promise.all(Array.from({ length: PARALELO }, async () => {
    for (let a; (a = fila.shift());) {
      const nome = a.nome.slice(0, -4), csv = path.join(tmp, a.nome)
      try {
        const n = await baixarArquivo(a.id, csv), info = compactar(csv, dir, nome)
        ind.arquivos[nome] = { ...info, csvBytes: n }; gravarIndice(dir, ind)
        console.log(`${++feitos}/${csvs.length} ${nome}: ${info.notas} XMLs, ${mb(n)} -> ${mb(info.bytes)}`)
      } catch (e) { erros.push(nome); console.log(`ERRO ${nome}: ${e.message}`) }
      fs.rmSync(csv, { force: true })
    }
  }))
  gravarIndice(dir, ind)
  fs.rmSync(tmp, { recursive: true, force: true })
  if (erros.length) throw new Error(`faltaram ${erros.length} arquivos: ${erros.join(', ')}. Rode de novo para continuar.`)
}

function conferir(dir) {
  const ind = lerIndice(dir), porMes = {}, vistas = new Set()
  let bytes = 0, csv = 0
  for (const [nome, info] of Object.entries(ind.arquivos)) {
    const mes = nome.slice(4, 8)
    let n = 0
    for (const x of lerPack(dir, nome, info)) {
      if (x.chave.slice(2, 6) !== mes || !x.xml.includes('NFe' + x.chave)) throw new Error(`${nome}: nota fora do lugar ${x.chave}`)
      if (vistas.has(x.chave)) throw new Error('chave repetida ' + x.chave)
      vistas.add(x.chave); n++
    }
    if (n !== info.notas) throw new Error(`${nome}: ${n} de ${info.notas} notas`)
    porMes[mes] = (porMes[mes] || 0) + n; bytes += info.bytes; csv += info.csvBytes || 0
  }
  const meses = [...new Set([...Object.keys(porMes), ...Object.keys(ind.esperado || {})])].sort()
  // meses com importações novas podem ter mais notas que o backup, nunca menos
  const ruins = meses.filter(m => (ind.esperado?.[m] || 0) > (porMes[m] || 0))
  console.log(`${vistas.size} XMLs em ${meses.length} meses; ${mb(csv)} -> ${mb(bytes)}`)
  if (ruins.length) throw new Error('quantidade diferente do banco em: ' + ruins.map(m => `${m} (${porMes[m] || 0} de ${ind.esperado[m]})`).join(', '))
  console.log(ind.esperado ? 'CONFERIDO: nenhum mês tem menos notas que a contagem do banco' : 'CONFERIDO (sem contagem do banco para comparar)')
}

// XMLs das chaves pedidas que estiverem no arquivo: Map chave -> texto
export function lerXmls(dir, chaves, ind = lerIndice(dir)) {
  const achados = new Map(), porBloco = new Map(), nomes = Object.keys(ind.arquivos)
  for (const chave of new Set(chaves)) {
    const mes = 'xml_' + chave.slice(2, 6)
    for (const nome of nomes) {
      // xml_AAMM_D só tem chaves terminadas em D; xml_AAMM e xml_AAMM_n... podem ter qualquer uma
      if (!nome.startsWith(mes) || (/_\d$/.test(nome) && nome.slice(-1) !== chave.slice(-1))) continue
      const b = ind.arquivos[nome].blocos.findLast(x => x[0] <= chave)
      if (!b) continue
      const k = nome + '|' + b[1]
      if (!porBloco.has(k)) porBloco.set(k, { nome, b, chaves: new Set() })
      porBloco.get(k).chaves.add(chave)
    }
  }
  for (const { nome, b, chaves: quais } of porBloco.values()) {
    const fd = fs.openSync(path.join(dir, nome + '.pack'), 'r'), buf = Buffer.alloc(b[2])
    try { fs.readSync(fd, buf, 0, b[2], b[1]) } finally { fs.closeSync(fd) }
    for (const d of abrirBloco(buf)) if (quais.has(d.chave)) achados.set(d.chave, d.xml.toString('utf8'))
  }
  return achados
}
export const lerXml = (dir, chave) => lerXmls(dir, [chave]).get(chave) ?? null

// Acrescenta XMLs importados pelo painel; os que já estão no arquivo são ignorados. Devolve quantos entraram.
export function guardarXmls(dir, docs, por = '') {
  const ind = lerIndice(dir), tem = lerXmls(dir, docs.map(d => d.chave), ind), meses = new Map()
  for (const { chave, xml, em, por: quem } of docs) {
    if (!/^\d{44}$/.test(chave) || !xml.includes('NFe' + chave)) throw new Error('XML não confere com a chave ' + chave)
    if (tem.has(chave)) continue
    tem.set(chave, '')
    const m = chave.slice(2, 6)
    if (!meses.has(m)) meses.set(m, [])
    meses.get(m).push({ chave, xml: Buffer.from(xml), em: em || new Date().toISOString(), por: quem ?? por })
  }
  let n = 0
  fs.mkdirSync(dir, { recursive: true })
  for (const [m, l] of meses) {
    l.sort((a, b) => a.chave < b.chave ? -1 : 1)
    let nome = `xml_${m}_n${Date.now()}`
    while (ind.arquivos[nome]) nome += 'x'
    ind.arquivos[nome] = empacotar(l, dir, nome); n += l.length
  }
  if (n) gravarIndice(dir, ind)
  return n
}

function restaurar(dir, nome) {
  const info = lerIndice(dir).arquivos[nome]
  if (!info) throw new Error('não há ' + nome + ' no arquivo')
  const fd = fs.openSync(path.join(dir, nome + '.csv'), 'wx')
  fs.writeSync(fd, 'chave,xml_gz,importado_em,importado_por\n')
  for (const x of lerPack(dir, nome, info)) fs.writeSync(fd, `${x.chave},${zlib.gzipSync(x.xml).toString('base64')},${x.em},${x.por}\n`)
  fs.closeSync(fd); console.log('criado', nome + '.csv')
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [acao, a, b] = process.argv.slice(2)
  try {
    if (acao === 'baixar' && a && b) { await baixar(a, path.resolve(b)); conferir(path.resolve(b)) }
    else if (acao === 'conferir' && a) conferir(path.resolve(a))
    else if (acao === 'ler' && a && b) console.log(lerXml(path.resolve(a), b) ?? 'Nota não encontrada no arquivo')
    else if (acao === 'restaurar' && a && b) restaurar(path.resolve(a), b)
    else console.log('Uso: baixar <pasta> <destino> | conferir <destino> | ler <destino> <chave> | restaurar <destino> <xml_AAMM>')
  } catch (e) { console.error('ERRO: ' + e.message); process.exitCode = 1 }
}
