-- =====================================================================
--  NF-e Control · migração 007 — notas compactas (cabem no plano gratuito)
--  Rodar no SQL Editor depois da 006 (pode rodar de novo sem problema).
--
--  Nada é apagado: se já existir a tabela antiga, ela vira nfce_notas_antiga e os
--  dados são convertidos por nfce_converter() (o script carregar-banco.mjs chama).
--
--  O que muda: loja, produto e os textos repetidos ficam guardados uma vez só, e a nota
--  aponta para eles. nfce_notas continua existindo, agora como VIEW com as mesmas colunas
--  e os mesmos valores. A gravação passa a ser por nfce_importar(), que confere cada nota
--  (decodifica e compara com a original) e para antes de o banco chegar ao limite.
--  XML não é mais aceito no banco: fica no arquivo compacto (scripts/arquivo-xml.mjs).
-- =====================================================================

do $$ begin
  if exists (select 1 from pg_class c join pg_namespace s on s.oid = c.relnamespace where s.nspname = 'public' and c.relname = 'nfce_notas' and c.relkind = 'r') then
    drop view if exists public.nfce_resumo, public.nfce_notas_ativas, public.nfce_importacoes;
    alter table public.nfce_notas rename to nfce_notas_antiga;
  end if;
end $$;

-- ---------- textos que se repetem ----------
create table if not exists public.nfce_d_emitente (id smallint generated always as identity primary key, uf text not null, cnpj text not null unique);
create table if not exists public.nfce_d_loja     (id smallint generated always as identity primary key, loja text not null, endereco text not null, unique (loja, endereco));
create table if not exists public.nfce_d_produto  (id int generated always as identity primary key, cprod text not null, xprod text not null);
create unique index if not exists nfce_d_produto_un on public.nfce_d_produto (md5(cprod || E'\x01' || xprod));
create table if not exists public.nfce_d_texto    (id int generated always as identity primary key, modelo text not null);
create unique index if not exists nfce_d_texto_un on public.nfce_d_texto (md5(modelo));
create table if not exists public.nfce_d_lote     (id int generated always as identity primary key, em timestamptz not null, por uuid);
create unique index if not exists nfce_d_lote_un on public.nfce_d_lote (em, coalesce(por, '00000000-0000-0000-0000-000000000000'));

-- ---------- a nota ----------
create table if not exists public.nfce_c (
  dh        timestamp not null,
  n         int not null,
  cod       int not null,        -- código numérico + dígito da chave (9 dígitos)
  total     int not null,        -- centavos
  descontos int not null,
  icms      int not null,
  texto     int not null,        -- modelo do infCpl (nfce_d_texto)
  lote      int not null,        -- quando/quem importou (nfce_d_lote)
  emit      smallint not null,
  loja      smallint not null,
  tp        smallint not null,   -- série * 10 + tpEmis (+ 10000 se modelo 55)
  entrega   boolean not null,
  pag       text not null,       -- tPag,valor;tPag,valor
  itens     text not null,       -- produto,quantidade,valor,desconto;...  (quantidade 1 e desconto 0 ficam vazios)
  vars      text not null,       -- partes variáveis do infCpl
  primary key (emit, n, tp, cod)
);
create index if not exists nfce_c_emit_dh on public.nfce_c (emit, dh);
create index if not exists nfce_c_dh on public.nfce_c (dh);

-- ---------- codificar / decodificar ----------
create or replace function public.nfce_dec_chave(uf text, cnpj text, dh timestamp, n int, tp smallint, cod int) returns text language sql stable as $$
  select uf || to_char(dh, 'YYMM') || cnpj || case when tp >= 10000 then '55' else '65' end || lpad(((tp % 10000) / 10)::text, 3, '0')
      || lpad(n::text, 9, '0') || (tp % 10)::text || lpad(cod::text, 9, '0') $$;

