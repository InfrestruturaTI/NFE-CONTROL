# RPA - Exportacao de XML de Nota Fiscal (todos os servidores)

## Comandar pelo NFE Control (aba Buscar XMLs)

1. Entre em https://nfe-control.vercel.app como administrador ou gestor.
   Pode ser de qualquer computador.
2. No PC do robo, deixe o Master Control aberto e logado, com a tela
   desbloqueada. O robo liga sozinho com o Windows, sem janela, e volta sozinho
   se cair (`vigia.pyw`; para isso, abra uma vez o `Instalar neste PC.bat`).
   Para desligar: `Desligar robo.bat`. Para ligar de novo: botao **Ligar robo**
   do site, nesse PC, ou `Agente NFE Control.bat`.
3. Na aba **Buscar XMLs**, escolha as datas e os servidores e clique em
   **Iniciar busca**.

O agente pega o pedido em ate 15 segundos, roda as 8 etapas em cada servidor e
mostra o andamento no site. O `.zip` fica na Area de Trabalho de cada servidor.
Periodo ja feito com sucesso e pulado.

**Importar sozinho.** Crie no site um usuario para o robo (Admin > Novo usuario,
papel Usuario) e abra o `Configurar login do robo.bat` uma vez. Dai em diante,
depois de exportar, o robo abre o site publicado numa janela anonima
(Edge, Chrome ou Firefox) do proprio servidor, faz o login, importa o `.zip` e fecha a janela
([importar_site.py](importar_site.py)). O site separa as notas por loja pelo
CNPJ do XML, e o robo confere no banco quantas entraram. A senha fica cifrada
pelo Windows em `acesso_site.dat`. Sem esse login, ele so exporta.

O PC precisa ficar desbloqueado, e ninguem pode usar o mouse durante a busca.
**Parar** no site termina a etapa atual e para; o mouse no canto superior
esquerdo aborta na hora.

A chave que liga os dois e a linha `ROBO_CHAVE` do `.env.local` do site
(`NFE_CONTROL_ENV` no `config_local.py`), igual a cadastrada na Vercel. As tabelas vem de
`supabase/011_automacao.sql`, no projeto do site.

---

## Abrir os servidores sozinho (modo atual)

Com `ACESSO = "master_control_auto"` no `config.py`, basta deixar o Master
Control aberto e logado, na tela com a lista. Para cada servidor de
`MASTER_CONTROL_IDS`, o robo pesquisa o ID, confere o ID na linha, da duplo
clique, roda as 8 etapas e fecha a conexao. Conexao que voce ja tinha aberto
ele usa e so minimiza.

```powershell
python main.py --listar-servidores          # nomes e IDs cadastrados
python main.py --servidores MULT03 --ate 2  # so conecta e abre o Launcher
python main.py --servidores MULT05,NFE01    # estes dois
python main.py                              # todos da lista
```

So o numero (`05`) quer dizer MULT; para os outros use o nome (`NFE05`, `FB05`).
Se um servidor for reinstalado, o ID muda: atualize no `config_local.py`.

---

## Acesso pelo RustDesk (opcional)

Com `ACESSO = "rustdesk"` no `config.py`, o robo abre a conexao de cada
servidor pelo ID, roda as 8 etapas, fecha e vai para o proximo.

1. No servidor: instale o RustDesk e defina uma senha permanente.
2. Nesta maquina: conecte uma vez na mao e marque para lembrar a senha.
3. Na conexao, use escala **Original** (nao "Adaptavel") e a melhor qualidade
   de imagem. Com a tela redimensionada, os cliques por distancia erram.
4. Preencha o ID em `RUSTDESK_IDS` no `config.py`.
5. Feche todas as conexoes do RustDesk antes de rodar o robo.

Para usar so janelas ja abertas: `ACESSO = "master_control"`. O restante deste
arquivo foi escrito para esse modo, mas as etapas dentro do servidor sao as mesmas.

---

## Como o Master Control esta montado

O `Master Control 5.20.25.375` e so o **gerenciador** — normalmente fica
minimizado (160x28 em -32000,-32000). Cada servidor abre uma **janela propria**:

```
MULT 05 - SERVIDOR    35.631.524/0005-99   000-000-000   MU...
MULT 03 - SERVIDOR    35.631.524/0003-27   000-000-000   MU...
MULT 14 - SERVIDOR    35.631.524/0014-80   000-000-000   MU...
```

O robo trabalha **nessas janelas MULT**, uma por vez: traz a janela para
frente (restaura se estiver minimizada), roda as 8 etapas, minimiza e vai
para a proxima.

Em cada servidor:

1. Focar a janela do servidor
2. Abrir o Launcher
3. Clicar em **Configurar Nota Fiscal**
4. Login com a senha
5. Menu **Arquivos > Exportar XML**
6. Preencher data de inicio e fim
7. **Carregar Lista** (espera a consulta terminar)
8. **Exportar XML**

