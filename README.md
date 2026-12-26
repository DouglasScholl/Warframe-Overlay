<p align="center">
  <img src="docs/img/banner.png" alt="WF Overlay: olha a tela, nunca toca no jogo. Buffs, rivens, preços e relógios do Warframe." width="100%">
</p>

<p align="center">
  <a href="../../releases/latest"><img src="docs/img/aba-baixar.png" alt="Baixar" height="42"></a>
  <a href="#funcoes"><img src="docs/img/aba-funcoes.png" alt="Funções" height="42"></a>
  <a href="#seguranca"><img src="docs/img/aba-seguranca.png" alt="Segurança" height="42"></a>
  <a href="#instalar"><img src="docs/img/aba-instalar.png" alt="Instalar" height="42"></a>
  <a href="#perguntas"><img src="docs/img/aba-perguntas.png" alt="Perguntas" height="42"></a>
  <a href="CONTRIBUTING.md"><img src="docs/img/aba-contribuir.png" alt="Contribuir" height="42"></a>
</p>

**WF Overlay** mostra, por cima do Warframe, o que você pararia o jogo para procurar: quanto falta para o buff acabar, qual recompensa da relíquia vale mais, se o riven novo é melhor que o antigo e quando o Baro chega. É gratuito, de código aberto e roda no Windows, sem precisar de administrador.

Ele foi feito com uma regra acima de todas: **olhar a tela e nunca tocar no jogo**.

> [!IMPORTANT]
> Projeto independente, sem vínculo nem aval da Digital Extremes. A DE não endossa ferramentas externas, e o uso é por sua conta e risco. Teste primeiro em uma conta de teste. Warframe é marca registrada da Digital Extremes Ltd.

<a id="funcoes"></a>

## O que ele mostra

As imagens desta página usam o desenho real do overlay, com dados de exemplo e um fundo ilustrado no lugar do jogo.

### Buffs em missão

![Lista de buffs: cada um com um anel de tempo, nome, atributo e bônus. O que está acabando aparece em laranja.](docs/img/buffs.png)

O anel mostra quanto falta, e o número grande, quanto o buff está dando. Nos últimos 3 segundos a linha muda de cor. Só entram os seus: os do companheiro e do esquadrão ficam de fora.

<details>
<summary><b>Como os buffs são lidos</b></summary>

- Arcanos e habilidades são reconhecidos pelo desenho do ícone. Mods e focus, pelo nome que o jogo escreve quando o buff entra.
- Depois de reconhecido, o buff é acompanhado pelo desenho, mesmo quando a fila muda de ordem ou vira duas linhas.
- Se você trocou a cor do HUD no jogo, o overlay aprende a cor sozinho em um ou dois segundos de buffs com tempo ou stacks na tela.
- O tamanho do HUD é medido pelos próprios ícones, a partir de dois buffs na tela.
- Se há buffs na tela e nenhum foi reconhecido, o painel avisa quantos são, em vez de ficar vazio.
- Pode abrir o overlay no meio da missão: ele acha a missão em andamento no `EE.log`.
- O tempo é contado pelo próprio overlay, e buff sem prazo aparece com ∞. O anel mede pelo maior tempo já visto.
- Cada buff fica sempre na mesma linha, e quando acaba a linha se apaga. Se ele não for renovado em 10 segundos, ela sai da lista. A cor de alerta marca só debuffs e o que está nos últimos 3 segundos.
- Os debuffs que o jogo desenha em vermelho na fila dos buffs, como o Slash, aparecem com o nome e o tempo. Se forem curados antes do fim, saem em cerca de 2 segundos.

</details>

### Recompensas de relíquia

![Quatro recompensas com preço em platina, ducats e por quanto costumam sair. A mais valiosa está num círculo branco.](docs/img/reliquia.png)

