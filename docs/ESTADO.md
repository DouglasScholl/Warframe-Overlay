# Estado do projeto

Atualizado em 2026-11-12. Este arquivo acompanha o que está pronto e o que falta; atualize ao fim de cada tarefa.

## Pronto

| Parte | Onde | Observação |
| --- | --- | --- |
| Regras e decisões | `docs/REGRAS.md`, `AGENTS.md` | Fonte da verdade |
| Config | `config.py` | Regiões em fração, frequência de leitura, título da janela do jogo |
| Janela do overlay | `ui/` | Transparente, sem borda, no topo, click-through, 5 painéis, bandeja |
| Acompanhar a janela do jogo | `core/game_window.py`, `ui/tracker.py` | Só consultas de geometria, por polling |
| Captura de tela | `core/screen.py` | `mss`, por região, hash para detectar mudança |
| OCR | `core/ocr.py`, `tools/ocr_bench.py` | RapidOCR em thread própria, com tempos medidos |
| Ciclos do mundo e Baro | `core/worldstate.py` | warframestat.us, cache de 60 s, ligado aos painéis |
| Mapa atual pelo EE.log | `core/eelog.py`, `config.py` | Regex calibradas com log real (missão solo, missão em esquadrão, volta para a nave). **Ligado por padrão**; `eelog_mission_pattern=None` desliga |
| Tabela de drops | `core/drops.py` | JSON do WFCD, cache em disco validado por hash |
| Avaliador de riven | `core/riven_card.py`, `core/riven.py`, `core/riven_data.py`, `docs/RIVEN.md` | Lê o card da tela (4 cards reais testados), deduz rank e sinal, dá nota. Ligado. **Nota aproximada**: a disposição oficial não bate com o que a tela mostra |
| Preço no warframe.market | `core/market.py` | API v2: lista de itens em cache de 24 h, menor venda online, 3 req/s, cache de preço de 60 s |
| Fluxo de hover | `core/hover.py`, `ui/cursor.py` | Cursor lido pelo Qt, OCR ao redor dele quando o mouse para, nome mais próximo do cursor, preço no painel. Testado com recortes de prints reais; **nunca rodou com captura ao vivo** |
| Atalhos para Windows | `instalar.bat`, `iniciar.bat`, `iniciar_demo.bat` | Criam o `.venv` e abrem o overlay com duplo clique. **Nunca executados** (escritos em Linux) |
| Mapa e drops na tela | `ui/mission.py` | Escolha manual pela bandeja (plano B) funcionando |

## Falta implementar (MVP)

- [ ] Riven: descobrir qual disposição a tela usa para exibir os valores (ver `docs/RIVEN.md`); até lá a nota é aproximada
- [ ] Plano B por OCR do nome da missão: o texto fica no rodapé da tela de TAB e da tela de fim de missão, no formato `YUVARIUM (LUA) - OROKIN - CONJUNCTION SURVIVAL`, e o OCR o lê sem espaços. Ainda não implementado (o EE.log já cobre o caso)
- [ ] Preço de todas as recompensas de uma vez na tela de relíquias (hoje só a que está sob o cursor)

## Precisa do Douglas

- [ ] **Um print decisivo para o riven**: o riven do Nataruk (ou qualquer outro) **equipado na arma, na tela de upgrade do Arsenal**, para comparar com os valores que a tela de mods mostrou. Ver "Descoberta com rivens reais" em `docs/RIVEN.md`.
- [ ] **Testar no Windows** (conta de teste): `instalar.bat`, `iniciar_demo.bat` e depois `iniciar.bat` com o jogo aberto. Dizer se os painéis aparecem sobre o jogo, se os cliques atravessam e o que a janela preta mostra.
- [ ] Confirmar o **título exato da janela do jogo** (`game_window_title`, hoje `"Warframe"` por suposição). Se o overlay não aparecer com o jogo aberto, é o primeiro suspeito.
- [ ] Mais prints de riven, quando der: shotgun, pistola ou corpo a corpo, um com rank intermediário e um com maldição de facção.

## Amostras reais já recebidas (2026-11-12)

Nenhuma imagem ou log foi guardado no repositório. Os testes usam a saída do OCR (texto e posição) e linhas de log filtradas, sem nomes de jogadores nem IPs.

- 7 prints em 1440x900, jogo em inglês: fim de missão, TAB em missão, recompensas de relíquia, tela de mods com riven sob o mouse (2) e tela de reroll (2).
- 1 `EE.log` com duas missões solo (Mariana, Plains of Eidolon) e uma fenda em esquadrão (Yuvarium).

## O que os EE.log reais mostraram (2026-11-12)

O conteúdo do log não foi guardado no repositório, porque traz dados pessoais.

