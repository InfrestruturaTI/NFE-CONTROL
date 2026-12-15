/* =====================================================================
   CAUSAS DAS CONTAS SEM NOTA
   Confirma por que cada conta ficou sem nota: cupom em contingência,
   produto novo, evento faturado à parte, e mostra a forma de pagamento.
   Não altera nada nos bancos (só usa tabelas temporárias).
   Rode o arquivo inteiro (F5). O resultado sai em 7 grades.
   Para ver no painel: copie todas as grades e cole na aba "Sem nota".
   ===================================================================== */

/* Limpa as tabelas temporárias de uma execução anterior (precisa do GO próprio) */
IF OBJECT_ID('tempdb..#n') IS NOT NULL DROP TABLE #n;
IF OBJECT_ID('tempdb..#v') IS NOT NULL DROP TABLE #v;
IF OBJECT_ID('tempdb..#c') IS NOT NULL DROP TABLE #c;
IF OBJECT_ID('tempdb..#o') IS NOT NULL DROP TABLE #o;
IF OBJECT_ID('tempdb..#s') IS NOT NULL DROP TABLE #s;
IF OBJECT_ID('tempdb..#i') IS NOT NULL DROP TABLE #i;
IF OBJECT_ID('tempdb..#p') IS NOT NULL DROP TABLE #p;
GO

/* PASSO 0 - Período (@fim = primeiro dia DEPOIS do período) */
SET NOCOUNT ON;
DECLARE @ini datetime = '20260101', @fim datetime = '20270101';


/* Notas do FiscalGateway (NFC-e e NF-e), com alguns dias de folga no fim */
SELECT CONVERT(varchar(60), n.ID) COLLATE DATABASE_DEFAULT AS chave,
       CONVERT(varchar(100), n.ChInt) COLLATE DATABASE_DEFAULT AS ChInt,
       CONVERT(varchar(30), n.status) COLLATE DATABASE_DEFAULT AS status,
       TRY_CONVERT(int, n.nNF) AS numero,
       CASE WHEN n.status = 'processado' AND n.cStat IN ('100', '150') THEN 1 ELSE 0 END AS autorizada
INTO #n
FROM [FiscalGateway].[dbo].[NFe] n WITH (NOLOCK)
WHERE n.dhEmi >= @ini AND n.dhEmi < DATEADD(day, 10, @fim);
CREATE INDEX ix1 ON #n (chave);
CREATE INDEX ix2 ON #n (ChInt);

/* Fichas do caixa (atual + histórico, sem repetir), fora as canceladas e transferidas */
WITH venda AS (
  SELECT 1 AS ordem, venda_id, operacao_id, numero_venda, codigo, dt_contabil, cancelado, transferido, vl_subtotal_itens
  FROM [NCRCOLIBRI].[dbo].[venda] WITH (NOLOCK) WHERE dt_contabil >= @ini AND dt_contabil < @fim
  UNION ALL
  SELECT 2, venda_id, operacao_id, numero_venda, codigo, dt_contabil, cancelado, transferido, vl_subtotal_itens
  FROM [NCRCOLIBRI].[dbo].[venda_geral] WITH (NOLOCK) WHERE dt_contabil >= @ini AND dt_contabil < @fim
), v1 AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY venda_id ORDER BY ordem) AS rn FROM venda
)
SELECT venda_id, operacao_id, CONVERT(date, dt_contabil) AS dia,
       CONVERT(varchar(20), numero_venda) COLLATE DATABASE_DEFAULT AS num_venda,
       CONVERT(varchar(20), codigo) COLLATE DATABASE_DEFAULT AS ficha, vl_subtotal_itens AS itens
INTO #v
FROM v1
WHERE rn = 1 AND operacao_id IS NOT NULL AND vl_subtotal_itens > 0
  AND ISNULL(CONVERT(varchar(5), cancelado), '0')   NOT IN ('1', 'S', 'T')
  AND ISNULL(CONVERT(varchar(5), transferido), '0') NOT IN ('1', 'S', 'T');
CREATE INDEX ix1 ON #v (operacao_id);

/* Comprovantes fiscais dessas contas */
SELECT c.comprovante_id, c.operacao_id, c.valor,
       RIGHT(RTRIM(CONVERT(varchar(60), c.nfe_chave)), 44) COLLATE DATABASE_DEFAULT AS chave,
       CONVERT(varchar(100), c.nfe_chave_interna) COLLATE DATABASE_DEFAULT AS ChInt,
       CONVERT(varchar(100), c.nfe_status) COLLATE DATABASE_DEFAULT AS nfe_status,
       CONVERT(varchar(500), c.nfe_mensagem) COLLATE DATABASE_DEFAULT AS nfe_mensagem,
       CONVERT(varchar(20), c.nf_numero) COLLATE DATABASE_DEFAULT AS nf_numero,
       CONVERT(varchar(5), c.cancelado) COLLATE DATABASE_DEFAULT AS cancelado,
       0 AS autorizada
