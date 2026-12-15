/* =====================================================================
   PENDÊNCIAS DE NFC-e  -  rodar no SSMS de cada servidor
   Não altera nada no FiscalGateway (só usa uma tabela temporária, #nf).
   Precisa de SQL Server 2012 ou mais novo (o passo 4, 2016 ou mais novo).

   Rode primeiro o PASSO 0. Os passos 1 a 4 usam o resultado dele e precisam
   rodar na MESMA janela. Pode rodar o arquivo inteiro de uma vez (F5).
   ===================================================================== */

/* PASSO 0 - Período. @fim = primeiro dia DEPOIS do período.
   Notas sem data de emissão entram sempre.                              */
SET NOCOUNT ON;
DECLARE @ini datetime = '20260101', @fim datetime = '20270101';

IF OBJECT_ID('tempdb..#nf') IS NOT NULL DROP TABLE #nf;

SELECT n.ID, n.CNPJCpfEmit AS cnpj, n.xFantEmit AS loja, n.dhEmi, n.status, n.cStat,
       CAST(n.xMotivo AS varchar(255)) AS motivo, n.nProt,
       CASE WHEN DATALENGTH(n.xml_proc_bin) > 0 THEN 1 ELSE 0 END AS tem_xml,
       -- série, número e tipo de emissão saem da chave de acesso
       CASE WHEN LEN(n.ID) = 44 AND n.ID NOT LIKE '%[^0-9]%' THEN CONVERT(int, SUBSTRING(n.ID, 23, 3)) END AS serie,
       CASE WHEN LEN(n.ID) = 44 AND n.ID NOT LIKE '%[^0-9]%' THEN CONVERT(int, SUBSTRING(n.ID, 26, 9)) END AS numero,
       CASE WHEN LEN(n.ID) = 44 AND n.ID NOT LIKE '%[^0-9]%' THEN SUBSTRING(n.ID, 21, 2) END AS modelo,
       CASE WHEN LEN(n.ID) = 44 AND n.ID NOT LIKE '%[^0-9]%' THEN SUBSTRING(n.ID, 35, 1) END AS tp_emis,
       -- autorizada = processada e com cStat 100 ou 150 (150 = autorizada fora do prazo)
       CASE WHEN n.status = 'processado' AND n.cStat IN ('100', '150') THEN 1 ELSE 0 END AS autorizada
INTO #nf
FROM [FiscalGateway].[dbo].[NFe] n WITH (NOLOCK)
WHERE (n.dhEmi >= @ini AND n.dhEmi < @fim) OR n.dhEmi IS NULL;
GO


/* PASSO 1 - Resumo: quantas notas não constam como autorizadas, e por quê. */
SELECT loja, cnpj, CONVERT(char(7), dhEmi, 126) AS mes, status, cStat, motivo, COUNT(*) AS notas
FROM #nf
WHERE autorizada = 0
GROUP BY loja, cnpj, CONVERT(char(7), dhEmi, 126), status, cStat, motivo
ORDER BY cnpj, mes, notas DESC;
GO


/* PASSO 2 - Detalhe: uma linha por nota com pendência.
   Comece pelas linhas com "VERIFICAR" na coluna situacao.               */
SELECT p.loja, p.cnpj, p.dhEmi, p.serie, p.numero, p.status, p.cStat, p.motivo, p.nProt,
       CASE p.tp_emis WHEN '1' THEN 'normal' WHEN '9' THEN 'contingência offline' ELSE p.tp_emis END AS emissao,
       CASE
         WHEN p.status LIKE '%cancel%' OR p.cStat IN ('101', '135', '151', '155') THEN 'Cancelada'
         WHEN p.status LIKE '%inutil%' OR p.cStat = '102'    THEN 'Inutilizada'
         WHEN a.ID IS NOT NULL                               THEN 'Resolvida: o mesmo número foi autorizado com outra chave'
         WHEN p.cStat IN ('110', '301', '302', '303')        THEN 'VERIFICAR: uso denegado'
         WHEN p.tp_emis = '9'                                THEN 'VERIFICAR: contingência sem autorização'
         WHEN p.status = 'processado'                        THEN 'VERIFICAR: processada, mas sem cStat de autorizada'
         WHEN ISNULL(p.cStat, '') = ''                       THEN 'VERIFICAR: sem resposta da SEFAZ'
         ELSE 'VERIFICAR: rejeitada ou pendente (veja o motivo)'
       END AS situacao,
       a.ID AS chave_autorizada, p.tem_xml, p.ID AS chave
FROM #nf p
OUTER APPLY (SELECT TOP 1 x.ID FROM #nf x
             WHERE x.autorizada = 1 AND x.cnpj = p.cnpj AND x.modelo = p.modelo
               AND x.serie = p.serie AND x.numero = p.numero AND x.ID <> p.ID) a
