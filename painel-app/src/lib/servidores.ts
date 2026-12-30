// Servidores que o robô de exportação acessa. Mesmos nomes e siglas de MASTER_CONTROL_IDS e SIGLAS_LOJAS
// no config.py do robô. Os IDs do acesso remoto ficam só no PC dele, nunca aqui.
export const SERVIDORES: [string, string][] = [
  ['MULT 01', 'SALAD AN'], ['MULT 03', 'CP SG'], ['MULT 05', 'CP AN'], ['MULT 12', 'CP AC'], ['MULT 14', 'CP AS'],
  ['NFE 01', 'NZ AS'], ['NFE 03', 'NZ AC'], ['NFE 04', 'NZ SG'], ['NFE 05', 'NZ GO'], ['NFE 06', 'NZ BH'],
  ['CAJU 01', 'AN'], ['CAJU 02', 'SG'], ['CAJU 03', 'SP'],
  ['FB 01', 'FB AS'], ['FB 02', 'FB BOSQUE'], ['FB 03', 'FB AC'], ['FB 04', 'FB SG'], ['FB 05', 'FB AN'], ['FB 06', 'FB NOROESTE'], ['FB 07', 'FB GUARA'],
  ['BR AS', ''],
]
export const siglaDe = (s: string) => SERVIDORES.find(([n]) => n === s)?.[1] || ''