create or replace function public.nfce_dec_info(modelo text, vars text) returns text language sql immutable as $$
  select string_agg(m || coalesce(v, ''), '' order by o)
  from unnest(string_to_array(modelo, E'\x01'), string_to_array(vars, E'\x01', null)) with ordinality x(m, v, o) $$;

create or replace function public.nfce_dec_pag(p text) returns jsonb language sql immutable as $$
  select coalesce(jsonb_agg(jsonb_build_array(split_part(x, ',', 1), split_part(x, ',', 2)::numeric) order by o), '[]')
  from string_to_table(nullif(p, ''), ';') with ordinality t(x, o) $$;

create or replace function public.nfce_dec_itens(p text) returns jsonb language sql stable as $$
  select coalesce(jsonb_agg(jsonb_build_array(d.cprod, d.xprod, coalesce(nullif(split_part(x, ',', 2), '')::numeric, 1),
                                              split_part(x, ',', 3)::numeric, coalesce(nullif(split_part(x, ',', 4), '')::numeric, 0)) order by o), '[]')
  from string_to_table(nullif(p, ''), ';') with ordinality t(x, o)
  cross join lateral (select cprod, xprod from public.nfce_d_produto where id = split_part(x, ',', 1)::int offset 0) d $$;   -- offset 0: busca pelo índice, sem varrer a tabela

create or replace view public.nfce_notas with (security_invoker = on) as
  select public.nfce_dec_chave(e.uf, e.cnpj, c.dh, c.n, c.tp, c.cod) as chave, e.cnpj, to_char(c.dh, 'YYYY-MM') as mes, l.loja, l.endereco, c.n,
         to_char(c.dh, 'YYYY-MM-DD"T"HH24:MI') as dh, (c.total / 100.0)::numeric(14,2) as total, (c.descontos / 100.0)::numeric(14,2) as descontos,
         (c.icms / 100.0)::numeric(14,2) as icms, public.nfce_dec_pag(c.pag) as pagamentos, public.nfce_dec_info(t.modelo, c.vars) as info,
         public.nfce_dec_itens(c.itens) as itens, o.em as importado_em, o.por as importado_por
  from public.nfce_c c
  join public.nfce_d_emitente e on e.id = c.emit join public.nfce_d_loja l on l.id = c.loja
  join public.nfce_d_texto t on t.id = c.texto join public.nfce_d_lote o on o.id = c.lote;

-- ---------- gravação ----------
-- Interna: recebe as notas no formato da view. Notas que já existem são ignoradas. Devolve quantas entraram.
create or replace function public.nfce_gravar(p jsonb) returns int language plpgsql security definer set search_path = public as $$
declare
  rx constant text := '(No\.venda: |ficha |entrega |mesa |comanda |R\$: |Fed, )([\d.,]+)|(;Nome:|;ID:|;Ender:|;Ref:)([^;]*)';
  q int; ruim text;
