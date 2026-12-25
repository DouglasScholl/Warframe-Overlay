# Contribuir com o WF Overlay

Issues e pull requests são bem-vindos. Antes, leia [docs/REGRAS.md](docs/REGRAS.md).

## A regra que não se negocia

O programa só **observa** o jogo. Nenhuma mudança pode ler a memória, injetar código, usar hooks, interceptar a rede do jogo ou enviar teclas e cliques a ele. Um pull request que precise disso não entra, por melhor que seja a função.

Também não entram prints de jogadores, nicks, logs brutos nem imagens da Digital Extremes. As fixtures dos testes guardam só texto de OCR e linhas filtradas de log.

## Rodar

Requer **Python 3.12**: o `rapidocr-onnxruntime` 1.4.4 não instala no 3.13.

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

- `--demo` mostra os painéis com dados de exemplo, sem o jogo.
- No Windows, `instalar.bat` cria o `.venv`; `iniciar.bat` e `iniciar_demo.bat` abrem o overlay.
- Teste em jogo sempre primeiro em uma conta de teste.

## Ferramentas

- `python tools/ocr_bench.py print.png --region x,y,w,h` roda o OCR num print salvo.
- `python tools/replay_buffs.py pasta` repassa pelo leitor uma gravação feita em **Gravar buffs**, na bandeja, e mostra onde ele entende diferente do que entendeu no jogo.
- `python -m tools.build_buff_catalog` gera de novo o catálogo de buffs e as impressões dos ícones a partir do WFCD (`core/data/`).
- `python tools/build_fonts.py Saira.ttf` gera de novo as fontes embutidas (`ui/assets/fonts/`).
- `python -m tools.build_readme_images` gera de novo as imagens do README (`docs/img/`). Use quando o visual mudar.

## Onde fica cada coisa

| Caminho | Papel |
| --- | --- |
| `main.py` | Ponto de entrada |
| `config.py` | Regiões de tela (frações de 0 a 1), frequência de leitura e regex do `EE.log` |
| `core/` | Leituras (tela, OCR, `EE.log`, APIs) e a lógica de cada módulo |
| `ui/` | Janela, painéis e bandeja; só exibe o que recebe por sinais Qt |
| `tools/` | Utilitários de desenvolvimento |
| `packaging/` | PyInstaller e instalador (Inno Setup) |
| `tests/` | Testes |

Antes de mexer em `ui/`, leia [docs/VISUAL.md](docs/VISUAL.md). Para agentes de código, há instruções em [AGENTS.md](AGENTS.md).

## Publicar uma versão

Em **Actions → build-windows → Run workflow**, informe a versão (ex.: `0.2.0`). A versão precisa ter o formato `X.Y.Z`. O workflow testa, gera o executável e o instalador, atualiza a última versão publicada para a nova num Windows de verdade, cria a tag e publica o Release. Quem já tem o overlay instalado passa a receber a oferta de atualização. Em pull requests, o mesmo build roda e deixa os arquivos em "Artifacts".
