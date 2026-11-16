# Estado do projeto

Atualizado em 2026-11-14. Este arquivo acompanha o que está pronto e o que falta; atualize ao fim de cada tarefa.

## Pronto

| Parte | Onde | Observação |
| --- | --- | --- |
| Regras e decisões | `docs/REGRAS.md`, `AGENTS.md` | Fonte da verdade |
| Config | `config.py` | Regiões em fração, frequência de leitura, título da janela do jogo |
| Janela do overlay | `ui/` | Transparente, sem borda, no topo, click-through, 5 painéis, bandeja |
| Acompanhar a janela do jogo | `core/game_window.py`, `ui/tracker.py` | Só consultas de geometria, por polling |
| Captura de tela | `core/screen.py` | `mss`, por região, hash para detectar mudança |
| OCR | `core/ocr.py`, `tools/ocr_bench.py` | RapidOCR em **um núcleo**, detector limitado a 960 px, sem ampliar nem mexer no contraste |
| Leitor de tela único | `core/screens.py` | Uma thread. Lê o cabeçalho da tela 1 vez por segundo (~60 ms) e só faz OCR completo na tela de mods, na de recompensas de relíquia e no inventário |
| Ciclos do mundo e Baro | `core/worldstate.py` | warframestat.us, cache de 60 s, ligado aos painéis. Durante a visita, o painel do Baro lista só armas e mods primed (classificados pelo caminho `uniqueName`, conferido com o inventário real de 2026-11-14) |
| Consulta de compra | `core/trade.py`, `core/whisper.py`, `ui/trade.py` | Ctrl+Shift+M abre uma janela que recebe foco: busca o item, mostra até 5 vendedores online (a API devolve 5; filtro de rank 0 ou máximo para mods e arcanos) e copia o whisper. Usa o mesmo `MarketClient` da leitura de tela, então o limite de 3 req/s vale para os dois. Testado com a API real; **nunca testado no Windows** |
| Codex (guia de itens) | `core/codex.py`, `ui/codex.py` | Ctrl+Shift+I. Índice com ~6.400 nomes (cache de 7 dias); ficha por tipo: fabricável (receita e onde cai cada peça), mod/arcano, recurso, relíquia (recompensas e missões onde cai), missão (recursos e rotações) e inimigo. Links entre fichas, voltar, preço do market e botão da wiki. Testado com as APIs reais; **nunca testado no Windows** |
| Tela de recompensa pelo EE.log | `core/eelog.py`, `core/screens.py`, `config.py` | "Relic rewards initialized" abre, "Relic reward screen shut down" fecha: os preços aparecem sem esperar o OCR do cabeçalho e somem na hora. O cabeçalho continua como plano B. Regex configuráveis |
| Esconder painéis em combate | `core/eelog.py`, `ui/overlay.py`, `config.py` | "Idle -> combat" esconde as colunas de painéis; "Combat -> idle" mostra de novo após 3 s de calma (`combat_show_delay_ms`). As etiquetas das recompensas não somem. `hide_in_combat=False` desliga |
| Buffs ativos (só cadastrados) | `core/buffs.py`, `ui/buff_editor.py`, `ui/panels.py` | Em missão, 1 leitura por segundo da fileira de buffs (alto, à direita). Mostra só buffs cadastrados em "Buffs…" cujo nome o jogo escreveu na tela (casado com tolerância a erros do OCR) e acompanha o ícone enquanto ele estiver na fileira. A lista vale a missão inteira: ordem fixa, novos embaixo, o que acaba fica cinza no lugar e volta a acender quando o nome reaparece. Formato NOME · STACKS · ATRIBUTO · DURAÇÃO, à esquerda abaixo do objetivo; não some em combate. Testado com prints reais (Wellspring, Galvanized Chamber); **não testado em jogo** |
| Configurações | `core/settings.py`, `ui/settings.py`, `ui/tray.py` | Menu da bandeja → "Configurações…": liga/desliga cada painel na hora, comportamento em missão e atalhos (valem ao reabrir). Salvo em `%LOCALAPPDATA%\wf-overlay\settings.json` |
| Executável e instalador | `packaging/`, `tools/make_icon.py`, `.github/workflows/build.yml` | PyInstaller (pasta) + Inno Setup, sem Python e sem administrador. O GitHub Actions roda os testes no Windows, gera o .exe, faz o autoteste (`--selftest`) e, em tags `v*`, publica o Release. Ícone "WF" gerado em código. Log em `overlay.log`. Build testado no Linux (selftest ok); **no Windows só pelo CI** |
| Atalho para mostrar/ocultar | `core/hotkey.py`, `ui/hotkey.py`, `config.py` | `RegisterHotKey` do Windows (não é hook), padrão Ctrl+Shift+O. **Nunca testado no Windows** |
| Mapa atual pelo EE.log | `core/eelog.py`, `config.py` | Regex calibradas com log real. **Funcionou ao vivo no Windows** (Yuvarium detectado) |
| Recursos do mapa | `core/resources.py`, `ui/mission.py` | Recursos do planeta e do nó, tirados da descrição pública dos itens (WFCD). Substituiu a lista de recompensas por rotação |
| Tabela de drops | `core/drops.py` | Só alimenta a lista da escolha manual de missão |
| Avaliador de riven | `core/riven_card.py`, `core/riven.py`, `core/riven_data.py`, `docs/RIVEN.md` | Lê um ou dois cards, dá nota e, na tela de reroll, compara os dois e aponta o melhor roll |
| Preço das recompensas de relíquia | `core/screens.py`, `ui/rewards.py` | Preço do market e ducats desenhados embaixo de cada recompensa, enquanto a tela estiver aberta |
| Preço no warframe.market | `core/market.py` | API v2: lista de itens (com ducats) em cache de 24 h, menor venda online, 3 req/s, cache de preço de 60 s |
| Preço por hover | `core/hover.py`, `ui/cursor.py` | Só em telas de inventário. **Nunca visto funcionando nessa tela** |
| Atalhos para Windows | `instalar.bat`, `iniciar.bat`, `iniciar_demo.bat` | **Funcionaram** |
| Janela do overlay | `ui/overlay.py` | **Funcionou ao vivo** sobre o jogo. Fica fora das capturas de tela (`hide_from_capture`) |