begin
  create temp table if not exists nfce_tmp (
    chave text, cnpj text, mes text, loja text, endereco text, n int, dh text, total numeric, descontos numeric, icms numeric,
    pagamentos jsonb, info text, itens jsonb, importado_em timestamptz, importado_por uuid, modelo text, vars text, pag text, it text) on commit drop;
  truncate nfce_tmp;
  insert into nfce_tmp
    select distinct on (r.chave) r.*, regexp_replace(r.info, rx, E'\\1\\3\x01', 'g'),
           coalesce((select string_agg(coalesce(m[2], m[4], ''), E'\x01' order by o) from regexp_matches(r.info, rx, 'g') with ordinality x(m, o)), '')
    from jsonb_to_recordset(p) r (chave text, cnpj text, mes text, loja text, endereco text, n int, dh text, total numeric, descontos numeric, icms numeric,
                                  pagamentos jsonb, info text, itens jsonb, importado_em timestamptz, importado_por uuid);
  select chave into ruim from nfce_tmp where chave !~ '^\d{44}$' or dh !~ '^\d{4}-\d\d-\d\dT\d\d:\d\d$' or substr(chave, 21, 2) not in ('55', '65') or info ~ E'\x01' limit 1;
  if ruim is not null then raise exception 'Nota com formato inválido: %', ruim; end if;
  -- texto que o modelo não reproduz exatamente é guardado inteiro
  update nfce_tmp set modelo = E'\x01', vars = info where nfce_dec_info(modelo, vars) is distinct from info;

  insert into nfce_d_emitente (uf, cnpj) select distinct left(chave, 2), cnpj from nfce_tmp t where not exists (select 1 from nfce_d_emitente d where d.cnpj = t.cnpj) on conflict do nothing;
  insert into nfce_d_loja (loja, endereco) select distinct loja, endereco from nfce_tmp t where not exists (select 1 from nfce_d_loja d where d.loja = t.loja and d.endereco = t.endereco) on conflict do nothing;
  insert into nfce_d_texto (modelo) select distinct modelo from nfce_tmp t where not exists (select 1 from nfce_d_texto d where md5(d.modelo) = md5(t.modelo)) on conflict do nothing;
  insert into nfce_d_lote (em, por) select distinct importado_em, importado_por from nfce_tmp t
    where not exists (select 1 from nfce_d_lote d where d.em = t.importado_em and d.por is not distinct from t.importado_por) on conflict do nothing;
  insert into nfce_d_produto (cprod, xprod) select distinct e ->> 0, e ->> 1 from nfce_tmp t, jsonb_array_elements(t.itens) e
    where not exists (select 1 from nfce_d_produto d where md5(d.cprod || E'\x01' || d.xprod) = md5((e ->> 0) || E'\x01' || (e ->> 1))) on conflict do nothing;

  update nfce_tmp t set
    pag = coalesce((select string_agg((e ->> 0) || ',' || trim_scale((e ->> 1)::numeric), ';' order by o) from jsonb_array_elements(t.pagamentos) with ordinality x(e, o)), ''),
    it = coalesce((select string_agg(d.id || ',' || case when (e ->> 2)::numeric = 1 then '' else trim_scale((e ->> 2)::numeric)::text end || ',' || trim_scale((e ->> 3)::numeric)
                                     || case when (e ->> 4)::numeric = 0 then '' else ',' || trim_scale((e ->> 4)::numeric) end, ';' order by o)
                   from jsonb_array_elements(t.itens) with ordinality x(e, o)
                   cross join lateral (select id from nfce_d_produto where md5(cprod || E'\x01' || xprod) = md5((e ->> 0) || E'\x01' || (e ->> 1)) offset 0) d), '')
  where t.chave is not null;   -- o Supabase recusa UPDATE sem WHERE

  -- confere: o que será gravado, decodificado, tem de ser igual ao que chegou
  select t.chave into ruim from nfce_tmp t join nfce_d_emitente e on e.cnpj = t.cnpj
  where nfce_dec_chave(e.uf, e.cnpj, t.dh::timestamp, t.n, nfce_tp(t.chave), right(t.chave, 9)::int) <> t.chave
     or left(t.dh, 7) <> t.mes or nfce_dec_pag(t.pag) <> t.pagamentos or nfce_dec_itens(t.it) <> t.itens
     or trunc(t.total * 100) <> t.total * 100 or trunc(t.descontos * 100) <> t.descontos * 100 or trunc(t.icms * 100) <> t.icms * 100 limit 1;
  if ruim is not null then raise exception 'A nota % não pôde ser guardada sem perda', ruim; end if;

  insert into nfce_c (dh, n, cod, total, descontos, icms, texto, lote, emit, loja, tp, entrega, pag, itens, vars)
  select t.dh::timestamp, t.n, right(t.chave, 9)::int, t.total * 100, t.descontos * 100, t.icms * 100, x.id, o.id, e.id, l.id, nfce_tp(t.chave),
         t.info ~* 'venda:\s*\d+\s*-\s*entrega', t.pag, t.it, t.vars
  from nfce_tmp t join nfce_d_emitente e on e.cnpj = t.cnpj join nfce_d_loja l on l.loja = t.loja and l.endereco = t.endereco
  join nfce_d_texto x on md5(x.modelo) = md5(t.modelo) join nfce_d_lote o on o.em = t.importado_em and o.por is not distinct from t.importado_por
  order by e.id, t.dh
  on conflict do nothing;
  get diagnostics q = row_count;
  return q;