O menor preço no warframe.market, os ducats e por quanto a peça costuma sair de verdade. O círculo branco é a que mais vale, e a estrela marca o que está na sua lista de desejos. Quando a peça rende mais em ducats do que em platina, aparece **melhor trocar**; quantas platinas valem 100 ducats, você escolhe em **Configurações**.

### Avaliador de riven

![Dois rivens comparados: o melhor aparece aceso, com o motivo, e o outro apagado.](docs/img/riven.png)

Dá nota ao card na tela de mods. Na tela de reroll, compara as duas opções e diz qual é a melhor e por quê. A fórmula é aberta: [docs/RIVEN.md](docs/RIVEN.md).

### Fendas, ciclos, Baro e avisos

![Aviso de que o Baro chegou, fendas do Void, ciclos de Cetus e Vallis e os itens do Baro.](docs/img/mundo.png)

- **Ciclos do mundo**: Cetus, Vallis, Cambion, Zariman e Duviri.
- **Baro Ki'Teer**: lugar, horário e o que ele trouxe, com destaque para o que você quer.
- **Fendas do Void**: fora de missão, as quatro que duram mais. No menu da bandeja, **Fendas do Void** mostra todas e filtra por relíquia, missão, Steel Path e tempestade.
- **Mapa atual**: recursos do planeta e do nó, lidos do `EE.log`. Também dá para escolher a missão à mão, e isso liga a leitura de buffs.
- **Avisos** por 8 segundos no canto da tela: o Baro chegou, anoiteceu em Cetus, apareceu um item da sua lista de desejos ou, se você marcar, abriu uma fenda do seu filtro. Em combate eles esperam a calma, e dá para desligar em **Configurações**.

### Hoje no Warframe

![Janela do dia: sortie, caçada do Archon, loja do Steel Path e Nightwave, cada um com um anel de tempo, e os itens desejados que dá para pegar agora.](docs/img/hoje.png)

No menu da bandeja: a sortie, a caçada do Archon, os atos do Nightwave e a loja do Steel Path numa janela só. Clique no que já fez para marcar. O overlay não sabe o que você fez no jogo, então a marca é sua, e ela some quando o jogo troca a tarefa. Embaixo, o que da sua lista de desejos dá para pegar agora, e onde.

### Market

![Janela do Market com vendedores de Primed Flow, do mais barato ao mais caro.](docs/img/market.png)

**Ctrl+Shift+M** abre os vendedores online mais baratos do warframe.market, com o preço típico e a taxa de troca. Clique num vendedor para copiar a mensagem e cole no chat do jogo. Só consulta: o programa não anuncia, não compra e não escreve no chat por você.

### Codex e lista de desejos

![Ficha da Nikana Prime no Codex, com preço, maestria, peças e onde conseguir.](docs/img/codex.png)

**Ctrl+Shift+I** abre a ficha de armas, warframes, mods, arcanos, relíquias, recursos, inimigos e missões. Clique em **Quero este** e o overlay avisa quando ele, ou uma peça dele, sair numa relíquia, vier com o Baro ou com a Varzia, ou for recompensa de invasão ou alerta. Com a busca vazia, a sua lista aparece.

### Atalhos

| Atalho | O que faz |
| --- | --- |
| **Ctrl+Shift+O** | Mostra ou oculta o overlay, mesmo com o jogo em foco |
| **Ctrl+Shift+M** | Market |
| **Ctrl+Shift+I** | Codex |

Os painéis de menu somem durante o combate e voltam após alguns segundos de calma.

<a id="seguranca"></a>

## Feito para não dar motivo a banimento

Essa é a intenção do projeto: ajudar o jogador sem encostar no jogo. Ele só tem duas janelas para o Warframe: a imagem da tela, a mesma que você vê, e o `EE.log`, o registro que o próprio jogo grava no seu computador.