## Falta implementar

- [ ] Plano B por OCR do nome da missão (o EE.log já cobre o caso)
- [ ] Preço por hover no inventário comum: falta um print dessa tela para conferir cabeçalho e posição dos nomes

## Precisa do Douglas

- [ ] **Testar a versão nova** (conta de teste) e dizer: os travamentos sumiram? A comparação de rivens aparece na tela de reroll? Os preços ficam embaixo de cada recompensa de relíquia?
- [ ] Se o riven der erro, copiar da janela preta a linha que começa com `riven:` (ela traz o que o OCR leu).
- [ ] Um print do **inventário comum** com o mouse sobre um item, para o preço por hover.
- [ ] Mais prints de riven, quando der: shotgun, pistola ou corpo a corpo, um com rank intermediário, um com 2 bônus + 1 maldição, um com 3 bônus sem maldição e um com maldição de facção.
- [ ] Testar o atalho **Ctrl+Shift+O** com o jogo em foco e conferir se o jogo não usava essa combinação.
- [ ] Testar a consulta de compra (Ctrl+Shift+M) com o jogo aberto: a janela pega o foco? Depois do Esc, o jogo volta a receber o teclado?
- [ ] Copiar um whisper pelo **site** do warframe.market e colar aqui, para conferir o formato. O do overlay foi escrito de memória e fica em `whisper_template` no `config.py`.
- [ ] Criar a primeira versão: tag `v0.1.0` no GitHub (ou pedir para eu criar), baixar o instalador do Release e testar.
- [ ] Testar em missão: os painéis somem no tiroteio e voltam 3 s depois? Os preços da relíquia aparecem logo que a tela abre?
- [ ] Cadastrar em "Buffs…" os buffs que quer ver (nome como o jogo escreve) e testar numa missão: o buff aparece quando o nome surge na tela e some quando acaba?
- [ ] **Buffs** (v0.1.2): conferir se os números de todos os buffs aparecem e se os nomes vão sendo aprendidos quando um buff surge sozinho. Na v0.1.0 o painel mostrou o nome por um segundo e depois ficou só um "?". Com buffs ativos em missão, usar "Salvar diagnóstico do HUD" no menu da bandeja (2 ou 3 vezes, com buffs diferentes) e mandar as pastas de `%LOCALAPPDATA%\wf-overlay\buffs\diagnostico`. Elas têm só a faixa do HUD dos buffs, sem os nicks do squad.
- [ ] Testar os buffs em missão: o painel aparece? Os nomes vão sendo aprendidos? Depois de jogar, mandar a pasta `%LOCALAPPDATA%\wf-overlay\buffs\samples` (só recortes do HUD dos buffs) e 2 ou 3 prints em PNG (como arquivo) com buffs ativos, para calibrar as regiões.
- [ ] Testar o codex (Ctrl+Shift+I) e conferir se o jogo não usa essa combinação.
- [ ] Dizer o que achou do visual novo (ícones, cores, janela do market) quando abrir no jogo.
- [ ] Lembrete: com `hide_from_capture` ligado, prints e gravações **não mostram o overlay**. Para mandar um print com o overlay, mudar para `False` em `config.py`.