end $$;

create or replace function public.nfce_tp(chave text) returns smallint language sql immutable as $$
  select (substr(chave, 23, 3)::int * 10 + substr(chave, 35, 1)::int + case when substr(chave, 21, 2) = '55' then 10000 else 0 end)::smallint $$;

-- Espaço usado e limite de segurança (o plano gratuito bloqueia a gravação em 500 MB)
create or replace function public.nfce_espaco() returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object('usado', pg_database_size(current_database()), 'parar_em', 450 * 1024 * 1024::bigint, 'limite', 500 * 1024 * 1024::bigint) $$;

-- Chamada pelo painel: a data e o usuário são os da sessão. Pela chave secret (carregar-banco.mjs), mantém os originais.
create or replace function public.nfce_importar(p jsonb) returns int language plpgsql security definer set search_path = public as $$
begin
  if pg_database_size(current_database()) > 450 * 1024 * 1024::bigint then
    raise exception 'Importação bloqueada: o banco passou de 450 MB e o limite do plano gratuito é 500 MB. Nenhuma nota deste lote foi gravada.';
  end if;
  if auth.uid() is not null then
    p := (select coalesce(jsonb_agg(e || jsonb_build_object('importado_em', now(), 'importado_por', auth.uid())), '[]') from jsonb_array_elements(p) e);
  else
    p := (select coalesce(jsonb_agg(jsonb_build_object('importado_em', now()) || e), '[]') from jsonb_array_elements(p) e);
  end if;
  return nfce_gravar(p);
end $$;

-- Converte até p_max notas da tabela antiga; devolve quantas faltavam e foram lidas (0 = terminou)
create or replace function public.nfce_converter(p_max int default 2000, p_depois text default '') returns jsonb language plpgsql security definer set search_path = public as $$
declare j jsonb; ult text; q int;
begin
  if to_regclass('public.nfce_notas_antiga') is null then return jsonb_build_object('lidas', 0); end if;
  execute 'select jsonb_agg(to_jsonb(x)), max(chave), count(*) from (select * from public.nfce_notas_antiga where chave > $1 order by chave limit $2) x' into j, ult, q using p_depois, p_max;
  if q > 0 then perform nfce_gravar(j); end if;
  return jsonb_build_object('lidas', q, 'ultima', ult);
end $$;

-- ---------- canceladas e repetidas ----------
create or replace view public.nfce_fora with (security_invoker = on) as
  select f.chave, f.motivo, e.id as emit, substr(f.chave, 26, 9)::int as n, public.nfce_tp(f.chave) as tp, right(f.chave, 9)::int as cod
  from (select chave, cnpj, 'c' as motivo from public.nfce_canceladas
        union all select r.chave, r.cnpj, 'r' from public.nfce_repetidas r where not exists (select 1 from public.nfce_canceladas c where c.chave = r.chave)) f
  join public.nfce_d_emitente e on e.cnpj = substr(f.chave, 7, 14);