WHERE p.autorizada = 0
ORDER BY p.cnpj, p.dhEmi;
GO


/* PASSO 3 - Números pulados: numeração que não existe na tabela, com nenhum status.
   Cada número pulado precisa ter sido inutilizado na SEFAZ ou é nota perdida.
   Confira entre "nota_antes" e "nota_depois" o que foi vendido no caixa.
   Não aparece aqui: número pulado antes da primeira ou depois da última nota do período. */
WITH nums AS (
  SELECT cnpj, modelo, serie, numero, MAX(loja) AS loja, MIN(dhEmi) AS dh
  FROM #nf WHERE numero IS NOT NULL
  GROUP BY cnpj, modelo, serie, numero
), seq AS (
  SELECT *, LEAD(numero) OVER (PARTITION BY cnpj, modelo, serie ORDER BY numero) AS prox,
            LEAD(dh)     OVER (PARTITION BY cnpj, modelo, serie ORDER BY numero) AS dh_prox
  FROM nums
)
SELECT loja, cnpj, modelo, serie, numero + 1 AS falta_de, prox - 1 AS falta_ate, prox - numero - 1 AS qtd,
       dh AS nota_antes, dh_prox AS nota_depois
FROM seq
WHERE prox > numero + 1
ORDER BY cnpj, modelo, serie, falta_de;
GO


/* PASSO 4 - Itens das notas com pendência (produto, quantidade, valor).
   Só traz as que têm XML guardado (tem_xml = 1 no passo 2).
   Se der erro em DECOMPRESS, o SQL Server é anterior ao 2016: pule este passo. */
SELECT p.loja, p.cnpj, p.dhEmi, p.serie, p.numero, p.status, p.cStat, p.motivo,
       d.i.value('(*:prod/*:cProd)[1]', 'varchar(60)')    AS codigo,
       d.i.value('(*:prod/*:xProd)[1]', 'nvarchar(200)')  AS produto,
       d.i.value('(*:prod/*:qCom)[1]',  'decimal(18,4)')  AS quantidade,
       d.i.value('(*:prod/*:vProd)[1]', 'decimal(18,2)')  AS valor,
       d.i.value('(*:prod/*:vDesc)[1]', 'decimal(18,2)')  AS desconto,
       p.ID AS chave
FROM #nf p
JOIN [FiscalGateway].[dbo].[NFe] n WITH (NOLOCK) ON n.ID = p.ID
CROSS APPLY (SELECT TRY_CONVERT(xml, CASE WHEN SUBSTRING(n.xml_proc_bin, 1, 2) = 0x1F8B
                                          THEN DECOMPRESS(n.xml_proc_bin)
                                          ELSE CONVERT(varbinary(max), n.xml_proc_bin) END) AS x) c
CROSS APPLY c.x.nodes('//*:det') AS d(i)
WHERE p.autorizada = 0 AND p.tem_xml = 1
ORDER BY p.cnpj, p.dhEmi, p.numero;
GO


/* PASSO 5 - Vendas do caixa que nunca viraram nota.
   O FiscalGateway só conhece o que o caixa mandou para ele. Para achar venda que nem
   chegou lá, é preciso cruzar com o banco do PDV. Esta consulta só procura, em todos os
   bancos do servidor, as tabelas que parecem ser de venda ou de nota.
   Mande o resultado para quem mantém o painel montar o cruzamento.       */
DECLARE @s nvarchar(max) = N'';
SELECT @s = @s + CASE WHEN @s = N'' THEN N'' ELSE N' UNION ALL ' END
  + N'SELECT ' + QUOTENAME(name, '''') + N' COLLATE DATABASE_DEFAULT AS banco, s.name COLLATE DATABASE_DEFAULT AS esquema,'
  + N' t.name COLLATE DATABASE_DEFAULT AS tabela, c.name COLLATE DATABASE_DEFAULT AS coluna'
  + N' FROM ' + QUOTENAME(name) + N'.sys.tables t'
  + N' JOIN ' + QUOTENAME(name) + N'.sys.schemas s ON s.schema_id = t.schema_id'
  + N' JOIN ' + QUOTENAME(name) + N'.sys.columns c ON c.object_id = t.object_id'
  + N' WHERE t.name LIKE ''%vend%'' OR t.name LIKE ''%nfe%'' OR t.name LIKE ''%nfce%'' OR t.name LIKE ''%fiscal%'''
  + N' OR t.name LIKE ''%inutil%'' OR t.name LIKE ''%cupom%'''
FROM sys.databases
WHERE database_id > 4 AND state = 0 AND HAS_DBACCESS(name) = 1;
SET @s = @s + N' ORDER BY banco, tabela, coluna';
EXEC sp_executesql @s;
GO