O upload para o Google Drive fica para uma segunda fase.

### Duas coisas que o multi-servidor exige

**Sequencial, nunca em paralelo.** O `pyautogui` controla o mouse e o teclado
fisicos — existe um so. Dois servidores ao mesmo tempo e impossivel.

**Busca restrita a janela.** As janelas dos servidores sao visualmente
identicas. Se a busca de imagem varresse a tela toda, o robo acharia o botao
certo na janela do servidor errado. Por isso `RESTRINGIR_BUSCA_A_JANELA = True`
limita toda busca ao retangulo da janela focada. **Nao desligue isso.**

De brinde, isso tambem conserta a deteccao de "tela parou de mudar":
notificacao do WhatsApp e relogio do Windows nao contam mais como atividade.

**Os recortes PNG sao reaproveitados entre todos os servidores** — todos rodam
o mesmo sistema. Voce mapeia uma vez e vale para os 3 (ou 30).

---

## Por onde comecar

**Primeira vez: duplo clique em `COMECE-AQUI.bat`.** Ele conduz os 6 passos da
configuracao inicial, um de cada vez, explicando o que fazer: instala as
bibliotecas, posiciona as janelas nos 2 monitores, confere se o robo enxerga o
servidor, recorta o primeiro tile, testa sem clicar e da o primeiro clique.

**Depois disso, use `rpa.bat`** — menu com tudo: listar servidores, mapear,
checar, os testes por etapa e a execucao final. Quem prefere digitar, os
comandos estao todos abaixo.

Os servidores que entram no modo "todos" ficam na primeira linha do `rpa.bat`:

```bat
set "SERVIDORES=05,03,14"
```

Para incluir mais servidores depois, acrescente o numero: `05,03,14,01,12`.

---

## Instalacao (uma vez so)

```powershell
cd C:\caminho\do\robo
pip install -r requirements.txt
copy config_local.exemplo.py config_local.py
```

Preencha o `config_local.py`: IDs do Master Control, senha do Colibri e o
arquivo que tem a `ROBO_CHAVE`. Ele fica **so neste PC**: o repositorio e
publico e o `.gitignore` bloqueia esse arquivo.

Os idiomas do leitor de tela tambem nao vao no repositorio (30 MB). Crie a
pasta `tessdata` aqui e baixe `por.traineddata` e `eng.traineddata` de
https://github.com/tesseract-ocr/tessdata para dentro dela.

`opencv-python` nao e opcional na pratica: sem ele o reconhecimento de imagem
exige match pixel-perfeito, e tela de acesso remoto (que e comprimida) quase
nunca bate 100%.

Senha fora do codigo (recomendado):

```powershell
setx RPA_NF_SENHA "sua_senha"
```

Depois feche e reabra o PowerShell. Sem isso, a senha do `config_local.py` e usada.

---

## Ordem de trabalho

### Passo 1 - conferir se o robo enxerga os servidores

```powershell
python main.py --listar-servidores
```

Deve sair algo assim:

```
   #    NOME       CNPJ                   ESTADO       TITULO
   ----------------------------------------------------------------
   1    MULT03     35.631.524/0003-27     minimizado   MULT 03 - SERVIDOR ...
   2    MULT05     35.631.524/0005-99     visivel      MULT 05 - SERVIDOR ...
   3    MULT14     35.631.524/0014-80     minimizado   MULT 14 - SERVIDOR ...
```

Nao aparece nada, ou falta algum? Duas causas:

- **A sessao do servidor nao esta aberta.** O robo so trabalha em janela que
  ja existe. Abra a sessao no Master Control primeiro.
- **O titulo e diferente do esperado.** Ajuste `PADRAO_TITULO_SERVIDOR` no
  `config.py` (e um regex; o grupo `(?P<numero>\d+)` pega o numero da filial).

### Passo 2 - recortar as imagens dos botoes

**Faca isso em um servidor so** (o MULT 05, que ja esta visivel). Os recortes
servem para todos.

```powershell
python mapear.py
```

Sobre o Launcher: as vezes ele ja esta na frente quando a sessao e restaurada,
as vezes nao. A etapa 2 trata os dois casos sozinha (`LAUNCHER_JA_ABERTO = False`):
olha se o tile "Configurar Nota Fiscal" esta visivel; se estiver, nao faz nada;
se nao estiver, clica no icone do Colibri **na barra de tarefas da sessao remota**
(o verde/teal) e espera o tile aparecer para confirmar que abriu.

Icone de barra de tarefas e **clique simples** — por isso `"duplo_clique": False`.

O jeito mais facil e o **seletor visual**: ele congela um print da tela e voce
arrasta o retangulo com o mouse, com zoom da selecao para conferir antes de
salvar.

