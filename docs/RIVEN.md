# Avaliador de riven: dados e fórmula da nota

Implementado em `core/riven.py` e `core/riven_data.py`.

## Estado

| Parte | Situação |
| --- | --- |
| Dados (disposição das armas, valores-base e nomes dos stats) | Pronto, vindo do WFCD |
| Ler o card na tela (arma, stats, sinal, rank) | Pronto e testado com 4 cards de prints reais (1440x900, inglês) |
| Gatilho automático sem repetição | Pronto e ligado no `main.py` |
| Cálculo de range e nota | Pronto, mas **a nota ainda é aproximada**: ver "Descoberta com rivens reais" |

## Descoberta com rivens reais (2026-11-12)

Quatro cards reais, lidos da tela de mods e da tela de reroll, foram conferidos contra a fórmula. Em **nenhum** os valores exibidos são compatíveis com a disposição oficial da arma:

| Card | Disposição oficial | Disposições compatíveis com o card |
| --- | --- | --- |
| Burston, rank 0, 3 bônus + 1 maldição | 1,45 (Burston Prime: 1,35) | 1,20 a 1,35 |
| Torid, rank 8, 3 bônus + 1 maldição | 1,30 | 1,19 a 1,23 |
| Torid, rank 8, 2 bônus | 1,30 | 1,10 a 1,28 |
| Nataruk, rank 8, 2 bônus | 0,65 | 1,09 a 1,26 |

O que isso mostra:

- A disposição oficial foi conferida em duas fontes públicas independentes (WFCD e `api.warframe.market/v2/riven/weapons`), que concordam.
- O caso do Nataruk é o decisivo: o card mostra +178,1% Critical Chance, e com disposição 0,65 o máximo possível seria cerca de 106%.
- Os quatro cards são compatíveis com uma mesma disposição entre 1,20 e 1,23, apesar de as armas terem disposições oficiais bem diferentes.

Hipótese, **não confirmada**: a tela de mods e a de reroll não mostram os valores com a disposição da arma, e sim com um valor de referência perto de 1,2. Outras explicações possíveis: constantes da fórmula erradas ou dados de disposição desatualizados nas duas fontes.

Como confirmar: olhar o mesmo riven do Nataruk **equipado na arma, na tela de upgrade do Arsenal**. Se ali o Critical Chance aparecer bem menor (perto de +96%), a hipótese está certa.

Enquanto isso, o avaliador faz o seguinte:

1. Calcula a faixa de disposições compatíveis com todos os stats do card.
2. Se a oficial está na faixa, usa a oficial e a nota é exata.
3. Se não está, usa o **meio da faixa** e marca a nota como aproximada (`~` no painel, com um aviso).

Com 4 stats a faixa é estreita e a nota aproximada é boa; com 2 stats a faixa é larga e a nota vale menos.

## Como o card é lido

Implementado em `core/riven_card.py`, a partir das linhas do OCR da região `riven` da config.

- **Título**: `<Arma> <sufixo>`, em uma ou duas linhas, logo acima dos stats. A arma é o nome conhecido mais longo que inicia o título. É isso que distingue um riven de um mod comum.
- **Stats**: de 2 a 4 linhas no formato `<sinal><número><%> <nome>`. O número aceita vírgula ou ponto. Stats de facção aparecem como multiplicador (`x1,05` vale +0,05).
- **Rank**: vem do custo do mod no canto do card (10 no rank 0, 18 no rank 8). Quando o OCR não lê o custo, o avaliador deduz o rank, tentando primeiro 8 e depois 0, que é como quase todo riven está. Ranks intermediários só são reconhecidos quando o custo é lido.
- **Sinal**: quando o OCR perde o `-` de uma maldição, o avaliador testa as duas hipóteses e fica com a coerente.
- **Card em destaque**: havendo mais de um card legível, vale o de texto maior. Na tela de reroll, o card antigo fica apagado e normalmente não é lido.

## De onde vêm os dados

Tudo vem de `api.warframestat.us` (dados WFCD, extraídos dos arquivos públicos do jogo), com cache em disco de 24 horas:

- `/weapons`: nome, categoria, tipo e **disposição** (`omegaAttenuation`) de cada arma.
- `/mods/search/riven`: para cada tipo de riven, os stats possíveis, com o **valor-base por rank** e o **texto que o jogo exibe** (`locTag`, por exemplo `|val|% Critical Chance`).

