-- =====================================================================
--  NF-e Control · migração 010 — busca e comparativo mais rápidos
--  Rodar no SQL Editor depois da 009 (pode rodar de novo sem problema). Não altera nenhuma nota.
--
--  • a busca varre as notas uma vez só (antes eram duas) e, sem filtros, usa os totais prontos da 009
--  • o comparativo é entregue inteiro numa resposta só (antes era recalculado a cada 1.000 linhas)
-- =====================================================================
begin;
create or replace function public.nfce_buscar(
  p_cnpjs text[] default null, p_de text default null, p_ate text default null, p_numero int default null, p_chave text default null,
  p_produto text default null, p_pagamento text default null, p_canal text default null, p_min numeric default null, p_max numeric default null,
  p_ordem text default 'recentes', p_limite int default 50, p_offset int default 0)
returns table (chave text, cnpj text, mes text, loja text, endereco text, n int, dh text, total numeric, descontos numeric, icms numeric,
               pagamentos jsonb, info text, itens jsonb, qtd_total bigint, soma_total numeric)
language plpgsql stable security invoker set search_path = public as $$
#variable_conflict use_column
declare
  w text := 'not exists (select 1 from nfce_fora f where f.emit = t.emit and f.n = t.n and f.tp = t.tp and f.cod = t.cod)';
  ch constant text := 'nfce_dec_chave(e.uf, e.cnpj, t.dh, t.n, t.tp, t.cod)';
  ordem text; v_qtd bigint; v_soma numeric; v_emit smallint[]; v_prod text[]; v_de timestamp; v_ate timestamp;
