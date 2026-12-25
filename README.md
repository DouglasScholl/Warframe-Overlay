# WF Overlay

Overlay passivo para **Warframe** no Windows. Ele lê a tela, o `EE.log` e dados públicos para mostrar informações úteis por cima do jogo, e nunca interage com o jogo.

> **Aviso:** projeto independente, sem vínculo nem aval da Digital Extremes. A DE não endossa ferramentas externas, e o uso é por sua conta e risco. Teste sempre em uma conta de teste antes de usar na conta principal. Warframe é marca registrada da Digital Extremes Ltd.

## O que ele mostra

- **Buffs em missão**: os buffs ativos, com nome, o que aumentam, stacks, tempo e o bônus em destaque. Um anel em volta do ícone mostra quanto falta, medido pelo maior tempo já visto.
  - Arcanos e habilidades são reconhecidos pelo desenho do ícone.
  - Se você trocou a cor do HUD no jogo, o overlay aprende a cor sozinho em um ou dois segundos de buffs na tela.
  - Pode abrir o overlay no meio da missão: ele acha a missão em andamento no `EE.log`.
  - Mods e focus são reconhecidos pelo nome que o jogo escreve quando o buff entra.
  - O tempo é contado pelo próprio overlay, e buff sem prazo aparece com ∞.
  - Só entram os seus: os do companheiro e do esquadrão, menores e logo abaixo, são ignorados.
  - Cada buff fica sempre na mesma linha, e quando acaba a linha se apaga. A cor de alerta marca só debuffs e o que está nos últimos 3 segundos.
- **Avaliador de riven**: dá nota ao card na tela de mods. Na tela de reroll, compara as duas opções e diz qual é a melhor e por quê. A fórmula está em [docs/RIVEN.md](docs/RIVEN.md).
- **Recompensas de relíquia**: menor preço no warframe.market, ducats e por quanto a peça costuma sair, embaixo de cada item. A que mais vale vem num círculo branco. Quando a peça rende mais em ducats do que em platina, aparece **melhor trocar**; quantas platinas valem 100 ducats, você escolhe em **Configurações**.
- **Mapa atual**: recursos do planeta e do nó, lidos do `EE.log`. Também dá para escolher a missão à mão, numa busca.
- **Ciclos do mundo** (Cetus, Vallis, Cambion, Zariman, Duviri) e **Baro Ki'Teer** (local, horário e itens à venda).
- **Fendas do Void**: fora de missão, as quatro que duram mais. Em **Fendas do Void**, no menu da bandeja, você vê todas e filtra por relíquia, missão, Steel Path e tempestade.
- **Avisos**: no canto superior direito, por 8 segundos, quando o Baro chega, quando anoitece em Cetus, quando aparece um item da sua lista de desejos e, se você marcar na janela das fendas, quando abre uma do seu filtro. Em combate eles esperam a calma. Dá para desligar em **Configurações**.
- **Consulta de compra** (Ctrl+Shift+M): vendedores online mais baratos no warframe.market, por quanto o item costuma sair e a taxa de troca. Clique num vendedor para copiar a mensagem e cole no chat do jogo. Só consulta: nada é anunciado nem comprado pelo programa.
- **Codex** (Ctrl+Shift+I): ficha de armas, warframes, mods, arcanos, relíquias, recursos, inimigos e missões, com foto, peças, onde conseguir e preço.
- **Lista de desejos**: abra um item no Codex e clique em **Quero este**. O overlay marca com uma estrela e avisa no canto da tela quando uma peça dele sai numa relíquia ou quando ele vem com o Baro. Com a busca do Codex vazia, a lista aparece.

Os painéis somem durante o combate e voltam após alguns segundos de calma. **Ctrl+Shift+O** mostra ou oculta o overlay mesmo com o jogo em foco.

## Instalação

1. Baixe o `WFOverlay-Setup-<versão>.exe` na página de [Releases](../../releases).
2. Instale. Não precisa de Python nem de administrador.
3. Abra o **WF Overlay** pelo menu Iniciar. O ícone, um anel branco com um ponto no meio, aparece na bandeja do sistema (talvez escondido na setinha **^**). Pelo botão direito do mouse no ícone você acessa Configurações, Meus buffs, a escolha de missão e a saída.

**Atualizações:** clique com o botão direito no ícone da bandeja e escolha **Procurar atualizações**. Se houver versão nova, o overlay pergunta se você quer atualizar. Ao aceitar, ele baixa o instalador, instala e abre de novo sozinho, com suas preferências mantidas.

Ele também procura sozinho ao abrir, no máximo uma vez por dia, e avisa na bandeja: clique no aviso para atualizar. Dá para desligar essa busca automática em **Configurações**. O instalador só roda se o SHA-256 conferir com o publicado pelo GitHub.

Também há um `.zip` portátil: extraia e abra `WFOverlay.exe`. Ele avisa quando há versão nova, mas a troca é manual. Preferências, cadastro de buffs e log ficam em `%LOCALAPPDATA%\wf-overlay`.

**Requisitos:** Windows, jogo **em inglês** e janela **borderless** ou **windowed**. As regiões de tela foram medidas em 1440x900 (16:10); nas outras, a escala é automática.