create or replace function public.nfce_marcar_repetidas(p_cnpjs text[] default null)
returns int language plpgsql security definer set search_path = public set enable_nestloop = off as $$
declare n int;
begin
  delete from public.nfce_repetidas r where p_cnpjs is null or cardinality(p_cnpjs) = 0 or r.cnpj = any (p_cnpjs);
  -- só vale comparar notas de mesmo valor e mesmos itens com uma vizinha a até 30 min (o resto nem é decodificado)
  with viz as (
    select c.*, c.dh - lag(c.dh) over w as antes, lead(c.dh) over w - c.dh as depois
    from nfce_c c join nfce_d_emitente e on e.id = c.emit
    where (p_cnpjs is null or cardinality(p_cnpjs) = 0 or e.cnpj = any (p_cnpjs)) and c.total > 0
      and not exists (select 1 from nfce_fora f where f.motivo = 'c' and f.emit = c.emit and f.n = c.n and f.tp = c.tp and f.cod = c.cod)
    window w as (partition by c.emit, c.total, c.itens order by c.dh)
  ), base as materialized (
    select c.emit, c.n, c.tp, c.cod, c.dh, c.total, c.itens, regexp_match(nfce_dec_info(t.modelo, c.vars), 'venda:\s*(\d+)\s*-\s*(ficha|entrega|mesa|comanda)\s*(\d+)', 'i') as m
    from viz c join nfce_d_texto t on t.id = c.texto where c.antes <= interval '30 min' or c.depois <= interval '30 min'
  ), v as materialized (
    select b.*, b.tp % 10 as te, m[1] as venda, lower(m[2]) || ' ' || m[3] as ref from base b where m is not null
  ), par as (
    select b.emit, b.n, b.tp, b.cod, b.dh, b.te, k.n as kn, k.tp as ktp, k.cod as kcod, k.dh as kdh, k.te as kte
    from v b join v k on k.emit = b.emit and k.venda = b.venda and k.ref = b.ref and k.total = b.total and k.itens = b.itens
     and (k.n, k.tp, k.cod) <> (b.n, b.tp, b.cod) and abs(extract(epoch from b.dh - k.dh)) <= 1800
  ), ch as (
    select nfce_dec_chave(e.uf, e.cnpj, p.dh, p.n, p.tp, p.cod) as chave, e.cnpj, nfce_dec_chave(e.uf, e.cnpj, p.kdh, p.kn, p.ktp, p.kcod) as fica, p.te, p.kte
    from par p join nfce_d_emitente e on e.id = p.emit
  )
  insert into public.nfce_repetidas (chave, cnpj, fica, motivo)
  select distinct on (chave) chave, cnpj, fica, case when kte = 9 and te <> 9 then 'online + contingência da mesma venda' else 'mesma venda emitida duas vezes' end
  from ch where (kte = 9 and te <> 9) or (kte = te and fica < chave)
  order by chave, fica;
  get diagnostics n = row_count;
  return n;
end $$;

create or replace view public.nfce_notas_ativas with (security_invoker = on) as
  select n.* from public.nfce_notas n
  where not exists (select 1 from public.nfce_canceladas c where c.chave = n.chave)
    and not exists (select 1 from public.nfce_repetidas r where r.chave = n.chave);

create or replace view public.nfce_resumo with (security_invoker = on) as
  with g as (
    select c.emit, date_trunc('month', c.dh) as m, f.motivo, max(c.loja) as loja, count(*) as q, sum(c.total) as v
    from public.nfce_c c left join public.nfce_fora f on f.emit = c.emit and f.n = c.n and f.tp = c.tp and f.cod = c.cod
    group by 1, 2, 3)
  select e.cnpj, to_char(g.m, 'YYYY-MM') as mes, max(l.loja) as loja, max(l.endereco) as endereco,
         coalesce(sum(q) filter (where motivo is null), 0)::int as notas, (coalesce(sum(v) filter (where motivo is null), 0) / 100.0)::float8 as total,
         coalesce(sum(q) filter (where motivo = 'c'), 0)::int as canceladas, (coalesce(sum(v) filter (where motivo = 'c'), 0) / 100.0)::float8 as total_cancelado,
         coalesce(sum(q) filter (where motivo = 'r'), 0)::int as repetidas, (coalesce(sum(v) filter (where motivo = 'r'), 0) / 100.0)::float8 as total_repetido
  from g join public.nfce_d_emitente e on e.id = g.emit join public.nfce_d_loja l on l.id = g.loja
  group by e.cnpj, g.m;

