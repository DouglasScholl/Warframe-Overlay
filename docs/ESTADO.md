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
| Tail do EE.log | `core/eelog.py` | Somente leitura, sem lock, começa do fim; trata ausente, vazio e rotacionado. **Desligado** até a regex ser calibrada |
| Tabela de drops | `core/drops.py` | JSON do WFCD, cache em disco validado por hash |
| Avaliador de riven (cálculo) | `core/riven.py`, `core/riven_data.py`, `docs/RIVEN.md` | Ranges e nota a partir de dados do WFCD; gatilho sem repetição. **Não ligado**: falta ler o card |
| Preço no warframe.market | `core/market.py` | API v2: lista de itens em cache de 24 h, menor venda online, 3 req/s, cache de preço de 60 s |
| Fluxo de hover | `core/hover.py`, `ui/cursor.py` | Cursor lido pelo Qt, OCR ao redor dele quando o mouse para, preço no painel. **Nunca rodou com tela real** |
| Atalhos para Windows | `instalar.bat`, `iniciar.bat`, `iniciar_demo.bat` | Criam o `.venv` e abrem o overlay com duplo clique. **Nunca executados** (escritos em Linux) |
| Mapa e drops na tela | `ui/mission.py` | Escolha manual pela bandeja (plano B) funcionando |

## Falta implementar (MVP)

- [ ] Riven: detectar o card e extrair arma, stats e rank do OCR (precisa de prints); depois ligar `OcrWorker` → `RivenTrigger` → painel
- [ ] Hover: calibrar `hover_box` e validar o casamento de nomes com prints reais
- [ ] Mapa atual automático: calibrar `eelog_mission_pattern` (hoje `None`) com um trecho real do log
- [ ] Plano B por OCR do nome da missão (precisa de print para saber onde o nome aparece)

## Precisa do Douglas

- [ ] **Trocar o idioma do jogo para inglês** (o log de 2026-11-12 mostra `-language:pt`). Decidido manter o projeto em inglês.
- [ ] **Prints reais em 1440x900, jogo em inglês, PNG, tela inteira**:
  - **card de riven**, de preferência 3 ou 4 diferentes: um com maldição, um sem, um de rank menor que 8 e um com "Damage to (facção)". Servem para calibrar a região, escrever a regex e **validar a fórmula** (os valores reais têm de cair nos ranges calculados);
  - item sob o cursor na tela de recompensa de relíquia e no inventário.
- [ ] **`EE.log` de uma sessão com missões**: o log recebido em 2026-11-12 cobre só o login e a nave (cerca de 6 minutos, sem entrar em missão), então a regex continua sem calibrar. Precisa de um log com duas missões diferentes e a volta para a nave, com o jogo já em inglês. Antes de enviar, apagar as linhas com dados pessoais (ver abaixo).
- [ ] **Print da tela onde aparece o nome da missão**, para o plano B por OCR.
- [ ] **Testar no Windows** (conta de teste): `python main.py --demo` e `python main.py` com o jogo aberto.
- [ ] Confirmar o **título exato da janela do jogo** (`game_window_title`, hoje `"Warframe"` por suposição).

## O que o primeiro EE.log real mostrou (2026-11-12)

O conteúdo do log não foi guardado no repositório, porque traz dados pessoais.

- **Formato da linha**: `<segundos desde o início> <categoria> [<nível>]: <mensagem>`, por exemplo `6.223 Game [Info]: ...`. Algumas linhas são continuação da anterior e vêm sem esse prefixo. O tempo é relativo ao início do jogo, não é hora do relógio.
- **Dados pessoais presentes**: usuário e nome do computador do Windows, nome da conta e do clã, IP local e IP público (linhas `public address`), caminho da pasta de perfil. Qualquer amostra que vá para testes precisa ser limpa antes.
- **Carregamento de nível**: aparecem linhas como `Game [Info]: ServerFramework:OpenLevel - <caminho do nível>` e `Sys [Info]: ===[ Game successfully connected to: <caminho do nível> ]===`. Só foram vistas para a nave; falta ver como ficam em uma missão.
- **Nós identificados por ID**: uma linha de script mostra um nó como `ClanNode21 (<planeta> - <nó>)`, com o nome traduzido para o idioma do jogo. Se as missões aparecerem com esse ID, vale mais casar pelo ID do que pelo nome (independe de idioma), o que pede uma tabela pública de ID para nó.
- **Ambiente do Douglas**: borderless, DX11, monitor 1440x900, jogo em português, cliente Steam.

## Nunca testado em ambiente real

Tudo abaixo só rodou em Linux sem tela, com dublês nos testes:

- Os arquivos `.bat`.
- Click-through, transparência e ícone da bandeja no Windows.
- `find_game_rect` (ctypes/Win32) e a conversão de DPI com escala diferente de 100% ou mais de um monitor.
- Captura com `mss`.
- Abertura do `EE.log` com compartilhamento total no Windows (`CreateFileW`); em Linux os testes usam o `open` comum.
- Janela de "Escolher missão…" (os testes usam um dublê no lugar do diálogo).
- OCR na fonte do jogo (só texto sintético até agora; nele "Zoom" já virou "Z00m").

## Pendências técnicas

- **Resolução**: a calibração será feita em 1440x900 (16:10). Em 16:9 a interface do jogo pode se posicionar diferente; 1920x1080 fica como não verificado.
- **Regiões**: `riven` e `item_hover` cobrem a tela inteira (placeholder). Tela inteira leva ~600 ms de OCR, acima do orçamento de 2 a 3 leituras por segundo; um recorte de 576x346 levou ~345 ms (4 vCPUs, imagem sintética).
- **`OcrWorker` não está ligado** ao `main.py`: falta o módulo que consome as linhas (riven, preço).
- **Detecção de mudança por hash exato**: se o fundo do jogo se mexer atrás do texto, toda leitura conta como mudança. Avaliar com prints se precisa de comparação tolerante.
- **Overlay dentro da captura**: se um painel ficar sobre uma região lida, o OCR lê o próprio overlay. Resolver no posicionamento dos painéis.
- **Posição dos painéis**: empilhados no canto superior esquerdo, provisoriamente.
- **Overlay visível com o jogo em segundo plano**: hoje só some se o jogo fechar ou minimizar, não ao trocar de janela.
- **Baro**: o inventário não é lido (a amostra real veio com `inventory: []`, pois ele estava ausente). Precisa de uma resposta capturada com o Baro presente.
- **Ciclos**: a contagem regressiva só atualiza a cada 60 s, junto com a consulta à API.
- **EE.log**: a rotação só é percebida quando o arquivo novo fica menor que a posição já lida. Fim de missão não é detectado: os drops ficam na tela até outra missão ser detectada ou escolhida.
- **Nome da missão**: a busca na tabela aceita "Nó (Planeta)" ou só o nó quando é único. Se o log usar outro identificador, será preciso um mapeamento.
- **Painel de drops**: mostra os 6 itens mais prováveis por rotação; pode ficar alto (3 rotações). Sem filtro por raridade.
- **Hover**: `hover_box` (30% x 20% da janela, ao redor do cursor) é provisório. Se houver mais de um item na área lida, vence o nome mais parecido/longo, não o mais próximo do cursor; usar a posição das linhas do OCR para escolher o mais próximo. Itens que não são vendáveis simplesmente não casam com a lista do market.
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
