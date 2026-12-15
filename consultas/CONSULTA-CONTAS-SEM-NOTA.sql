/* =====================================================================
   CONTAS SEM NOTA
   Liga o pagamento à nota pela tabela fiscal.comprovante do caixa, e conta
   as fichas pagas juntas como UMA conta só.
   Não altera nada nos bancos (só usa tabelas temporárias).
   Rode o arquivo inteiro (F5). O resultado sai em 6 grades.
   ===================================================================== */

/* Limpa as tabelas temporárias de uma execução anterior (precisa do GO próprio) */
IF OBJECT_ID('tempdb..#n') IS NOT NULL DROP TABLE #n;
IF OBJECT_ID('tempdb..#v') IS NOT NULL DROP TABLE #v;
IF OBJECT_ID('tempdb..#c') IS NOT NULL DROP TABLE #c;
IF OBJECT_ID('tempdb..#o') IS NOT NULL DROP TABLE #o;
IF OBJECT_ID('tempdb..#s') IS NOT NULL DROP TABLE #s;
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


/* PASSO 1 - A ligação é confiável? pct_autorizado precisa ficar perto de 100. */
SELECT CONVERT(char(7), s.dia, 126) AS mes, COUNT(*) AS comprovantes,
       SUM(CASE WHEN ISNULL(c.chave, '') = '' THEN 1 ELSE 0 END) AS sem_chave,
       CONVERT(decimal(5,1), 100.0 * SUM(c.autorizada) / COUNT(*)) AS pct_autorizado
FROM #c c JOIN #s s ON s.operacao_id = c.operacao_id
GROUP BY CONVERT(char(7), s.dia, 126)
ORDER BY mes;
GO


/* PASSO 2 - Resumo por mês. É ESTE o número de contas sem nota (situações 3 e 4). */
SELECT CONVERT(char(7), dia, 126) AS mes, situacao, COUNT(*) AS contas, SUM(liquido) AS itens_menos_desconto, SUM(servico) AS servico
FROM #s
GROUP BY CONVERT(char(7), dia, 126), situacao
ORDER BY mes, situacao;
GO


/* PASSO 3 - Dias com mais contas sem nota (mostra se houve pane em algum dia). */
SELECT TOP 40 dia, COUNT(*) AS contas_no_dia,
       SUM(CASE WHEN situacao LIKE '%VERIFICAR%' THEN 1 ELSE 0 END) AS sem_nota,
       SUM(CASE WHEN situacao LIKE '%VERIFICAR%' THEN liquido ELSE 0 END) AS valor_sem_nota
FROM #s
GROUP BY dia
HAVING SUM(CASE WHEN situacao LIKE '%VERIFICAR%' THEN 1 ELSE 0 END) > 0
ORDER BY sem_nota DESC, valor_sem_nota DESC;
GO


/* PASSO 4 - Cada conta sem nota, com a resposta que o caixa recebeu. */
SELECT s.dia, s.dt_hr_encerramento, s.situacao, s.fichas,
       STUFF((SELECT ', ' + v.num_venda + ' (ficha ' + ISNULL(v.ficha, '?') + ')' FROM #v v
              WHERE v.operacao_id = s.operacao_id FOR XML PATH('')), 1, 2, '') AS vendas,
       s.itens, s.desconto, s.servico, u.nf_numero, u.nfe_status, u.nfe_mensagem, u.cancelado AS comprovante_cancelado,
       n.status AS status_fiscalgateway, u.chave, s.operacao_id
FROM #s s
OUTER APPLY (SELECT TOP 1 * FROM #c c WHERE c.operacao_id = s.operacao_id ORDER BY c.nf_numero DESC) u
OUTER APPLY (SELECT TOP 1 x.status FROM #n x WHERE x.chave = u.chave) n
WHERE s.situacao LIKE '%VERIFICAR%'
ORDER BY s.dia DESC, s.dt_hr_encerramento DESC;
GO


/* PASSO 5 - Os itens dessas contas (uma linha por produto). */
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


/* PASSO 6 - Onde fica a forma de pagamento (para separar cortesia, conta assinada e consumo interno). */
SELECT s.name AS esquema, t.name AS tabela, c.name AS coluna
FROM [NCRCOLIBRI].sys.tables t
JOIN [NCRCOLIBRI].sys.schemas s ON s.schema_id = t.schema_id
JOIN [NCRCOLIBRI].sys.columns c ON c.object_id = t.object_id
WHERE s.name <> 'fiscal' AND (t.name LIKE '%movimento_caixa%' OR t.name LIKE '%meio_pagamento%' OR t.name LIKE '%pagamento%' OR t.name = 'operacao' OR t.name = 'operacao_geral')
ORDER BY s.name, t.name, c.column_id;
GO