## Amostras reais já recebidas (2026-11-12)

Nenhuma imagem ou log foi guardado no repositório. Os testes usam a saída do OCR (texto e posição) e linhas de log filtradas, sem nomes de jogadores nem IPs.

- 9 prints em 1440x900, jogo em inglês: fim de missão, TAB em missão, recompensas de relíquia (2), tela de mods com riven sob o mouse (2) e tela de reroll (3). Os dois últimos já com o overlay rodando ao vivo.
- 1 `EE.log` com duas missões solo (Mariana, Plains of Eidolon) e uma fenda em esquadrão (Yuvarium).

## O que os EE.log reais mostraram (2026-11-12)

O conteúdo do log não foi guardado no repositório, porque traz dados pessoais.

- **Formato da linha**: `<segundos desde o início> <categoria> [<nível>]: <mensagem>`, por exemplo `6.223 Game [Info]: ...`. Algumas linhas são continuação da anterior e vêm sem esse prefixo. O tempo é relativo ao início do jogo, não é hora do relógio.
- **Dados pessoais presentes**: usuário e nome do computador do Windows, nome da conta e do clã, IP local e IP público (linhas `public address`), caminho da pasta de perfil. Qualquer amostra que vá para testes precisa ser limpa antes.
- **Missão**: o script do esquadrão escreve `ThemedSquadOverlay.lua: Mission name: Mariana (Earth)` ao iniciar como anfitrião e `ThemedSquadOverlay.lua: Cached mission name=Mariana (Earth) (SolNode89)` ao escolher o nó. Ao entrar no esquadrão de outro jogador só aparece a segunda. O nome vem no formato "Nó (Planeta)", o mesmo da tabela de drops.
- **Volta para a nave**: `===[ Game successfully connected to: /Lotus/Levels/Proc/PlayerShip/... ]===`.
- **Nem toda missão tem tabela de drops**: Mariana (extermínio) e Plains of Eidolon (mundo aberto) não constam em `missionRewards.json`; Yuvarium (sobrevivência) consta.
- **Ambiente do Douglas**: borderless, DX11, monitor 1440x900, cliente Steam, jogo em inglês a partir do segundo log. O Windows usa vírgula como separador decimal, e o jogo segue isso mesmo em inglês (`+11,8%`).

## O que o EE.log longo mostrou (2026-11-15, sessão de 11 h)

O arquivo não foi guardado no repositório. Achados:

- **Buffs não aparecem no log.** Só a invisibilidade (`ABLIB: ApplyInvis` / `RemoveInvis`) e um arcano (`CritOnHit Reset`). Um card de buffs teria que ler a tela.
- **Tela de recompensa de relíquia**: `VoidProjections: OpenVoidProjectionRewardScreen` (abre, com 5 s de espera), `ProjectionRewardChoice.lua: Relic rewards initialized` (recompensas na tela) e `Relic reward screen shut down` (fecha). Depois vem uma segunda tela curta (~5 s) com o mesmo par de linhas. O log também traz cada recompensa sorteada (`VoidProjections: <id> gets reward /Lotus/StoreItems/...`), mas com o id da conta de cada jogador.
- **Combate**: `PlayerScript.lua: Idle -> combat` e `Combat -> idle`, em todo tipo de missão; trechos curtos, a maioria com menos de 15 s. Algumas linhas começam com "!".
- **Fim de missão**: `EndOfMatch.lua: Mission Succeeded`, `GetMissionCompleteCreditBonus: N`, `Mission progress XP: N`. Serve para um resumo da sessão no futuro.
- **Equipamento**: ao entrar na missão, `Server::LoadClient: Context objects` lista warframe, armas, mods e arcanos equipados.
- **Squad**: nicks de outros jogadores aparecem em várias linhas; não usar.

## Primeiro teste ao vivo no Windows (2026-11-12)

Funcionou: janela sobre o jogo, click-through, `.bat`, EE.log, ciclos, Baro e preço por hover. Problemas relatados e o que foi feito:

| Problema | Causa | Correção |
| --- | --- | --- |
| Lentidão e microtravamentos no jogo | Dois OCRs rodando o tempo todo, cada um usando todos os núcleos | Um leitor só, OCR em um núcleo, processo em prioridade abaixo do normal, e OCR completo apenas nas telas que interessam |
| Riven dando "stat desconhecido" quase sempre | Com o cursor sobre o card, o resto de linha "Bows)" era lido como a arma "Bo" | Nomes curtos de arma só valem como palavra inteira; título procurado mais acima; nome de stat aceito mesmo com texto colado depois |
| Riven sem comparação entre as duas opções | Só o card em destaque era lido; o apagado ficava ilegível por causa do ajuste de contraste | Sem ajuste de contraste os dois são lidos; o painel mostra os dois e o melhor roll |
| Mapa mostrando relíquias | O painel listava as recompensas por rotação | Passou a listar os recursos do planeta e do nó |
| Preço da relíquia piscando, pequeno e no canto | Dependia do cursor parado e de um painel fixo | Preço e ducats embaixo de cada recompensa, fixos enquanto a tela estiver aberta |

## Nunca testado em ambiente real

- A versão nova inteira: leitor único, comparação de rivens, etiquetas de preço, exclusão do overlay das capturas. Tudo foi testado só com recortes dos prints.
- `find_game_rect` com escala de DPI diferente de 100% ou mais de um monitor.
- OCR em resoluções diferentes de 1440x900.

## Propostas em avaliação

- **Card de buffs** (proposto em 2026-11-15; primeira versão feita com aprendizado automático, ver "Pronto"). O EE.log não traz buffs, então só pela tela. Print real em 1440x900 (missão em squad, Mesa Prime): os buffs ficam numa fileira de ícones no alto à direita, à esquerda da vida e do escudo (cerca de x 0,69–0,88 e y 0,04–0,09 da janela). Embaixo de cada ícone vem um número, que pode ser duração ("5,2", "25,8"), valor ("14%", "x3") ou acúmulos ("3"); alguns têm um selo em cima ("x2", "120%"). Quando um buff é ganho, o nome aparece escrito por alguns segundos logo abaixo ("Molt Augmented"). Caminho provável: OCR dos números e do nome passageiro, e reconhecimento do ícone por comparação com recortes salvos. Falta: mais prints com buffs conhecidos (para montar os recortes) e uma fonte do efeito de cada buff (habilidades não têm dado público organizado). O card ficaria à esquerda, abaixo do objetivo da missão, que termina por volta de 0,39 da altura nesse print.
- **Anunciar venda no warframe.market** (proposto em 2026-11-14). Exige login na conta do market e enviar ordens em nome do jogador, o que conflita com as regras 5 e 6. Não implementado. O Douglas escolheu a alternativa só de consulta (consulta de compra, pronta).

## Pendências técnicas