INTO #c
FROM [NCRCOLIBRI].[fiscal].[comprovante] c WITH (NOLOCK)
WHERE c.operacao_id IN (SELECT v.operacao_id FROM #v v);

/* A nota vale se a chave do comprovante está autorizada, ou se foi reemitida (mesmo ChInt) */
UPDATE c SET autorizada = 1 FROM #c c WHERE EXISTS (SELECT 1 FROM #n n WHERE n.autorizada = 1 AND n.chave = c.chave);
UPDATE c SET autorizada = 1 FROM #c c
WHERE c.autorizada = 0 AND c.ChInt <> '' AND EXISTS (SELECT 1 FROM #n n WHERE n.autorizada = 1 AND n.ChInt = c.ChInt);
CREATE INDEX ix1 ON #c (operacao_id);

/* Uma linha por conta encerrada */
WITH oper AS (
  SELECT 1 AS ordem, operacao_id, encerrada, dt_hr_encerramento, vl_desconto, vl_servico
  FROM [NCRCOLIBRI].[dbo].[operacao_venda] WITH (NOLOCK)
  UNION ALL
  SELECT 2, operacao_id, encerrada, dt_hr_encerramento, vl_desconto, vl_servico
  FROM [NCRCOLIBRI].[dbo].[operacao_venda_geral] WITH (NOLOCK)
), o1 AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY operacao_id ORDER BY ordem) AS rn FROM oper
), s AS (
  SELECT operacao_id, MIN(dia) AS dia, COUNT(*) AS fichas, SUM(itens) AS itens FROM #v GROUP BY operacao_id
)
SELECT s.operacao_id, s.dia, s.fichas, o1.dt_hr_encerramento, s.itens,
       ISNULL(o1.vl_desconto, 0) AS desconto, ISNULL(o1.vl_servico, 0) AS servico,
       s.itens - ISNULL(o1.vl_desconto, 0) AS liquido
INTO #o
FROM s JOIN o1 ON o1.operacao_id = s.operacao_id AND o1.rn = 1
WHERE CONVERT(varchar(5), o1.encerrada) IN ('1', 'S', 'T');

SELECT o.*,
       CASE WHEN k.autorizadas > 0   THEN '1. OK: tem nota autorizada'
            WHEN o.liquido <= 0.01   THEN '2. Sem nota, mas o desconto zerou a conta'
            WHEN k.comprovantes > 0  THEN '3. VERIFICAR: tentou emitir e não tem nota autorizada'
            ELSE '4. VERIFICAR: nenhuma tentativa de emitir nota' END AS situacao,
       ISNULL(k.autorizadas, 0) AS autorizadas, ISNULL(k.comprovantes, 0) AS comprovantes