begin
  if cardinality(p_cnpjs) > 0 then select array_agg(d.id) into v_emit from nfce_d_emitente d where d.cnpj = any (p_cnpjs); w := w || ' and t.emit = any ($1)'; end if;
  -- o painel manda sempre dia 31: datas que não existem viram o último dia do mês
  v_de := case when p_de is not null then (left(p_de, 7) || '-01')::timestamp + (substr(p_de, 9, 2)::int - 1) * interval '1 day' end;
  v_ate := case when p_ate is not null then least((left(p_ate, 7) || '-01')::timestamp + substr(p_ate, 9, 2)::int * interval '1 day', (left(p_ate, 7) || '-01')::timestamp + interval '1 month') end;
  if v_de is not null  then w := w || ' and t.dh >= $2'; end if;
  if v_ate is not null then w := w || ' and t.dh < $3'; end if;
  if p_numero is not null then w := w || ' and t.n = $4'; end if;
  if p_chave is not null then
    w := w || ' and ' || ch || ' like $5 || ''%''';
    if length(p_chave) >= 34 then w := w || ' and t.n = substr($5, 26, 9)::int'; end if;
  end if;
  if p_produto is not null then
    select array_agg(d.id::text) into v_prod from nfce_d_produto d where d.xprod ilike '%' || p_produto || '%' or d.cprod = p_produto;
    if v_prod is null then return; end if;
    w := w || ' and exists (select 1 from string_to_table(t.itens, '';'') i where split_part(i, '','', 1) = any ($6))';
  end if;
  if p_pagamento is not null then w := w || ' and '';'' || t.pag like ''%;'' || $7 || '',%'''; end if;
  if p_canal is not null then w := w || ' and t.entrega = ($8 = ''entrega'')'; end if;
  if p_min is not null then w := w || ' and t.total >= $9 * 100'; end if;
  if p_max is not null then w := w || ' and t.total <= $10 * 100'; end if;

  -- desempate equivalente à ordem da chave, sem montar a chave de todas as notas
  ordem := case p_ordem when 'antigas' then 't.dh asc, ' when 'maior_valor' then 't.total desc, t.dh desc, ' when 'menor_valor' then 't.total asc, t.dh desc, ' else 't.dh desc, ' end
           || 'e.uf, e.cnpj, (t.tp < 10000), t.tp / 10, t.n, t.tp, t.cod';
  if p_numero is null and p_chave is null and p_produto is null and p_pagamento is null and p_canal is null and p_min is null and p_max is null
     and coalesce(v_de = date_trunc('month', v_de), true) and coalesce(v_ate = date_trunc('month', v_ate), true) then
    -- só loja e meses inteiros: os totais já estão prontos (009)
    select coalesce(sum(r.notas), 0), coalesce(sum(round(r.total::numeric, 2)), 0) into v_qtd, v_soma from nfce_resumo r
      where (coalesce(cardinality(p_cnpjs), 0) = 0 or r.cnpj = any (p_cnpjs)) and (v_de is null or r.mes >= to_char(v_de, 'YYYY-MM')) and (v_ate is null or r.mes < to_char(v_ate, 'YYYY-MM'));
    if v_qtd = 0 then return; end if;
    w := 'select t.*, e.uf, e.cnpj, $13::bigint as qtd, $14::numeric as soma from nfce_c t join nfce_d_emitente e on e.id = t.emit where ' || w || ' order by ' || ordem || ' limit $11 offset $12';
  else
    -- uma varredura só: acha as notas, soma tudo e separa a página
    w := 'select c.*, p.uf, p.cnpj, p.qtd, p.soma from (
            with a as materialized (select t.emit, t.n, t.tp, t.cod, t.dh, t.total from nfce_c t join nfce_d_emitente e on e.id = t.emit where ' || w || ')
            select t.emit, t.n, t.tp, t.cod, e.uf, e.cnpj, (select count(*) from a) as qtd, (select sum(total) / 100.0 from a) as soma
            from a t join nfce_d_emitente e on e.id = t.emit order by ' || ordem || ' limit $11 offset $12) p
          cross join lateral (select * from nfce_c x where x.emit = p.emit and x.n = p.n and x.tp = p.tp and x.cod = p.cod offset 0) c';
  end if;
  return query execute
    'with t as materialized (' || w || ')
     select nfce_dec_chave(t.uf, t.cnpj, t.dh, t.n, t.tp, t.cod), t.cnpj, to_char(t.dh, ''YYYY-MM''), l.loja, l.endereco, t.n, to_char(t.dh, ''YYYY-MM-DD"T"HH24:MI''), round(t.total / 100.0, 2),
            round(t.descontos / 100.0, 2), round(t.icms / 100.0, 2), nfce_dec_pag(t.pag), nfce_dec_info(x.modelo, t.vars), nfce_dec_itens(t.itens), t.qtd, round(t.soma, 2)
     from t join nfce_d_loja l on l.id = t.loja join nfce_d_texto x on x.id = t.texto order by ' || regexp_replace(ordem, '\me\.', 't.', 'g')
    using v_emit, v_de, v_ate, p_numero, p_chave, v_prod, p_pagamento, p_canal, p_min, p_max, least(greatest(p_limite, 1), 1000), greatest(p_offset, 0), v_qtd, v_soma;
end $$;
create or replace function public.nfce_comparativo_tudo(p_meses text[], p_cnpjs text[] default null)
returns jsonb language sql stable security invoker set search_path = public as $$
  select coalesce(jsonb_agg(jsonb_build_array(mes, cprod, xprod, quantidade, valor, notas) order by valor desc, mes, cprod, xprod), '[]')
  from nfce_comparativo(p_meses, p_cnpjs) $$;
revoke execute on function public.nfce_comparativo_tudo(text[], text[]) from public, anon;
grant execute on function public.nfce_comparativo_tudo(text[], text[]) to authenticated, service_role;

-- o resumo e a busca consultam estas listas com o login de quem está no painel
grant select on public.nfce_canceladas, public.nfce_repetidas to authenticated, service_role;

commit;
notify pgrst, 'reload schema';
select 'Migração 010 aplicada' as resultado;