| O que deixa uma ferramenta arriscada | O que o WF Overlay faz |
| --- | --- |
| Ler ou alterar a memória do jogo | **Nunca.** Lê a imagem da tela, como um print |
| Injetar DLL ou usar hooks | **Nunca.** É uma janela separada, por cima do jogo |
| Interceptar o tráfego do jogo | **Nunca.** Consulta sites públicos por conta própria |
| Jogar por você: teclas, cliques, macros | **Nunca.** Nada é enviado ao jogo |
| Alterar arquivos do jogo | **Nunca.** Só lê o `EE.log`, sem escrever nem travar o arquivo |

Se uma função nova exigir quebrar uma dessas regras, ela não entra. As regras completas estão em [docs/REGRAS.md](docs/REGRAS.md).

**O que ninguém pode prometer:** risco zero. A DE não endossa programas externos, este incluído, e a posição dela é que o uso é [por conta e risco do jogador](https://support.warframe.com/hc/en-us/articles/360030014351-Third-Party-Software-and-You). Nós evitamos o que costuma dar problema, mas a palavra final é sempre da DE. Desconfie de quem garantir o contrário.

<details>
<summary><b>Confira você mesmo no código</b></summary>

| Pergunta | Onde olhar |
| --- | --- |
| Como a tela é lida? | [`core/screen.py`](core/screen.py) e [`core/ocr.py`](core/ocr.py) |
| Como o `EE.log` é aberto? | [`core/eelog.py`](core/eelog.py), função `open_shared_readonly` |
| O que ele pergunta ao Windows sobre o jogo? | [`core/game_window.py`](core/game_window.py): só se a janela existe, onde está e o tamanho |
| Os atalhos usam hook de teclado? | Não. [`ui/hotkey.py`](ui/hotkey.py) usa `RegisterHotKey`, o registro de atalhos do próprio Windows |
| Quem monta o instalador? | O GitHub, a partir deste código: [`build.yml`](.github/workflows/build.yml) |

</details>

<details>
<summary><b>Privacidade: o que sai do seu computador</b></summary>

Tudo é processado no próprio computador. Não há cadastro, telemetria nem envio de prints. O overlay só faz consultas públicas:

| Destino | Para quê |
| --- | --- |
| [warframestat.us](https://warframestat.us) (WFCD) | Ciclos, Baro, fendas, sortie, Nightwave, invasões, drops, dados e imagens dos itens |
| [warframe.market](https://warframe.market) | Preços e vendedores, até cerca de 3 consultas por segundo |
| GitHub | Ver se há versão nova e baixar o instalador quando você aceitar |

Preferências, cadastro de buffs, o que você marcou como feito e log ficam em `%LOCALAPPDATA%\wf-overlay`.

</details>

<a id="instalar"></a>

## Instalar

1. Baixe o `WFOverlay-Setup-<versão>.exe` na página de [Releases](../../releases/latest).
2. Instale. Não precisa de Python nem de administrador.
3. Abra o **WF Overlay** pelo menu Iniciar. O ícone, um planeta branco com um anel, aparece na bandeja do sistema, talvez escondido na setinha **^**. Clique nele com o botão direito para ver as opções.
4. Na primeira vez, três passos curtos acertam a resolução, o que mostrar e fazem um teste com o jogo aberto.

**Você precisa de:** Windows, jogo **em inglês** e janela **borderless** ou **windowed**.

### Guias

<details>
<summary><b>Atualizar</b></summary>

Clique com o botão direito no ícone da bandeja e escolha **Procurar atualizações**. Se houver versão nova, o overlay pergunta se você quer atualizar. Ao aceitar, ele baixa o instalador, instala e abre de novo sozinho, com suas preferências mantidas.

Ele também procura sozinho ao abrir, no máximo uma vez por dia, e avisa na bandeja: clique no aviso para atualizar. Dá para desligar essa busca em **Configurações**. O instalador só roda se o SHA-256 conferir com o publicado pelo GitHub.

Também há um `.zip` portátil: extraia e abra `WFOverlay.exe`. Ele avisa quando há versão nova, mas a troca é manual.

</details>

<details>
<summary><b>Mudar o tamanho e o fundo</b></summary>

Em **Configurações → Aparência**, duas barras mudam o que aparece em missão, e o overlay acompanha enquanto você arrasta:

- **Tamanho das informações**: de 100% até 60%.
- **Opacidade do fundo**: o escurecido atrás dos textos. Em 0% ele some, e os textos e círculos continuam.

Clique em **Salvar** para guardar.

</details>

<details>
<summary><b>Acertar a resolução</b></summary>

O overlay usa o tamanho da janela do jogo. As regiões de tela foram medidas em 1440x900 (16:10); nas outras, a escala é automática.

Se ele não acertar (por exemplo, com faixas pretas em volta da imagem), escolha a resolução do jogo na lista em **Configurações → Resolução do jogo**. Vale ao salvar.

</details>

<details>
<summary><b>Calibrar a leitura da tela</b></summary>

Só é preciso se, mesmo com a resolução certa, buffs, rivens ou preços não aparecem:

1. No jogo, deixe na tela o que quer ajustar. Para buffs, esteja em missão com alguns ativos.
2. No menu da bandeja, escolha **Calibrar leitura** e volte ao jogo. A captura acontece em 5 segundos. Também dá para usar um print salvo da tela inteira, no botão **Abrir print…**.
3. Escolha a área e ajuste a caixa branca com o mouse ou com as setas. O overlay mostra na hora o que conseguiu ler.
4. Clique em **Salvar**. Vale na hora, e cada resolução guarda o seu ajuste.

Nos buffs, a caixa só diz onde olhar, e não precisa ser justa: o overlay mede o tamanho do HUD pela distância entre os ícones. Se a caixa não pegar nenhum buff, ele procura na área padrão. A calibração trabalha sobre a imagem parada e não interage com o jogo.

</details>

<details>
<summary><b>Cadastrar buffs</b></summary>

O painel dá nome aos buffs cadastrados na janela **Meus buffs** (menu da bandeja). Ela já vem com o catálogo do overlay, cerca de 1.000 buffs: arcanos, mods, habilidades, passivas, status, evoluções Incarnon, bônus de companheiros, Focus e decretos de Duviri. Cada um traz o atributo que aumenta ou, quando não aumenta nada, uma descrição curta do que está causando.

Quando o overlay atualiza, os buffs novos do catálogo entram sozinhos. Os que você removeu não voltam, a menos que você clique em **Trazer do catálogo**. Os campos que você preencheu não mudam, e os vazios são completados pelo catálogo. A busca procura pelo nome e pelo que o buff faz. Aparecem na cor de alerta o que está acabando e os debuffs: em **automático**, são os que o jogo desenha em vermelho; se preferir, marque **buff** ou **debuff** na coluna **Tipo**.

O jogo só escreve o nome quando o buff entra. O overlay lê esse nome uma vez e guarda o desenho do buff: nas próximas missões ele é reconhecido na hora, mesmo que vários entrem juntos. Se o nome na tela disser outra coisa, vale o nome. Buff que acende mais de um ícone igual, como o Momentous Bond, aparece uma vez para cada um.

Quando o nome não deu para ler, o buff aparece no painel como **Sem nome**, com o número e o tempo dele, depois de alguns segundos na tela. A janela mostra o desenho e pergunta qual é: escreva o nome, clique em **Dar nome**, e dali em diante ele é reconhecido, inclusive nas próximas missões. Se o painel deu esse nome a outro buff por engano, ele sai do errado e vai para o certo. Se for só um pedaço do cenário, clique em **Não são buffs**.

Se o jogo mostrar o nome de um buff que não está na lista, a janela oferece esse nome para adicionar com um clique, ou para ignorar. Esses nomes, e os desenhos guardados, ficam só no seu computador.

</details>

<a id="perguntas"></a>

## Perguntas

<details>
<summary><b>Posso ser banido?</b></summary>

O overlay foi feito para não dar motivo: não lê a memória, não injeta nada e não joga por você. Mesmo assim, ninguém fora da DE pode garantir. Leia [Feito para não dar motivo a banimento](#seguranca) e comece por uma conta de teste.

</details>

<details>
<summary><b>O overlay não aparece. E agora?</b></summary>

Abra **Saúde do overlay** no menu da bandeja. Ela diz se o jogo foi achado, se a missão e a tela estão sendo lidas, quantos buffs têm nome e se os dados da internet chegaram. O que falta vem com o que fazer.

![Janela Saúde do overlay: cada parte com um círculo. Em laranja, os buffs na tela que ainda estão sem nome, com o botão Meus buffs.](docs/img/saude.png)

Se está tudo certo lá e nada aparece por cima do jogo, ele está em tela cheia: troque para **borderless** ou **windowed**. Em combate, os painéis de menu somem de propósito.

O botão **Copiar resumo** serve para pedir ajuda e não leva nada da sua conta. **Passo a passo** abre de novo o guia da primeira vez.

</details>

<details>
<summary><b>Apareceu "warframestat.us fora do ar"</b></summary>

É o site que informa ciclos, Baro e fendas, e não o seu computador nem a sua conta. O overlay tenta de novo a cada minuto. Enquanto isso, ele mostra o que ainda vale da última resposta, mesmo que você tenha acabado de abrir, e tira o que já venceu. **Saúde do overlay** diz de quando são os dados. A leitura de buffs e os preços do warframe.market não dependem dele.

</details>

<details>
<summary><b>Por que ele não sai nos meus prints?</b></summary>

As janelas do overlay pedem ao Windows para ficar fora das capturas. Sem isso, ele leria a si mesmo na tela.

</details>

<details>
<summary><b>Funciona com o jogo em português?</b></summary>

Ainda não. A leitura depende dos nomes em inglês. O overlay em si é em português.

</details>

<details>
<summary><b>Um buff saiu errado ou não apareceu</b></summary>

Com muitos buffs, o jogo abre uma segunda linha, que cai em cima dos buffs do companheiro e cobre os números. Aperte **Z** no jogo (atalho padrão de *Show Player List*) para esconder a lista do esquadrão: o companheiro some junto, e a leitura fica livre.

Se ele aparece como **Sem nome**, abra **Meus buffs** e diga qual é: uma vez basta.

Se não for isso, use **Salvar diagnóstico** no menu da bandeja durante a missão. Ele grava só a área dos buffs, sem os nomes do esquadrão, e o que o leitor viu. Depois, [abra uma issue](../../issues/new) contando qual era o buff. As issues são públicas: confira a imagem antes de anexar.

Se o erro só aparece com o jogo andando (nome trocado, tempo que pula), use **Gravar buffs**, no mesmo menu, antes de entrar na missão. O overlay guarda a faixa dos buffs a cada leitura e o que entendeu dela, até você clicar em **Parar gravação** ou completar 5 minutos (uns 35 MB em 1440x900). Clique no aviso para abrir a pasta. A gravação fica só no seu computador: confira as imagens antes de mandar para alguém.

</details>

## Contribuir

Ideias, problemas e código são bem-vindos. [CONTRIBUTING.md](CONTRIBUTING.md) mostra como rodar o projeto, e [docs/VISUAL.md](docs/VISUAL.md), as regras da aparência. Achou uma falha de segurança? Veja [SECURITY.md](SECURITY.md).

## Licença e créditos

Código sob [GPL-3.0](LICENSE). Dados de jogo do [WFCD](https://github.com/WFCD) e de [warframestat.us](https://warframestat.us); preços do [warframe.market](https://warframe.market). As imagens dos itens são da Digital Extremes, servidas pelo WFCD, e não ficam neste repositório. Os buffs que o WFCD não lista foram conferidos na [wiki do Warframe](https://wiki.warframe.com); as descrições são próprias. Fonte [Saira](https://github.com/Omnibus-Type/Saira), sob a [OFL](ui/assets/fonts/OFL.txt).
