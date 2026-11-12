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
| Mapa e drops na tela | `ui/mission.py` | Escolha manual pela bandeja (plano B) funcionando |

## Falta implementar (MVP)

- [ ] Avaliador de riven (`core/riven.py` é stub)
- [ ] Preço no warframe.market (`core/market.py` é stub)
- [ ] Mapa atual automático: calibrar `eelog_mission_pattern` (hoje `None`) com um trecho real do log
- [ ] Plano B por OCR do nome da missão (precisa de print para saber onde o nome aparece)

## Precisa do Douglas

- [ ] **Prints reais 1920x1080, jogo em inglês**: card de riven; item sob o cursor na tela de recompensa de relíquia e no inventário. Sem eles não dá para calibrar regiões nem medir a precisão do OCR.
- [ ] **Trecho real do `EE.log`** cobrindo a entrada em uma missão (de preferência duas missões diferentes, e a volta para a nave), para calibrar a regex e saber como o nome do log se relaciona com o da tabela de drops (ex.: "Hydron (Sedna)").
- [ ] **Print da tela onde aparece o nome da missão**, para o plano B por OCR.
- [ ] **Testar no Windows** (conta de teste): `python main.py --demo` e `python main.py` com o jogo aberto.
- [ ] Confirmar o **título exato da janela do jogo** (`game_window_title`, hoje `"Warframe"` por suposição).

## Nunca testado em ambiente real

Tudo abaixo só rodou em Linux sem tela, com dublês nos testes:

- Click-through, transparência e ícone da bandeja no Windows.
- `find_game_rect` (ctypes/Win32) e a conversão de DPI com escala diferente de 100% ou mais de um monitor.
- Captura com `mss`.
- Abertura do `EE.log` com compartilhamento total no Windows (`CreateFileW`); em Linux os testes usam o `open` comum.
- Janela de "Escolher missão…" (os testes usam um dublê no lugar do diálogo).
- OCR na fonte do jogo (só texto sintético até agora; nele "Zoom" já virou "Z00m").

## Pendências técnicas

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
- **Config em arquivo**: hoje a config é só código (`DEFAULT_CONFIG`); não há `config.toml`.
- **`requirements.txt` sem versões fixadas.** Testado com PySide6 6.12, mss 10.2, rapidocr-onnxruntime 1.4.4, Python 3.12.
- **`RivenGrade`** tem campos provisórios, até haver amostra real do card.

## Ambiente de desenvolvimento na nuvem

- Ambiente "Warframe-Overlay": libera `api.warframestat.us` e `drops.warframestat.us`, e instala as dependências em `.venv` (script de setup ainda não comprovado em sessão nova).
- `api.warframe.market` **não** está liberado; será preciso liberar para o módulo de preço.
