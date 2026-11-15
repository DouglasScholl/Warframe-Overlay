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

### No Windows (recomendado)

1. Abra a página de **Releases** do repositório e baixe o `WFOverlay-Setup-<versão>.exe`.
2. Instale. Não precisa de Python nem de administrador; dá para marcar atalho na área de trabalho e abrir junto com o Windows.
3. Abra o **WF Overlay** pelo menu Iniciar. O ícone "WF" aparece na bandeja (talvez escondido na setinha **^**); clique com o botão direito para **Configurações…**, escolher missão ou sair.

Também há um `.zip` portátil: extraia e abra `WFOverlay.exe`. O log fica em `%LOCALAPPDATA%\wf-overlay\overlay.log` e as preferências em `settings.json`, na mesma pasta.

Para gerar uma versão nova: em **Actions → build-windows → Run workflow**, preencha a versão (ex.: `0.2.0`); o GitHub Actions testa, monta o instalador, cria a tag e publica o Release. Enviar uma tag `v*` pelo git faz o mesmo. Em pull requests, o mesmo build roda e deixa os arquivos em "Artifacts".

### No Windows, a partir do código (desenvolvimento)

1. Instale o Python 3.12.
2. Duplo clique em `instalar.bat` (uma vez só; baixa as dependências para a pasta `.venv`).
3. Duplo clique em `iniciar.bat` para abrir o overlay, ou em `iniciar_demo.bat` para ver os painéis sem o jogo.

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
- Em missão, um painel pequeno à esquerda lista os buffs ativos no formato **NOME · STACKS · ATRIBUTO · DURAÇÃO**. Só aparecem buffs **cadastrados** em **Buffs…** (menu da bandeja) cujo nome o jogo escreveu na tela quando o buff entrou; o nome lido é comparado com o cadastro tolerando erros do OCR ("Welispfing" → Wellspring). No cadastro vão o atributo, o bônus por stack (ex.: 2%, multiplicado pelos stacks do HUD) e se é buff ou debuff. Para não cadastrar tudo à mão, o botão **Completar com o catálogo** adiciona cerca de 560 arcanos, mods e habilidades tirados do WFCD (o atributo e o bônus por stack vêm da descrição oficial quando dá para extrair; habilidades entram sem atributo). O que você já escreveu não muda. Arcanos e habilidades também são reconhecidos pelo desenho do ícone (imagens do WFCD, guardadas no programa): o buff fica preso ao ícone certo mesmo quando o nome some, e arcanos com ícone inconfundível entram sozinhos. Mods e focus dependem do nome. A lista vale a missão inteira: cada buff fica no seu lugar, os novos entram embaixo e o que acaba fica cinza até voltar. Na nave o painel some.
- Em missão, os painéis somem durante o combate e voltam após 3 s de calma (lido do EE.log; `hide_in_combat` no `config.py` desliga).
- **Ctrl+Shift+O** mostra/oculta o overlay mesmo com o jogo em foco (Windows). Muda em `toggle_hotkey` no `config.py`; enquanto o overlay roda, o jogo não recebe essa combinação.
- **Ctrl+Shift+M** abre a consulta de compra: digite o item, veja os vendedores online mais baratos no warframe.market e a taxa de troca em créditos; clique em um vendedor para copiar o whisper. Depois é só colar no chat do jogo (Ctrl+V). Só consulta: nada é anunciado nem comprado pelo programa. Esc fecha.
- **Ctrl+Shift+I** abre o codex: busque uma arma, warframe, mod, arcano, relíquia, recurso, inimigo ou missão (em inglês). A ficha mostra resumo, maestria, custo de fabricação, cada peça com onde conseguir, se é comercializável, ducats e o preço no warframe.market. Relíquias mostram recompensas e onde caem; missões, recursos do planeta e recompensas por rotação. Nomes sublinhados abrem a ficha deles e "◀ voltar" retorna. Dados do WFCD (warframestat.us); a wiki não é consultada, só aberta no navegador pelo botão "wiki ↗".

O jogo deve estar em inglês e em modo borderless ou windowed. As regiões de tela são calibradas em 1440x900; outras resoluções ainda não foram verificadas.

## Estado

- [x] Janela do overlay: transparente, sem borda, sempre no topo, click-through, um painel por módulo.
- [x] Captura de tela por região e OCR em thread separada (ainda não ligados aos painéis; regiões por calibrar).
- [x] Avaliador de riven: lê o card na tela de mods e dá nota; na tela de reroll compara as duas opções ([docs/RIVEN.md](docs/RIVEN.md))
- [x] Preço no warframe.market e ducats embaixo de cada recompensa de relíquia; no inventário, preço do item sob o mouse
- [x] Recursos do mapa atual (dados WFCD), com escolha manual da missão pela bandeja
- [x] Mapa atual automático pelo `EE.log` (regex calibradas com log real)
- [x] Ciclos do mundo (warframestat.us)
- [x] Baro Ki'Teer: local, quando chega ou sai e, durante a visita, armas e mods primed à venda (warframestat.us)

Pendências detalhadas em [docs/ESTADO.md](docs/ESTADO.md).