- **Formato da linha**: `<segundos desde o início> <categoria> [<nível>]: <mensagem>`, por exemplo `6.223 Game [Info]: ...`. Algumas linhas são continuação da anterior e vêm sem esse prefixo. O tempo é relativo ao início do jogo, não é hora do relógio.
- **Dados pessoais presentes**: usuário e nome do computador do Windows, nome da conta e do clã, IP local e IP público (linhas `public address`), caminho da pasta de perfil. Qualquer amostra que vá para testes precisa ser limpa antes.
- **Missão**: o script do esquadrão escreve `ThemedSquadOverlay.lua: Mission name: Mariana (Earth)` ao iniciar como anfitrião e `ThemedSquadOverlay.lua: Cached mission name=Mariana (Earth) (SolNode89)` ao escolher o nó. Ao entrar no esquadrão de outro jogador só aparece a segunda. O nome vem no formato "Nó (Planeta)", o mesmo da tabela de drops.
- **Volta para a nave**: `===[ Game successfully connected to: /Lotus/Levels/Proc/PlayerShip/... ]===`.
- **Nem toda missão tem tabela de drops**: Mariana (extermínio) e Plains of Eidolon (mundo aberto) não constam em `missionRewards.json`; Yuvarium (sobrevivência) consta.
- **Ambiente do Douglas**: borderless, DX11, monitor 1440x900, cliente Steam, jogo em inglês a partir do segundo log. O Windows usa vírgula como separador decimal, e o jogo segue isso mesmo em inglês (`+11,8%`).

## Nunca testado em ambiente real

Tudo abaixo só rodou em Linux sem tela, com dublês nos testes:

- Os arquivos `.bat`.
- Click-through, transparência e ícone da bandeja no Windows.
- `find_game_rect` (ctypes/Win32) e a conversão de DPI com escala diferente de 100% ou mais de um monitor.
- Captura com `mss`.
- O avaliador de riven e o preço por hover com captura ao vivo (só foram testados com recortes dos prints).
- Abertura do `EE.log` com compartilhamento total no Windows (`CreateFileW`); em Linux os testes usam o `open` comum.
- Janela de "Escolher missão…" (os testes usam um dublê no lugar do diálogo).
- OCR na fonte do jogo (só texto sintético até agora; nele "Zoom" já virou "Z00m").

## Pendências técnicas

- **Resolução**: a calibração será feita em 1440x900 (16:10). Em 16:9 a interface do jogo pode se posicionar diferente; 1920x1080 fica como não verificado.
- **Custo de CPU do OCR**: a região do riven (94% x 48% da tela) leva de 550 a 1200 ms por leitura em 4 vCPUs, então na prática lê cerca de uma vez por segundo, e roda o tempo todo com o jogo aberto. O recorte do hover leva de 200 a 300 ms. São duas threads de OCR independentes. Falta um jeito barato de saber se a tela atual é a de mods antes de gastar OCR.
- **Detecção de mudança por hash exato**: se o fundo do jogo se mexer atrás do texto, toda leitura conta como mudança. Avaliar com prints se precisa de comparação tolerante.
- **Overlay dentro da captura**: se um painel ficar sobre uma região lida, o OCR lê o próprio overlay. Resolver no posicionamento dos painéis.
- **Posição dos painéis**: empilhados no canto superior esquerdo, provisoriamente.
- **Overlay visível com o jogo em segundo plano**: hoje só some se o jogo fechar ou minimizar, não ao trocar de janela.
- **Baro**: o inventário não é lido (a amostra real veio com `inventory: []`, pois ele estava ausente). Precisa de uma resposta capturada com o Baro presente.
- **Ciclos**: a contagem regressiva só atualiza a cada 60 s, junto com a consulta à API.
- **EE.log**: a rotação só é percebida quando o arquivo novo fica menor que a posição já lida. A missão aparece já ao escolher o nó no mapa, antes de a missão começar, e só é limpa ao voltar para a nave (não em relays, dojo ou cidades).
- **Painel de drops**: mostra os 6 itens mais prováveis por rotação; pode ficar alto (3 rotações). Sem filtro por raridade.
- **Hover**: a área lida é 22% x 34% da janela ao redor do cursor, e vale o nome mais próximo dele, até 7% da largura e 15% da altura de distância. Medido em dois prints (grade de fim de missão e recompensas de relíquia); o inventário comum ainda não foi visto.
- **Hover e CPU**: o OCR roda a cada parada do mouse dentro do jogo, em qualquer tela. Avaliar um atalho ou detecção de tela (inventário/recompensa) para não gastar CPU em missão.
- **Market, itens com rank** (mods, arcanos): a API devolve o campo `rank` em cada oferta e o overlay mostra o menor preço entre todos os ranks, normalmente o do rank 0.
- **Market**: sem nova tentativa em erro (o erro fica 60 s em cache); só PC, sem filtro de plataforma/crossplay; não mostra quantidade nem média.
- **Distribuição**: ainda exige Python instalado. Próximo passo combinado: `.exe` com PyInstaller gerado pelo GitHub Actions em Windows (o CI também rodaria os testes no Windows pela primeira vez).
- **Config em arquivo**: hoje a config é só código (`DEFAULT_CONFIG`); não há `config.toml`.
- **`requirements.txt` sem versões fixadas.** Testado com PySide6 6.12, mss 10.2, rapidocr-onnxruntime 1.4.4, Python 3.12.
- **Riven**: as constantes da fórmula (multiplicadores e ±10%) vêm da wiki e não foram conferidas contra um riven real; ver "Suposições a validar" em `docs/RIVEN.md`. Kitguns e armas de companheiros não são avaliados (não constam em `/weapons` do WFCD).
- **API do WFCD instável**: em 2026-11-12 `api.warframestat.us` respondeu timeout e 502 em algumas chamadas. Os erros são tratados, mas não há nova tentativa antes do próximo ciclo.

## Ambiente de desenvolvimento na nuvem

- Ambiente "Warframe-Overlay": libera `api.warframestat.us`, `drops.warframestat.us` e `api.warframe.market`, e instala as dependências em `.venv` (script de setup ainda não comprovado em sessão nova).