create or replace view public.nfce_importacoes as
  select o.por as importado_por, sum(c.q)::int as notas, max(o.em) as ultima
  from (select lote, count(*) as q from public.nfce_c group by lote) c join public.nfce_d_lote o on o.id = c.lote group by o.por;

-- ---------- leitura de um mês, busca e comparativo (mesmos resultados de antes) ----------
create or replace function public.nfce_mes(p_cnpj text, p_mes text, p_limite int default 1000, p_offset int default 0)
returns setof public.nfce_notas language sql stable security invoker set search_path = public as $$
  with p as materialized (
    select c.emit, c.n, c.tp, c.cod from nfce_c c
    where c.emit = (select id from nfce_d_emitente where cnpj = p_cnpj) and c.dh >= (p_mes || '-01')::timestamp and c.dh < (p_mes || '-01')::timestamp + interval '1 month'
      and not exists (select 1 from nfce_fora f where f.emit = c.emit and f.n = c.n and f.tp = c.tp and f.cod = c.cod)
    order by c.tp / 10, c.n, c.tp, c.cod limit least(p_limite, 1000) offset p_offset)
  select nfce_dec_chave(e.uf, e.cnpj, c.dh, c.n, c.tp, c.cod), e.cnpj, to_char(c.dh, 'YYYY-MM'), l.loja, l.endereco, c.n, to_char(c.dh, 'YYYY-MM-DD"T"HH24:MI'),
         (c.total / 100.0)::numeric(14,2), (c.descontos / 100.0)::numeric(14,2), (c.icms / 100.0)::numeric(14,2), nfce_dec_pag(c.pag), nfce_dec_info(t.modelo, c.vars),
         nfce_dec_itens(c.itens), o.em, o.por
  from p join nfce_c c using (emit, n, tp, cod) join nfce_d_emitente e on e.id = c.emit join nfce_d_loja l on l.id = c.loja
  join nfce_d_texto t on t.id = c.texto join nfce_d_lote o on o.id = c.lote
  order by c.tp / 10, c.n, c.tp, c.cod $$;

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

  execute 'select count(*), coalesce(sum(t.total), 0) / 100.0 from nfce_c t join nfce_d_emitente e on e.id = t.emit where ' || w into v_qtd, v_soma
    using v_emit, v_de, v_ate, p_numero, p_chave, v_prod, p_pagamento, p_canal, p_min, p_max;
  if v_qtd = 0 then return; end if;
  ordem := case p_ordem when 'antigas' then 'dh asc, ' when 'maior_valor' then 'total desc, dh desc, ' when 'menor_valor' then 'total asc, dh desc, ' else 'dh desc, ' end;
  return query execute
    'with p as materialized (select t.*, ' || ch || ' as ch, e.cnpj from nfce_c t join nfce_d_emitente e on e.id = t.emit where ' || w || ' order by ' ||
      replace(replace(ordem, 'dh ', 't.dh '), 'total ', 't.total ') || ch || ' limit $11 offset $12)
     select p.ch, p.cnpj, to_char(p.dh, ''YYYY-MM''), l.loja, l.endereco, p.n, to_char(p.dh, ''YYYY-MM-DD"T"HH24:MI''), round(p.total / 100.0, 2), round(p.descontos / 100.0, 2),
            round(p.icms / 100.0, 2), nfce_dec_pag(p.pag), nfce_dec_info(x.modelo, p.vars), nfce_dec_itens(p.itens), $13, round($14, 2)
     from p join nfce_d_loja l on l.id = p.loja join nfce_d_texto x on x.id = p.texto order by ' || replace(replace(ordem, 'dh ', 'p.dh '), 'total ', 'p.total ') || 'p.ch'
    using v_emit, v_de, v_ate, p_numero, p_chave, v_prod, p_pagamento, p_canal, p_min, p_max, least(greatest(p_limite, 1), 1000), greatest(p_offset, 0), v_qtd, v_soma;
end $$;