- **Taxa de troca**: vem do campo `tradingTax` da ficha do item no warframe.market (uma requisição a mais por item, guardada em memória). Para mods e arcanos o valor muda com o rank no jogo, e não está claro qual rank o market informa; conferir no jogo.
- **Consulta de compra**: só vendedores (comprar). Vendedores "no site" estão online no market mas fora do jogo, e o whisper pode não chegar. O formato do whisper não foi conferido com o site (o proxy da nuvem bloqueia warframe.market).
- **Codex**: só o que está nos dados do WFCD. Sem dicas de build ou estratégia (isso só na wiki, que não é consultada). Relíquias "vaulted" são deduzidas pela ausência na tabela de missões. Drops de peças mostram as 4 maiores chances; listas, as 8 maiores. Alguns textos genéricos do jogo aparecem como estão ("A prime weapon-crafting component.").
- **Painel de buffs em colunas (2026-11-16)**: depois de algumas horas de jogo funcionando bem, o painel passou a ser uma grade alinhada: NOME | STACKS | BÔNUS | ATRIBUTO | DURAÇÃO (nome embaixo de nome, tempo embaixo de tempo). Stacks, bônus e duração alinhados à direita; colunas vazias em todas as linhas somem. `Panel.set_grid` (ui/panels.py) e `grid_html` (ui/style.py) servem para outros painéis também.
- **Atributos das habilidades (2026-11-15)**: o catálogo agora tira o atributo das palavras da descrição do WFCD quando não há "+N% Atributo" (ex.: Warcry → "Armor, Attack Speed"; Roar → "Damage"; Eclipse → "Damage Reduction, Weapon Damage"). Dano sozinho não conta (toda habilidade de ataque "deals damage"), e o que é tirado dos inimigos ("strips their armor") é ignorado. Com isso, 385 dos 647 nomes têm atributo. O valor das habilidades depende da força do warframe e não vem no WFCD, então o bônus por stack fica vazio. Campos vazios do cadastro do jogador são preenchidos pelo catálogo ao carregar e pelo botão "Completar com o catálogo"; o que o jogador escreveu não muda. É heurística: pode errar em descrições ambíguas.
- **Reconhecimento do ícone pelo WFCD (2026-11-15)**: o ícone do HUD de arcanos e habilidades é o mesmo desenho da imagem do item no warframe-items (WFCD). `core/buff_icons.py` reduz cada imagem a uma impressão de 24x24 (brilho x transparência; no HUD, só o ciano). `tools/build_buff_catalog.py` gera `core/data/buff_icons.npz` com 457 ícones, que vão no executável (sem rede no jogo). O catálogo passou a incluir todos os arcanos (647 nomes), porque todo arcano ativo aparece no HUD. Medido nos prints reais 21 a 24 (1440x900): o ícone de cada buff conhecido ficou com 0,79 a 0,97 de semelhança, e o 2º ícone da fileira até 0,70; Roar 0,79 contra 0,57. Revelou o erro anterior: o "223" é o Arcane Battery e o Molt Augmented é o "x22"/"x38" (o nome tinha sido preso ao ícone errado). Uso: (1) o buff conhecido fica no ícone mais parecido com a sua imagem (>= 0,65 e folga >= 0,05 para o 2º), o que vence a posição e reacende o cinza; (2) o nome lido vai para o ícone com o desenho dele, e não para um ícone que é claramente de outro buff; (3) ícone sem dono entra sozinho só com >= 0,85 e folga >= 0,12 no banco (os falsos nos prints chegaram a 0,83 / 0,11). Nos 4 prints, entraram sozinhos só Arcane Battery e Molt Augmented, sem falsos. Limites: mods (Galvanized etc.) e focus (Wellspring) não têm o desenho do HUD no WFCD, então dependem do nome. O diagnóstico do HUD agora grava os 3 ícones mais parecidos de cada posição (`icon_guesses`), para calibrar. **Não testado em jogo.**
- **Buffs inconsistentes, solução de base (relatado em 2026-11-15, print 24)**: o Roar, que só tem tempo, aparecia ora com tempo, ora com stacks, virava debuff e ficava cinza. Causas: (1) o OCR às vezes come a vírgula ("19,3" vira "193"), que era lido como stacks; (2) a cor vermelha do cenário fazia o ícone passar por debuff; (3) uma falha de leitura do ícone contava como buff acabado. Agora: cada buff aprende o tipo do número (tempo ou stacks) pelas leituras, e uma leitura do outro tipo é tratada como erro do OCR ("193" num buff de tempo vira 19,3). O tempo mostrado sai de um relógio próprio (lido uma vez, conta sozinho). Uma leitura bem menor que o previsto só vale se repetir; uma maior vale na hora (recast). Enquanto o relógio diz que ainda há tempo, o buff não acaba, mesmo sem achar o ícone; quando o tempo zera e o ícone sumiu, fica cinza na hora. Debuff só pelo cadastro: a cor do ícone foi abandonada. **Não testado em jogo.**
- **Total errado e linha piscando (relatado em 2026-11-15)**: o painel chegou a mostrar 1600% de Multishot para o Galvanized Chamber (teto real: 5 stacks x 30%). As linhas também alternavam entre "com stacks", "só o nome" e "stacks + efeito". Causas: (1) número de outro ícone tomado como stacks; (2) sem stacks lidos, o total era calculado com 1 stack; (3) quando o OCR perdia o número numa leitura, a linha perdia stacks e duração na hora. Agora: o catálogo traz o teto de stacks ("Stacks up to 5x"; 39 buffs têm teto), e cadastros antigos ganham o teto pelo catálogo ao carregar. Leitura acima do teto é descartada. Sem stacks lidos, o total não aparece. O número e o selo lidos por último ficam por até 3 leituras sem leitura nova. **Não testado em jogo.**
- **Buffs perdidos depois que o nome some (v0.1.9, relatado em 2026-11-15)**: no print 23 havia 5 ícones na fileira e 4 dos 5 buffs do painel estavam cinza. O rastreio comparava cada buff só com os ícones até 50 px e, depois de 3 falhas, só voltava pelo nome. Além disso, ícones sem cadastro não eram acompanhados, então a contagem não ajudava. Agora o leitor guarda o modelo da fileira inteira (todos os ícones, com dono ou não) e casa a leitura anterior com a nova como um diff, mantendo a ordem: a fileira do jogo não troca a ordem dos ícones, só abre ou fecha espaço. Com o mesmo número de ícones, todos casam em ordem, mesmo com o desenho mudando; com número diferente, o ícone que entrou ou saiu é escolhido pela semelhança e pela posição. Um buff que falha numa leitura continua no modelo por até 4 leituras. Buff cinza volta a acender sem nome se aparecer um ícone novo com semelhança >= 0,6. **Não testado em jogo.**
- **Catálogo de buffs do WFCD** (2026-11-15): `core/buff_catalog.py` tira das descrições do warframe-items (Mods, Arcanes, Warframes) os itens com efeito temporário ("for 20s", "Stacks up to") e, quando dá, o atributo e o bônus por stack ("+30% Multishot ... Stacks up to 5x" vira Multishot, 30% por stack). São 561 nomes, 153 com atributo; as habilidades entram sem atributo. O arquivo `core/data/buff_catalog.json` vai junto no executável (sem rede durante o jogo) e é gerado de novo com `python -m tools.build_buff_catalog`. Botão "Completar com o catálogo" na janela Buffs… junta ao cadastro sem mexer no que o jogador escreveu. A wiki não foi usada: está fora das fontes permitidas e bloqueada no ambiente de desenvolvimento. Efeito colateral: com o catálogo, nome cortado como "Galvanize" fica ambíguo (Chamber/Aptitude/...) e não aparece até ser lido inteiro. Debuff não vem do WFCD (fica "automático", pela cor do ícone).
- **Buffs instáveis (v0.1.8, relatado em 2026-11-15)**: na v0.1.7 o card sumia e voltava e os buffs trocavam de lugar. Causas: (1) quando outro buff entrava ou saía, o ícone andava ~40 px e, com a assinatura abaixo de 0,55, o buff era removido e depois voltava no fim da lista; (2) abrir um menu ou dar alt-tab zerava a lista; (3) a linha quebrava em duas no painel estreito. Agora: o ícone é seguido até 50 px (perto = mesmo lugar, longe = assinatura >= 0,45); só depois de 3 leituras seguidas sem o ícone o buff conta como acabado e fica cinza no mesmo lugar; o nome lido de novo reacende a mesma linha; com EE.log, só missão nova ou volta à nave zeram a lista; uma linha por buff, sem quebra. Número inteiro embaixo do ícone ("223") vira stacks (x223). **Não testado em jogo.**
- **Buffs só por nome cadastrado (v0.1.7)**: na v0.1.6 os nomes ainda saíam errados (palpites pelo ícone). Mudança decidida pelo Douglas: o painel só mostra buffs cujo nome foi lido na tela e casa com o cadastro da janela "Buffs…" (`efeitos.json`), tolerando erros do OCR (igual sem espaços, começo do nome, ou semelhança >= 0,75; ambíguo = nada). O nome fica centrado embaixo do ícone do buff que entrou: o buff é preso a esse ícone e acompanhado pela posição/assinatura enquanto ele estiver na fileira; quando o ícone some, o buff sai. Formato NOME · STACKS · ATRIBUTO · DURAÇÃO. Sem memória de ícones entre missões, sem "?". Faixa do nome aumentada para y 84-124 (o nome aparece entre 85 e 112). Nos prints reais: "Wellspring" (print 12) e "Galvanize" lido de "Galvanized Chamber" (print 18) foram presos aos ícones certos. Removidos: biblioteca de ícones aprendidos e importação de ícones da wiki.
- **Buffs repetidos e "?" (v0.1.5, relatado em 2026-11-15)**: o mesmo ícone, visto em dois prints, ficava com 0,12 a 0,25 de semelhança, porque a janela fixa ao redor do número cortava ícones largos e a faixa (48% da altura) cortava a parte de baixo. Agora: extensão real do desenho (`icon_extent`) e faixa até 58%. Nos dois prints reais, o mesmo ícone ficou entre 0,62 e 0,95 e ícones diferentes até 0,35; limite em 0,55. Aprendendo no print 12 e lendo o 18, os 4 ícones em comum foram reconhecidos e nenhum errado. Nomes com grafia diferente ("InnerMight", "Inner Might") viram um só e "MoltAugmented" ganha espaço. Aprendidos agora em `library-v2.json` (os antigos não combinam). Fora de missão (EE.log) o painel some e a fileira não é lida; com o EE.log ativo, o overlay começa "fora de missão". Coluna "Por stack" no editor: o total (ex.: 2% x3 = +6%) aparece em dourado antes do atributo.
- **Editor de buffs e ícones da wiki** (2026-11-15): menu da bandeja "Buffs…" edita `efeitos.json` (atributo e buff/debuff por nome; formato antigo de texto continua aceito) e os nomes aprendidos (renomear, apagar); salvar recarrega o leitor na hora. "Importar ícones da wiki…" lê a página salva "Buff & Debuff/Icons" (tabela com ~50 ícones genéricos por atributo e o tipo) e as imagens da pasta `_files` ao lado, e guarda só assinaturas em `buffs/atlas.json`. Comparação ícone da wiki x HUD **não verificada** com imagens reais (limite 0,70); falta testar com a pasta `_files` do jogador. Muitos arcanos dividem o mesmo ícone: o atlas diz o atributo, não qual arcano.
- **Buffs, lista que crescia** (v0.1.3, relatado em 2026-11-15): com um buff só, a lista chegou a 17 "?". A assinatura binária do ícone oscilava com o cenário e cada leitura virava um buff novo. Agora a assinatura é contínua (intensidade do azul, 12x12), um buff na mesma posição da leitura anterior é o mesmo, "?" que some sai da lista e há teto de 14 itens. Tabelas de ícones aprendidas nas versões anteriores são descartadas (assinatura mudou).
- **Buffs, lista da missão**: cada buff fica no lugar e os novos entram embaixo; o que acaba fica cinza e volta a acender se reaparecer (reconhecido pelo nome ou pela assinatura do ícone). A lista zera quando o EE.log muda de missão. Verde = buff, vermelho = debuff (pela cor vermelha do ícone, **não verificado**: nenhum print com debuff). Número com uma casa decimal é mostrado como tempo ("24,5s"); "%" e "x" como intensidade. O atributo que cada buff aumenta só aparece se o jogador escrever em `efeitos.json` (não há fonte pública desse dado).
- **Buffs**: calibrado com um print real em 1440x900 (2026-11-15, 7 buffs). A posição de cada buff vem dos números embaixo dos ícones (o OCR junta vários numa linha, como "27,012,318,336%", que é separada pela regra de uma casa decimal); a cor do ícone só completa os que não têm número. O nome é lido pela melhor linha do OCR ("Wellspring", 99%). A região vai até 0,893 da largura, antes do placar. O diagnóstico espera 5 s antes de capturar (na v0.1.1 ele pegava a janela que estivesse na frente). Outras resoluções não verificadas. Só aprende quando o nome aparece escrito e há um único ícone novo; buffs que não mostram nome nunca são aprendidos. O efeito de cada buff ainda não aparece (arcanos poderiam vir do WFCD). O número embaixo do ícone é mostrado como o jogo escreve (pode ser tempo, valor ou acúmulos). Custo: mais uma leitura de OCR por segundo em missão, quando há buffs.
- **Atalho global**: enquanto o overlay roda, a combinação deixa de chegar ao jogo. Se outro programa já tiver registrado a mesma, o atalho fica desligado (aviso no console) e a bandeja continua funcionando.
- **Baro**: o nome de alguns itens vem cru da API (ex.: "Weapon Recoil Reduction Mod Expert" para um primed de shotgun) e é mostrado assim.