### Resolução

O overlay usa o tamanho da janela do jogo. Se ele não acertar (por exemplo, com faixas pretas em volta da imagem), escolha a resolução do jogo na lista em **Configurações → Resolução do jogo**. Vale ao salvar.

### Calibrar a leitura da tela

Só é preciso se, mesmo com a resolução certa, buffs, rivens ou preços não aparecem (ultrawide ou escala de HUD diferente):

1. No jogo, deixe na tela o que quer ajustar. Para buffs, esteja em missão com alguns ativos.
2. No menu da bandeja, escolha **Calibrar leitura** e volte ao jogo. A captura acontece em 5 segundos. Também dá para usar um print salvo da tela inteira, no botão **Abrir print…**.
3. Escolha a área e ajuste a caixa branca com o mouse ou com as setas. O overlay mostra na hora o que conseguiu ler.
4. Clique em **Salvar**. Vale na hora, e cada resolução guarda o seu ajuste.

Nos buffs, a altura da caixa deve ser a de **um** ícone com o número dele, bem justa: dela sai a escala da leitura. A fileira é inclinada, então os outros ícones podem passar da caixa. A calibração trabalha sobre a imagem parada e não interage com o jogo.

### Buffs

O painel mostra os buffs cadastrados na janela **Meus buffs** (menu da bandeja). O botão **Trazer do catálogo** adiciona cerca de 650 arcanos, mods e habilidades, com o atributo e o bônus por stack tirados das descrições do WFCD quando dá. Depois de atualizar o overlay, use o botão de novo para receber os buffs novos do catálogo, como os motes da Wisp. Os campos que você preencheu não mudam, e os vazios são completados pelo catálogo. Só aparece na cor de alerta, além do que está acabando, o que estiver marcado como debuff.

Se algo sair errado, use **Salvar diagnóstico** no menu da bandeja durante a missão. Ele grava só a área dos buffs, sem os nomes do esquadrão, e o que o leitor viu.

## Como funciona e privacidade

O overlay só **observa**:

1. Não lê a memória do jogo, não injeta DLL e não usa hooks.
2. Não intercepta o tráfego de rede do jogo.
3. Não envia teclas, cliques nem macros ao jogo.
4. Abre o `EE.log` somente para leitura, sem lock.
5. Usa só fontes públicas: [warframestat.us](https://warframestat.us), [warframe.market](https://warframe.market) (até cerca de 3 requisições por segundo) e os dados e imagens de itens do [WFCD](https://github.com/WFCD), baixados uma vez e guardados no computador. O GitHub só é consultado pelo atualizador, para ver se há versão nova.
6. Processa tudo no próprio computador. Nada do jogador sai da máquina além dessas consultas públicas.

Detalhes e decisões de projeto em [docs/REGRAS.md](docs/REGRAS.md). As regras da aparência estão em [docs/VISUAL.md](docs/VISUAL.md).

## Desenvolvimento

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
- `python tools/ocr_bench.py print.png --region x,y,w,h` roda o OCR num print salvo.
- `python -m tools.build_buff_catalog` gera de novo o catálogo de buffs e as impressões dos ícones a partir do WFCD (`core/data/`).
- `python tools/build_fonts.py Saira.ttf` gera de novo as fontes embutidas (`ui/assets/fonts/`).

| Caminho | Papel |
| --- | --- |
| `main.py` | Ponto de entrada |
| `config.py` | Regiões de tela (frações de 0 a 1), frequência de leitura e regex do `EE.log` |
| `core/` | Leituras (tela, OCR, `EE.log`, APIs) e a lógica de cada módulo |
| `ui/` | Janela, painéis e bandeja; só exibe o que recebe por sinais Qt |
| `tools/` | Utilitários de desenvolvimento |
| `packaging/` | PyInstaller e instalador (Inno Setup) |
| `tests/` | Testes; as fixtures guardam só texto de OCR e linhas filtradas de log, sem imagens nem dados pessoais |

### Publicar uma versão

Em **Actions → build-windows → Run workflow**, informe a versão (ex.: `0.2.0`). A versão precisa ter o formato `X.Y.Z`. O workflow testa, gera o executável e o instalador, atualiza a última versão publicada para a nova num Windows de verdade, cria a tag e publica o Release. Quem já tem o overlay instalado passa a receber a oferta de atualização. Em pull requests, o mesmo build roda e deixa os arquivos em "Artifacts".

## Contribuindo

Issues e pull requests são bem-vindos. Antes, leia [docs/REGRAS.md](docs/REGRAS.md): nenhuma mudança pode fazer o programa interagir com o jogo. Para agentes de código, há instruções em [AGENTS.md](AGENTS.md).

## Licença

[GPL-3.0](LICENSE). Dados de jogo do [WFCD](https://github.com/WFCD) e de [warframestat.us](https://warframestat.us); preços do [warframe.market](https://warframe.market). Imagens dos itens são da Digital Extremes, servidas pelo WFCD. Fonte [Saira](https://github.com/Omnibus-Type/Saira), sob a [OFL](ui/assets/fonts/OFL.txt).
