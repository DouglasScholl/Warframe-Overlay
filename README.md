# WF Overlay

Overlay passivo para Warframe (Windows, Python 3.12, PySide6): só observa a tela e dados públicos, nunca interage com o jogo.

> **Aviso:** este projeto não tem aval oficial da Digital Extremes. A DE não endossa ferramentas externas; o uso é por sua conta e risco. Teste sempre em uma conta de teste, nunca na principal.

## Regras inegociáveis

1. Proibido ler a memória do jogo, injetar DLL ou usar hooks.
2. Proibido interceptar tráfego de rede do jogo.
3. Proibido enviar input ao jogo: sem macros, cliques ou teclas automáticas.
4. O `EE.log` é aberto somente para leitura, sem escrever e sem manter lock.
5. Só APIs públicas: warframestat.us, warframe.market (cerca de 3 requisições por segundo) e dados WFCD.
6. Todo processamento é local. Nada do jogador sai da máquina além das consultas públicas.
7. Todo teste roda primeiro em conta de teste, nunca na conta principal.
8. Sem aval oficial da Digital Extremes (ver aviso acima).

Detalhes em [docs/REGRAS.md](docs/REGRAS.md). O que está pronto e o que falta: [docs/ESTADO.md](docs/ESTADO.md). Instruções para agentes de código em [AGENTS.md](AGENTS.md).

## Estrutura

| Caminho | Papel |
| --- | --- |
| `config.py` | Regiões de tela em fração (0 a 1), frequência de leitura e título da janela do jogo |
| `main.py` | Ponto de entrada |
| `core/` | Fontes de leitura (tela, OCR, EE.log, APIs), geometria da janela do jogo e módulos |
| `ui/` | Janela, painéis, bandeja do sistema; só exibe dados recebidos por sinais Qt |
| `tools/` | Utilitários de desenvolvimento (ex.: medir o OCR em prints) |
| `tests/` | Testes |

## Como rodar

### No Windows, sem terminal

1. Instale o [Python 3.12](https://www.python.org/downloads/) marcando "Add python.exe to PATH".
2. Duplo clique em `instalar.bat` (uma vez só; baixa as dependências para a pasta `.venv`).
3. Duplo clique em `iniciar.bat` para abrir o overlay, ou em `iniciar_demo.bat` para ver os painéis sem o jogo.

A janela preta que fica aberta mostra erros, se houver; fechá-la encerra o overlay.

### Pelo terminal

```bash
pip install -r requirements.txt
```

```bash
python main.py
```

```bash
python main.py --demo
```

```bash
pytest
```

```bash
python tools/ocr_bench.py print.png --region 0.35,0.28,0.30,0.32
```

- `python main.py` acompanha a janela do jogo: o overlay aparece quando ela existe e some quando é fechada ou minimizada. Ciclos e Baro são consultados na API pública uma vez por minuto.
- `python main.py --demo` dispensa o jogo: cobre o monitor principal com dados de exemplo.
- `tools/ocr_bench.py` roda o OCR em prints salvos e mostra as linhas lidas e o tempo por leitura.
- O ícone "WF" na bandeja mostra/oculta o overlay (clique); o menu tem "Escolher missão…" (para ver os drops) e "Sair".

O jogo deve estar em inglês e em modo borderless ou windowed. As regiões de tela são calibradas em 1440x900; outras resoluções ainda não foram verificadas.

## Estado

- [x] Janela do overlay: transparente, sem borda, sempre no topo, click-through, um painel por módulo.
- [x] Captura de tela por região e OCR em thread separada (ainda não ligados aos painéis; regiões por calibrar).
- [ ] Avaliador de riven: cálculo de range e nota pronto ([docs/RIVEN.md](docs/RIVEN.md)); falta ler o card na tela (precisa de prints)
- [x] Preço no warframe.market ao parar o mouse sobre um item (cursor lido pelo Qt + OCR; área de leitura por calibrar com prints)
- [x] Drops por missão (dados WFCD), com escolha manual da missão pela bandeja
- [ ] Mapa atual automático pelo `EE.log` (tail pronto; falta calibrar a regex com um trecho real)
- [x] Ciclos do mundo (warframestat.us)
- [x] Baro Ki'Teer: local e quando chega ou sai (warframestat.us)

Pendências detalhadas em [docs/ESTADO.md](docs/ESTADO.md).
