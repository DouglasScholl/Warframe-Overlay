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

Detalhes em [docs/REGRAS.md](docs/REGRAS.md). Instruções para agentes de código em [AGENTS.md](AGENTS.md).

## Estrutura

| Caminho | Papel |
| --- | --- |
| `config.py` | Regiões de tela em fração (0 a 1) e frequência de leitura |
| `main.py` | Ponto de entrada |
| `core/` | Fontes de leitura (tela, OCR, EE.log, APIs) e módulos |
| `ui/` | Janela e painéis do overlay; só exibe |
| `tests/` | Testes |

## Como rodar

```bash
pip install -r requirements.txt
```

```bash
python main.py
```

```bash
pytest
```

O jogo deve estar em inglês e em modo borderless ou windowed.

## Estado

Esqueleto: apenas interfaces e stubs. Nenhum módulo do MVP está implementado.