O tipo de riven de cada arma é deduzido das categorias do WFCD:

| Categoria / tipo no WFCD | Tabela de riven usada |
| --- | --- |
| Primary, tipo Shotgun | Shotgun Riven Mod |
| Primary, demais tipos (Rifle, Bow, Sniper, Launcher) | Rifle Riven Mod |
| Secondary | Pistol Riven Mod |
| Melee | Melee Riven Mod |
| Melee, tipo Zaw Component | Zaw Riven Mod (valores iguais aos de Melee) |
| Arch-Gun | Archgun Riven Mod |

Kitguns e armas de companheiros não aparecem em `/weapons` e por isso não são avaliados. Amps e arch-melee não têm riven.

## Range de um stat

Para cada stat do card:

```
média   = base × 10 × (rank + 1) × disposição × multiplicador
mínimo  = média × 0,9
máximo  = média × 1,1
```

- **base**: valor-base por rank do stat para o tipo de riven da arma (do WFCD). Em stats percentuais é multiplicado por 100.
- **rank**: de 0 a 8. No rank máximo, `10 × (rank + 1) = 90`.
- **disposição**: a oficial da arma cujo nome está no card, ou a deduzida do próprio card quando a oficial não é compatível (ver "Descoberta com rivens reais").
- **multiplicador**: depende de quantos bônus e maldições o riven tem.

| Bônus | Maldições | Multiplicador dos bônus | Multiplicador da maldição |
| --- | --- | --- | --- |
| 2 | 0 | 0,99 | (não há) |
| 2 | 1 | 1,2375 | 0,495 |
| 3 | 0 | 0,75 | (não há) |
| 3 | 1 | 0,9375 | 0,75 |

Exemplo: Critical Chance em um riven de Braton (rifle, base 1,6666% por rank, disposição 1,35), rank 8, com 2 bônus e nenhuma maldição:

```
média  = 1,6666 × 90 × 1,35 × 0,99 = 200,5%
range  = 180,4% a 220,5%
```

### Bônus ou maldição

Um stat é bônus quando aparece com o sinal "bom" e maldição quando aparece com o sinal oposto. O sinal bom vem dos dados: é o sinal do valor-base, invertido quando o WFCD marca `reverseValueSymbol`. Na prática:

- Critical Chance, Damage, Multishot etc.: bônus é `+`.
- Weapon Recoil: bônus é `-` (base negativa).
- Ammo Efficiency: bônus é `+` (base negativa com sinal invertido).

## Nota

Nota por stat, de 0 a 100, é a posição do valor dentro do range:

```
bônus:     nota = (valor − mínimo) / (máximo − mínimo) × 100
maldição:  nota = (máximo − valor) / (máximo − mínimo) × 100
```

Os valores entram em módulo. Para bônus, 100 é o maior valor possível. Para maldição, 100 é a **menor** penalidade possível. A nota é limitada entre 0 e 100.

**Nota geral** = média simples das notas dos stats.

Se não existir nenhuma combinação de rank, sinais e disposição que explique os valores, o painel mostra "valores não batem com nenhum roll possível". Isso normalmente indica erro de leitura do OCR.

### O que a nota não mede

A nota mede só a **qualidade do roll** dentro do que era possível. Ela não diz se os stats são bons para a arma: um riven com nota 100 em Zoom e Ammo Maximum continua sendo ruim.

## Suposições em aberto

1. **Qual disposição a tela usa** para exibir os valores: ver "Descoberta com rivens reais". É a pendência principal.
2. **Os multiplicadores e o intervalo de ±10%** são conhecimento da comunidade (wiki do Warframe) e não estão nos dados do WFCD. Os quatro cards reais são coerentes com eles (existe uma disposição única que explica todos), mas isso não os confirma isoladamente.
3. **Arredondamento**: o Burston real mostra `x1,05` onde a conta dá entre 1,057 e 1,070 com disposição 1,35, o que sugere que o jogo trunca em vez de arredondar. A folga usada é 0,06 (0,01 em valores abaixo de 1).
4. **Stats com dois valores** nos dados (ex.: Critical Chance de melee, "x2 for Heavy Attacks"): só o primeiro valor é usado.
5. **Só foram vistos rivens de rifle.** Faltam prints de shotgun, pistola e corpo a corpo, e de um riven com maldição de facção (`x0,..`).