create or replace function public.nfce_comparativo(p_meses text[], p_cnpjs text[] default null)
returns table (mes text, cprod text, xprod text, quantidade numeric, valor numeric, notas bigint)
language sql stable security invoker set search_path = public as $$
  with i as (
    select to_char(c.dh, 'YYYY-MM') as mes, split_part(x, ',', 1)::int as p, c.emit, c.n, c.tp, c.cod,
           sum(coalesce(nullif(split_part(x, ',', 2), '')::numeric, 1)) as q, sum(split_part(x, ',', 3)::numeric - coalesce(nullif(split_part(x, ',', 4), '')::numeric, 0)) as v
    from unnest(p_meses) pm join nfce_c c on c.dh >= (pm || '-01')::timestamp and c.dh < (pm || '-01')::timestamp + interval '1 month'
    cross join lateral string_to_table(nullif(c.itens, ''), ';') x
    where (p_cnpjs is null or cardinality(p_cnpjs) = 0 or c.emit in (select id from nfce_d_emitente where cnpj = any (p_cnpjs)))
      and not exists (select 1 from nfce_fora f where f.emit = c.emit and f.n = c.n and f.tp = c.tp and f.cod = c.cod)
    group by 1, 2, 3, 4, 5, 6)
  select i.mes, d.cprod, d.xprod, sum(i.q), sum(i.v), count(*) from i join nfce_d_produto d on d.id = i.p
  group by 1, 2, 3 order by 5 desc, 1, 2, 3 $$;

-- ---------- segurança: só logados leem; ninguém altera nem apaga ----------
do $$ declare t text; begin
  foreach t in array array['nfce_c', 'nfce_d_emitente', 'nfce_d_loja', 'nfce_d_produto', 'nfce_d_texto', 'nfce_d_lote'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists "leitura" on public.%I', t);
    execute format('create policy "leitura" on public.%I for select to authenticated using (true)', t);
    execute format('revoke all on public.%I from anon, authenticated', t);
    execute format('grant select on public.%I to authenticated', t);
    execute format('drop trigger if exists imutavel on public.%I', t);
    execute format('create trigger imutavel before update or delete on public.%I for each row execute function public.nfce_impede_alteracao()', t);
    execute format('drop trigger if exists sem_truncate on public.%I', t);
    execute format('create trigger sem_truncate before truncate on public.%I for each statement execute function public.nfce_impede_alteracao()', t);
  end loop;
end $$;
revoke all on public.nfce_notas, public.nfce_notas_ativas, public.nfce_resumo, public.nfce_fora from anon, authenticated;
grant select on public.nfce_notas, public.nfce_notas_ativas, public.nfce_resumo, public.nfce_fora to authenticated, service_role;
revoke all on public.nfce_importacoes from anon, authenticated;
grant select on public.nfce_importacoes, public.nfce_c, public.nfce_d_emitente, public.nfce_d_loja, public.nfce_d_produto, public.nfce_d_texto, public.nfce_d_lote to service_role;
revoke execute on function public.nfce_gravar(jsonb), public.nfce_converter(int, text) from public, anon, authenticated;
revoke execute on function public.nfce_importar(jsonb), public.nfce_espaco(), public.nfce_mes(text, text, int, int), public.nfce_marcar_repetidas(text[]),
  public.nfce_buscar(text[], text, text, int, text, text, text, text, numeric, numeric, text, int, int), public.nfce_comparativo(text[], text[]) from public, anon;
grant execute on function public.nfce_importar(jsonb), public.nfce_espaco(), public.nfce_mes(text, text, int, int), public.nfce_marcar_repetidas(text[]),
  public.nfce_buscar(text[], text, text, int, text, text, text, text, numeric, numeric, text, int, int), public.nfce_comparativo(text[], text[]) to authenticated, service_role;
grant execute on function public.nfce_converter(int, text) to service_role;
-- XML não entra mais no banco
do $$ begin if to_regclass('public.nfce_xml') is not null then revoke insert on public.nfce_xml from anon, authenticated; end if; end $$;

notify pgrst, 'reload schema';