```powershell
python recortar.py btn_configurar_nf          # elemento
python recortar.py --ancora campo_senha       # caixa de texto vazia
```

Pelo menu: `rpa.bat` opcao 3. Para caixas vazias, digite o alvo com `a:` na
frente (`a:campo_senha`).

O `mapear.py` continua disponivel (opcao M do menu) para quem preferir apontar
o mouse ao vivo, ou se o `tkinter` nao estiver instalado.

Elementos a recortar, navegando manualmente:

| Deixe esta tela aberta | Recorte |
|---|---|
| Sessao remota, barra de tarefas visivel | `icone_launcher` |
| Colibri Launcher | `btn_configurar_nf` |
| Tela de login | `btn_entrar` |
| Ja logado | `marca_logado`, `menu_arquivos` |
| Menu Arquivos aberto | `item_exportar_xml` |
| Tela de exportacao | `btn_carregar_lista`, `btn_exportar_xml` |
| Dialogo de confirmacao (se houver) | `btn_confirmar_export` |

Regras de bom recorte:

- Pegue **so o texto/icone** do elemento, sem borda e sem sombra.
- Nao recorte com o mouse em cima (hover muda a cor do botao).
- Nao inclua area que muda de conteudo (contador, data, nome de arquivo,
  **e principalmente o CNPJ / nome do servidor** — isso e diferente em cada
  janela e faria o recorte servir para um servidor so).
- No `btn_configurar_nf`, recorte **so as duas linhas de texto**. A
  engrenagem e identica a do tile "Parametros fiscais" ao lado — se ela
  entrar no recorte, o robo pode clicar no tile errado.
- 60x20 px de texto ja e suficiente. Recorte grande demais fica fragil.