INTO #s
FROM #o o
LEFT JOIN (SELECT operacao_id, COUNT(*) AS comprovantes, SUM(autorizada) AS autorizadas
           FROM #c GROUP BY operacao_id) k ON k.operacao_id = o.operacao_id;
CREATE INDEX ix1 ON #s (operacao_id);
GO


/* Produtos de cada conta */
WITH item AS (
  SELECT 1 AS ordem, i.item_id, i.venda_id, i.codigo, i.descricao, i.cancelado, i.transferido
  FROM [NCRCOLIBRI].[dbo].[venda_item] i WITH (NOLOCK) WHERE i.venda_id IN (SELECT v.venda_id FROM #v v)
  UNION ALL
  SELECT 2, i.item_id, i.venda_id, i.codigo, i.descricao, i.cancelado, i.transferido
  FROM [NCRCOLIBRI].[dbo].[venda_item_geral] i WITH (NOLOCK) WHERE i.venda_id IN (SELECT v.venda_id FROM #v v)
), i1 AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY item_id ORDER BY ordem) AS rn FROM item
)
SELECT v.operacao_id, CONVERT(varchar(20), i1.codigo) COLLATE DATABASE_DEFAULT AS codigo,
       MAX(CONVERT(varchar(100), i1.descricao) COLLATE DATABASE_DEFAULT) AS produto
INTO #i
FROM i1 JOIN #v v ON v.venda_id = i1.venda_id
WHERE i1.rn = 1
  AND ISNULL(CONVERT(varchar(5), i1.cancelado), '0')   NOT IN ('1', 'S', 'T')
  AND ISNULL(CONVERT(varchar(5), i1.transferido), '0') NOT IN ('1', 'S', 'T')
GROUP BY v.operacao_id, CONVERT(varchar(20), i1.codigo) COLLATE DATABASE_DEFAULT;
CREATE INDEX ix1 ON #i (operacao_id);

/* Pagamentos das contas sem nota */
WITH mov AS (
  SELECT 1 AS ordem, m.movimento_caixa_id, m.operacao_id, m.meio_pagamento_id, m.vl_recebido, m.cancelado
  FROM [NCRCOLIBRI].[dbo].[movimento_caixa] m WITH (NOLOCK)
  WHERE m.operacao_id IN (SELECT s.operacao_id FROM #s s WHERE s.situacao LIKE '%VERIFICAR%')
  UNION ALL
  SELECT 2, m.movimento_caixa_id, m.operacao_id, m.meio_pagamento_id, m.vl_recebido, m.cancelado
  FROM [NCRCOLIBRI].[dbo].[movimento_caixa_geral] m WITH (NOLOCK)
  WHERE m.operacao_id IN (SELECT s.operacao_id FROM #s s WHERE s.situacao LIKE '%VERIFICAR%')
), m1 AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY movimento_caixa_id ORDER BY ordem) AS rn FROM mov
)
SELECT m1.operacao_id, m1.vl_recebido AS valor,
       ISNULL(CONVERT(varchar(100), mp.descricao) COLLATE DATABASE_DEFAULT, '(sem cadastro)') AS forma
INTO #p
FROM m1 LEFT JOIN [NCRCOLIBRI].[dbo].[meio_pagamento] mp WITH (NOLOCK) ON mp.id = m1.meio_pagamento_id
WHERE m1.rn = 1 AND ISNULL(CONVERT(varchar(5), m1.cancelado), '0') NOT IN ('1', 'S', 'T');
CREATE INDEX ix1 ON #p (operacao_id);
GO


/* PASSO 1 - Cupons emitidos em contingência offline, por mês, e quantos não chegaram ao FiscalGateway. */
SELECT CONVERT(char(7), s.dia, 126) AS mes, COUNT(*) AS cupons_em_contingencia,
       SUM(c.autorizada) AS autorizados_depois, COUNT(*) - SUM(c.autorizada) AS sem_autorizacao
FROM #c c JOIN #s s ON s.operacao_id = c.operacao_id
WHERE LEN(c.chave) = 44 AND SUBSTRING(c.chave, 35, 1) = '9'
GROUP BY CONVERT(char(7), s.dia, 126)
ORDER BY mes;
GO


/* PASSO 2 - Cupons sem autorização: existe alguma nota com o mesmo número no FiscalGateway? */
SELECT s.dt_hr_encerramento, s.liquido + s.servico AS valor_conta, c.nf_numero,
       CASE SUBSTRING(c.chave, 35, 1) WHEN '9' THEN 'contingência offline' WHEN '1' THEN 'normal' ELSE 'outro' END AS tipo_emissao,
       c.chave AS chave_do_caixa, n.chave AS chave_no_gateway, n.status AS status_no_gateway
FROM #s s
JOIN #c c ON c.operacao_id = s.operacao_id
LEFT JOIN #n n ON LEN(c.chave) = 44 AND LEFT(n.chave, 34) = LEFT(c.chave, 34)
WHERE s.situacao LIKE '3.%'
ORDER BY s.dt_hr_encerramento;
GO


/* PASSO 3 - Produtos que foram vendidos sem nota ANTES de aparecer na primeira nota (cadastro fiscal faltando). */
WITH x AS (
  SELECT i.codigo, i.produto, s.dt_hr_encerramento AS dh, s.situacao,
         MIN(CASE WHEN s.situacao LIKE '1.%' THEN s.dt_hr_encerramento END) OVER (PARTITION BY i.codigo) AS primeira_nota
  FROM #i i JOIN #s s ON s.operacao_id = i.operacao_id
)
SELECT codigo, MAX(produto) AS produto, MIN(dh) AS primeira_venda, MAX(primeira_nota) AS primeira_nota,
       SUM(CASE WHEN situacao LIKE '%VERIFICAR%' AND (primeira_nota IS NULL OR dh < primeira_nota) THEN 1 ELSE 0 END) AS sem_nota_antes_da_primeira,
       SUM(CASE WHEN situacao LIKE '%VERIFICAR%' THEN 1 ELSE 0 END) AS sem_nota_total,
       SUM(CASE WHEN situacao LIKE '1.%' THEN 1 ELSE 0 END) AS com_nota_total
FROM x
GROUP BY codigo
HAVING SUM(CASE WHEN situacao LIKE '%VERIFICAR%' AND (primeira_nota IS NULL OR dh < primeira_nota) THEN 1 ELSE 0 END) > 0
ORDER BY primeira_venda, codigo;
GO


/* PASSO 4 - Contas sem nota por forma de pagamento. */
SELECT ISNULL(p.forma, '(nenhum pagamento lançado)') AS forma, COUNT(DISTINCT s.operacao_id) AS contas, SUM(p.valor) AS valor_recebido
FROM #s s LEFT JOIN #p p ON p.operacao_id = s.operacao_id
WHERE s.situacao LIKE '%VERIFICAR%'
GROUP BY ISNULL(p.forma, '(nenhum pagamento lançado)')
ORDER BY contas DESC;
GO


/* PASSO 5 - Eventos e contas grandes: como foram pagas e se há nota de valor parecido (até 5 dias antes ou 60 depois). */
SELECT s.dia, s.liquido AS itens, s.servico, s.liquido + s.servico AS total,
       STUFF((SELECT ', ' + p.forma + ' ' + CONVERT(varchar(30), p.valor) FROM #p p
              WHERE p.operacao_id = s.operacao_id FOR XML PATH('')), 1, 2, '') AS pagamentos,
       g.modelo, g.numero, g.dhEmi, g.valor_nota, g.status, g.chave
FROM #s s
LEFT JOIN (
  SELECT CONVERT(varchar(60), n.ID) AS chave, SUBSTRING(CONVERT(varchar(60), n.ID), 21, 2) AS modelo,
         TRY_CONVERT(int, n.nNF) AS numero, n.dhEmi, n.status, TRY_CONVERT(decimal(14,2), n.vNF) AS valor_nota
  FROM [FiscalGateway].[dbo].[NFe] n WITH (NOLOCK)
  WHERE n.dhEmi >= '20260101' AND TRY_CONVERT(decimal(14,2), n.vNF) >= 400
) g ON g.dhEmi >= DATEADD(day, -5, CONVERT(datetime, s.dia)) AND g.dhEmi < DATEADD(day, 60, CONVERT(datetime, s.dia))
   AND (ABS(g.valor_nota - s.liquido) <= 1 OR ABS(g.valor_nota - s.liquido - s.servico) <= 1)
WHERE s.situacao LIKE '%VERIFICAR%' AND s.liquido >= 3000
ORDER BY s.dia, g.dhEmi;
GO


/* PASSO 6 - Todas as contas sem nota, com a forma de pagamento (lista para a contabilidade). */
SELECT s.dia, s.dt_hr_encerramento, s.situacao,
       STUFF((SELECT ', ' + v.num_venda + ' (ficha ' + ISNULL(v.ficha, '?') + ')' FROM #v v
              WHERE v.operacao_id = s.operacao_id FOR XML PATH('')), 1, 2, '') AS vendas,
       s.itens, s.desconto, s.servico, s.liquido + s.servico AS total,
       STUFF((SELECT ', ' + p.forma + ' ' + CONVERT(varchar(30), p.valor) FROM #p p
              WHERE p.operacao_id = s.operacao_id FOR XML PATH('')), 1, 2, '') AS pagamentos
FROM #s s
WHERE s.situacao LIKE '%VERIFICAR%'
ORDER BY s.dia, s.dt_hr_encerramento;
GO

/* PASSO 7 - Os produtos das contas sem nota (uma linha por produto). O painel usa esta grade no detalhe da conta. */
WITH item AS (
  SELECT 1 AS ordem, i.item_id, i.venda_id, i.codigo, i.descricao, i.qtd, i.vl_total, i.vl_desconto, i.cancelado, i.transferido
  FROM [NCRCOLIBRI].[dbo].[venda_item] i WITH (NOLOCK)
  WHERE i.venda_id IN (SELECT v.venda_id FROM #v v JOIN #s s ON s.operacao_id = v.operacao_id WHERE s.situacao LIKE '%VERIFICAR%')
  UNION ALL
  SELECT 2, i.item_id, i.venda_id, i.codigo, i.descricao, i.qtd, i.vl_total, i.vl_desconto, i.cancelado, i.transferido
  FROM [NCRCOLIBRI].[dbo].[venda_item_geral] i WITH (NOLOCK)
  WHERE i.venda_id IN (SELECT v.venda_id FROM #v v JOIN #s s ON s.operacao_id = v.operacao_id WHERE s.situacao LIKE '%VERIFICAR%')
), i1 AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY item_id ORDER BY ordem) AS rn FROM item
)
SELECT s.dia, s.dt_hr_encerramento, v.num_venda, v.ficha, i1.codigo, i1.descricao AS produto, i1.qtd, i1.vl_total, i1.vl_desconto, s.operacao_id
FROM i1
JOIN #v v ON v.venda_id = i1.venda_id
JOIN #s s ON s.operacao_id = v.operacao_id
WHERE i1.rn = 1
  AND ISNULL(CONVERT(varchar(5), i1.cancelado), '0')   NOT IN ('1', 'S', 'T')
  AND ISNULL(CONVERT(varchar(5), i1.transferido), '0') NOT IN ('1', 'S', 'T')
ORDER BY s.dia DESC, s.dt_hr_encerramento DESC, v.num_venda, i1.descricao;
GO