- **Custo de CPU**: fora das telas de interesse, cerca de 60 a 80 ms por segundo em um núcleo (leitura do cabeçalho). Na tela de mods, uma leitura de ~1 s a cada 2 s. Na de recompensas, 100 a 300 ms por segundo, mais as consultas de preço na primeira vez. Medido em 4 vCPUs na nuvem; falta medir o efeito no FPS real.
- **Reconhecimento da tela pelo cabeçalho**: se outro programa cobrir o canto superior esquerdo, o overlay não reconhece a tela e não lê nada. Os próprios painéis começam abaixo do cabeçalho e, com `hide_from_capture`, nem aparecem na captura.
- **Prints com o overlay**: a opção "Esconder o overlay de prints e gravações" agora muda na hora. Prints do próprio jogo (F6) e da Steam (F12) nunca mostram overlays; para sair com ele, usar Win+Shift+S ou Win+PrtSc.
- **Exclusão das capturas** (`SetWindowDisplayAffinity`) exige Windows 10 versão 2004 ou mais novo. Em versão mais antiga a chamada falha em silêncio e os painéis podem ser lidos pelo OCR.
- **Comparação de rivens**: decide pela utilidade dos stats (tabela em `core/riven_value.py`, explicada em `docs/RIVEN.md`) e desempata pela sorte do roll. A tabela é uma regra geral; não sabe se a arma é de crítico ou de status.
- **Riven com stat travado (LOCK TRAIT)**: o cadeado na frente da linha é lido como "0" e o nome do stat quebra em duas linhas. Tratado a partir do texto do console do Douglas (2026-11-13); as posições no teste são reconstruídas, falta um print dessa tela.
- **Pisca-pisca na tela de reroll** (relatado em 2026-11-15): o cabeçalho escurecido fazia o OCR errar uma leitura e o painel sumia. Agora sair de uma tela de interesse exige duas leituras seguidas de outra tela. Nomes curtos corrompidos ("Zod" por "Zoom") também são reconhecidos quando só existe um stat parecido.
- **Leituras ruins do OCR** (um dígito trocado de vez em quando) não substituem mais um resultado bom que já está no painel.
- **Rank de riven**: quando o custo do mod não é lido, é deduzido pelos valores (8, depois 0, depois os demais).
- **Recursos do mapa**: vêm do texto "Location:" da descrição de cada recurso. Recursos de mundo aberto, de Railjack e os que dependem de inimigo específico não entram. Em Lua aparece "Copernics", que parece erro do dado de origem.
- **Etiquetas de preço**: posição vertical fixa em 50% da altura, calibrada em 1440x900 com 1 e 4 recompensas.
- **Market, itens com rank** (mods, arcanos): o preço é o menor entre todos os ranks.
- **Market**: sem nova tentativa em erro (o erro fica 60 s em cache); só PC.
- **EE.log**: a rotação só é percebida quando o arquivo novo fica menor que a posição já lida. A missão aparece já ao escolher o nó e só é limpa ao voltar para a nave.
- **Posição dos painéis**: riven e preço à esquerda, a partir de 10% da altura (só aparecem em menus); recursos, ciclos e Baro à direita, a partir de 30% da altura (abaixo do minimapa). Valores fixos em `ui/overlay.py`; ainda não configuráveis e não vistos ao vivo em missão.
- **Visual**: ícones desenhados em código (`ui/style.py`: platina, ducat, riven, recursos, ciclos, Baro, status online), sem arquivos nem downloads. Texto com cores por papel (nota verde/amarela/vermelha, preço em azul-platina, nomes em branco, detalhes apagados) e quebra de linha só entre itens, nunca no meio de um nome. A fonte condensada depende do que estiver instalado no Windows. **Não visto no Windows**: só em renderizações na nuvem.
- **Overlay visível com o jogo em segundo plano**: só some se o jogo fechar ou minimizar.
- **Ciclos**: a contagem regressiva só atualiza a cada 60 s.
- **Config em arquivo**: só as preferências da tela de configurações vão para `settings.json`; regiões, regex e o resto continuam em `config.py`.
- **Distribuição**: instalador e zip pelo GitHub Actions. O pacote é grande (o OpenCV, exigido pelo OCR, sozinho tem perto de 100 MB). Sem assinatura digital: o Windows SmartScreen pode avisar "editor desconhecido" na primeira vez.
- **Versões**: `rapidocr-onnxruntime` fixado em 1.4.4, que exige Python 3.12 (no 3.13 o pip instalava a 1.2.3 e o OCR quebrava; aconteceu no PC do Douglas em 2026-11-12). O `instalar.bat` agora exige o 3.12 e refaz um `.venv` criado com outra versão. As demais dependências seguem sem versão fixa; testado com PySide6 6.12, mss 10.2, onnxruntime 1.31.
- **Código sem uso**: `OcrWorker` (em `core/ocr.py`) e `RivenTrigger` (em `core/riven.py`) foram substituídos pelo leitor único e podem ser removidos.

## Ambiente de desenvolvimento na nuvem

- Ambiente "Warframe-Overlay": libera `api.warframestat.us`, `drops.warframestat.us` e `api.warframe.market`, e instala as dependências em `.venv` (script de setup ainda não comprovado em sessão nova).