**Opcao 6** (ancora + offset) para as caixas de texto **vazias**:
`campo_senha`, `campo_data_inicio`, `campo_data_fim`. Caixa vazia nao tem
aparencia propria; a opcao 6 recorta o rotulo ao lado ("Senha:", "Data
inicial:"), mede o deslocamento ate a caixa e ja imprime o bloco pronto para
colar no `config.py`.

**Nao use coordenada absoluta.** As janelas MULT abrem com alturas diferentes
(1080 x 1032) e o desktop remoto fica encaixotado no meio da janela com tarja
preta em volta. Se a tarja muda, todo x/y escorrega. Offset e relativo — sobrevive.

### Passo 3 - conferir sem clicar em nada

```powershell
python main.py --checar
python main.py --checar --servidores 05
```

Restringe a busca a janela daquele servidor e mostra o que esta sendo
encontrado agora. Nao da nenhum clique. `[ ? ]` em alvo de tela que nao esta
aberta e normal.

### Passo 4 - subir por partes, em UM servidor

```powershell
python main.py --servidores 05 --ate 2      # so foca a janela e abre o Launcher
python main.py --servidores 05 --ate 4      # ate o login
python main.py --servidores 05 --ate 6      # ate preencher as datas
python main.py --servidores 05              # fluxo completo, so no MULT 05
```

Retomar do meio, com o sistema ja logado na mao:

```powershell
python main.py --servidores 05 --a-partir-de 5
```

### Passo 5 - dois servidores, para validar a troca de janela

```powershell
python main.py --servidores 05,03
```

E aqui que se descobre se a restauracao da janela minimizada e o tempo de
redesenho da sessao remota estao bem ajustados. Se o robo clicar antes da
janela terminar de aparecer, aumente `PAUSA_APOS_FOCAR` no `config.py`.

### Passo 6 - uso normal, todos os servidores

```powershell
python main.py                                      # todos, periodo padrao
python main.py --inicio 01/08/2026 --fim 18/08/2026
python main.py --parar-no-erro                      # para no primeiro que falhar
```

Por padrao, se um servidor falhar o robo **segue para o proximo** e mostra um
resumo no final:

```
   [ OK ] MULT03
   [FALHA] MULT05     Timeout de 20s procurando 'btn_carregar_lista'.
   [ OK ] MULT14

   2 de 3 servidores concluidos
```

---

## Exportacao

A caixa **"Inutilizar numeracao antes de exportar (NFC-e)"** vem marcada no
Colibri. O robo **desmarca** antes de exportar, porque inutilizar nao tem como
desfazer (`INUTILIZAR_ANTES_DE_EXPORTAR = False` no `config.py`). Os numeros
pulados precisam ser inutilizados a parte, pelo fiscal.

O `.zip` e salvo na Area de Trabalho **do servidor**, na pasta `XML` + loja,
que precisa existir em cada um. Exemplo: `XML MULT 05 CP AN\XML DEZEMBRO.zip` (mes
inteiro) ou `XML MULT 05 CP AN\XML DEZEMBRO 29.zip` (so o dia 29). Se o arquivo ja
existir, o robo nao substitui: para e avisa. Os nomes ficam em
`PASTA_EXPORTACAO` e `NOME_ARQUIVO`, no `config.py`.

O robo tambem le as datas de volta na tela depois de digitar e para se nao
forem as pedidas (`CONFERIR_DATAS`).

---

## Periodo e historico

Sem datas, o robo exporta o **mes anterior inteiro**, do dia 1 ao ultimo dia.
Outro mes ja fechado: `python main.py --mes 10/2026`.

As rodadas completas ficam em `historico.csv`, que abre no Excel (feche-o antes
de rodar). Servidor que ja exportou o mes e pulado: se algum falhar, rode de
novo e ele faz so o que falta. Para repetir um periodo, use `--inicio` e `--fim`.

Para voltar a exportar os dias que faltam ate ontem, use
`PERIODO_PADRAO = "pendente"` no `config.py`.

---

## Abortar

Jogue o mouse no **canto superior esquerdo** da tela. O pyautogui interrompe
na hora (FAILSAFE), e o resumo dos servidores ja feitos ainda e impresso.

---

## Quando der errado

Cada etapa salva um print em `logs/`, **com o nome do servidor no arquivo**
(`MULT05_07_lista_carregada.png`, `MULT03_FALHA_btn_carregar_lista.png`). Abra
o print antes de mexer no codigo: em 90% dos casos a tela so nao tinha
carregado ainda, ou o elemento estava diferente do recorte.

| Sintoma | Ajuste |
|---|---|
| "Timeout procurando X" mas X esta na tela | baixe `"conf"` daquele alvo para `0.75` no `config.py` |
| Funciona no MULT 05 e falha nos outros | aumente `PAUSA_APOS_FOCAR` (janela restaurada ainda estava desenhando) |
| Clicou no servidor errado | confira se `RESTRINGIR_BUSCA_A_JANELA = True` |
| Achou o botao errado | recorte um pedaco mais especifico do elemento |
| Caracteres faltando ao digitar | aumente `INTERVALO_DIGITACAO` para `0.15` |
| Data sai embaralhada no campo | ligue `CAMPO_DATA_TEM_MASCARA = True` |
| Lista demora muito e o robo segue antes | aumente `TIMEOUTS["carregar_lista"]` |
| Robo clica antes da tela carregar | aumente `ESTABILIDADE_SEGUNDOS` para `4.0` |
| Nada e encontrado depois de um tempo | a resolucao/zoom da sessao remota mudou — refaca os recortes |

---

## Tres armadilhas do acesso remoto

**Resolucao.** Se uma sessao abrir com resolucao diferente da que voce usou
para recortar, nenhum PNG bate naquela janela. Abra todas as sessoes do mesmo
jeito, maximizadas (`MAXIMIZAR_JANELA = True`).

**Tela bloqueada.** `pyautogui` usa o mouse e o teclado fisicos. Se a maquina
bloquear a tela ou a sessao minimizar sozinha, o robo para de enxergar. Para
rodar agendado, a maquina precisa ficar destravada.

**Destino da exportacao.** Se a tela de exportar XML salva sempre no mesmo
caminho com o mesmo nome, o arquivo do MULT 14 pode sobrescrever o do MULT 05.
Confira onde o arquivo cai depois do primeiro teste com dois servidores — se
for pasta fixa, da para mover/renomear entre servidores.

---

## Arquivos

| Arquivo | O que e |
|---|---|
| [COMECE-AQUI.bat](COMECE-AQUI.bat) | assistente guiado da primeira configuracao |
| [rpa.bat](rpa.bat) | menu com todos os passos na ordem |
| [config.py](config.py) | tudo que voce ajusta: padrao das janelas, alvos, tempos |
| `config_local.py` | IDs e senhas deste PC (modelo em [config_local.exemplo.py](config_local.exemplo.py)); nunca vai para o GitHub |
| [agente.py](agente.py) | recebe os pedidos da aba Buscar XMLs e conta o andamento |
| [importar_site.py](importar_site.py) | importa o `.zip` no site, pela janela anonima do servidor |
| [servidores.py](servidores.py) | descobre e seleciona as janelas MULT |
| [master_control.py](master_control.py) | acha o servidor na lista do Master Control e conecta |
| [ui.py](ui.py) | cliques, digitacao, espera inteligente, foco de janela |
| [main.py](main.py) | as 8 etapas e o laco entre os servidores |
| [recortar.py](recortar.py) | seletor visual: arrasta o retangulo no print |
| [mapear.py](mapear.py) | ferramenta antiga, aponta o mouse ao vivo |
| `imagens/` | recortes de referencia dos botoes (compartilhados) |
| `logs/` | prints e log de cada execucao, por servidor |
