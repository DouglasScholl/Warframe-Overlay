# Avaliador de riven: dados e fórmula da nota

Implementado em `core/riven.py` e `core/riven_data.py`.

## Estado

| Parte | Situação |
| --- | --- |
| Dados (armas que aceitam riven, valores-base e nomes dos stats) | Pronto, vindo do WFCD |
| Ler o card na tela (arma, stats, sinal, rank) | Pronto e testado com 4 cards de prints reais (1440x900, inglês) |
| Gatilho automático sem repetição | Pronto e ligado no `main.py` |
| Cálculo de range e nota | Pronto e **conferido com os 4 cards reais** |

## Disposição de riven não existe mais

O Hotfix 44.1.3 (22 de outubro de 2026) aposentou a disposição por arma. Todo riven passou a usar o mesmo multiplicador, equivalente à antiga disposição **1,2**. Por isso o avaliador usa a constante `RIVEN_MULTIPLIER = 1.2` e o range depende só do tipo de riven (rifle, shotgun, pistola, corpo a corpo, arch-gun), do rank e do número de bônus e maldições.

Isso foi confirmado de duas formas:

- Pelas notas do hotfix e pela cobertura da comunidade.
- Pelos dados: quatro cards reais de três armas com antigas disposições bem diferentes (Burston 1,45, Torid 1,30, Nataruk 0,65) só são explicados por um multiplicador entre 1,20 e 1,23, e todos cabem nos ranges com 1,2.

As APIs públicas (WFCD e warframe.market) ainda devolvem a disposição antiga de cada arma. Esse valor é ignorado; o campo só serve para saber se a arma aceita riven.

## Como o card é lido

Implementado em `core/riven_card.py`, a partir das linhas do OCR da região `riven` da config.

- **Título**: `<Arma> <sufixo>`, em uma ou duas linhas, logo acima dos stats. A arma é o nome conhecido mais longo que inicia o título. É isso que distingue um riven de um mod comum.
- **Stats**: de 2 a 4 linhas no formato `<sinal><número><%> <nome>`. O número aceita vírgula ou ponto. Stats de facção aparecem como multiplicador (`x1,05` vale +0,05).
- **Rank**: vem do custo do mod no canto do card (10 no rank 0, 18 no rank 8). Quando o OCR não lê o custo, o avaliador deduz o rank pelo próprio valor dos stats, tentando primeiro 8 e depois 0, que é como quase todo riven está.
- **Sinal**: quando o OCR perde o `-` de uma maldição, o avaliador testa as duas hipóteses e fica com a coerente.
- **Dois cards**: na tela de reroll ficam o card selecionado (no centro, texto maior) e o outro (apagado, ao lado). Os dois são lidos e o painel mostra a nota de cada um e qual é o melhor roll. "Melhor" aqui é só a maior nota média: não considera se os stats servem para a arma.
- **Nomes curtos de arma**: existe uma arma chamada "Bo", e o fim de "Fire Rate (x2 for Bows)" era lido como um riven dela. Nomes de até 3 letras só valem como palavra inteira.

## De onde vêm os dados

Tudo vem de `api.warframestat.us` (dados WFCD, extraídos dos arquivos públicos do jogo), com cache em disco de 24 horas:

- `/weapons`: nome, categoria e tipo de cada arma.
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
média   = base × 10 × (rank + 1) × 1,2 × multiplicador
mínimo  = média × 0,9
máximo  = média × 1,1
```

- **base**: valor-base por rank do stat para o tipo de riven da arma (do WFCD). Em stats percentuais é multiplicado por 100.
- **rank**: de 0 a 8. No rank máximo, `10 × (rank + 1) = 90`.
- **1,2**: o multiplicador único que substituiu a disposição.
- **multiplicador**: depende de quantos bônus e maldições o riven tem.

| Bônus | Maldições | Multiplicador dos bônus | Multiplicador da maldição |
| --- | --- | --- | --- |
| 2 | 0 | 0,99 | (não há) |
| 2 | 1 | 1,2375 | 0,495 |
| 3 | 0 | 0,75 | (não há) |
| 3 | 1 | 0,9375 | 0,75 |

Exemplo: Critical Chance em um riven de rifle (base 1,6666% por rank), rank 8, com 2 bônus e nenhuma maldição:

```
média  = 1,6666 × 90 × 1,2 × 0,99 = 178,2%
range  = 160,4% a 196,0%
```

O Nataruk real dos prints tem +178,1%: quase exatamente na média.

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

Se não existir nenhuma combinação de rank e sinais em que os valores caibam nos ranges, o painel mostra "valores não batem com nenhum roll possível". Isso normalmente indica erro de leitura do OCR.

### O que a nota não mede

A nota mede só a **qualidade do roll** dentro do que era possível. Ela não diz se os stats são bons para a arma: um riven com nota 100 em Zoom e Ammo Maximum continua sendo ruim.

## Conferência com os cards reais

| Card | Stats (valor e range calculado) |
| --- | --- |
| Burston, rank 0, 3 bônus + 1 maldição | x1,05 Infested (0,05 a 0,06) · +11,8% Heat (10,1 a 12,4) · +6,3% Ammo Maximum (5,6 a 6,9) · +9,9% Recoil (8,1 a 9,9) |
| Torid, rank 8, 3 bônus + 1 maldição | +71,1% Fire Rate (60,8 a 74,3) · +147% Critical Damage (121,5 a 148,5) · +169,3% Critical Chance (151,9 a 185,6) · -41,5% Ammo Maximum (40,5 a 49,4) |
| Torid, rank 8, 2 bônus | +102,9% Multishot (96,2 a 117,6) · +119,7% Status Duration (106,9 a 130,7) |
| Nataruk, rank 8, 2 bônus | +101,2% Multishot (96,2 a 117,6) · +178,1% Critical Chance (160,4 a 196,0) |

Todos os 12 stats caem dentro do range. Dois deles ficam exatamente na borda (o recuo do Burston no máximo e o Critical Damage do Torid perto do máximo), o que é um bom sinal de que as constantes estão certas.

## Suposições em aberto

1. **Os multiplicadores por número de bônus e maldições e o intervalo de ±10%** vêm da wiki do Warframe, não dos dados do WFCD. Os cards reais são coerentes com eles, mas só cobrem as combinações 2+0 e 3+1; faltam exemplos de 2+1 e 3+0.
2. **Arredondamento**: a folga usada é 0,06 (0,01 em valores abaixo de 1).
3. **Stats com dois valores** nos dados (ex.: Critical Chance de melee, "x2 for Heavy Attacks"): só o primeiro valor é usado.
4. **Só foram vistos rivens de rifle.** Faltam prints de shotgun, pistola e corpo a corpo, e de um riven com maldição de facção (`x0,..`).
5. **Rank intermediário sem o custo lido**: o avaliador testa os ranks em ordem (8, 0, depois os demais) e fica com o primeiro em que os valores cabem. Ranks vizinhos têm ranges que se sobrepõem um pouco, então pode haver engano; por isso o painel marca "(deduzido)".


## Comparação de dois rolls (tela de reroll)

A nota de cada stat (0 a 100) mede só a **sorte**: onde o número caiu dentro do range possível. Ela não diz se o stat presta para a arma. Comparar pela média das notas levava a absurdos: um Zoom perto do máximo ganhava de um Critical Damage mediano (caso real com o Torid, 2026-11-15).

Por isso a comparação (`core/riven_value.py`) usa primeiro a **utilidade**:

- cada bônus tem um peso: 3 = muito útil (Critical Chance, Critical Damage, Multishot, Damage, elementos básicos), 2 = útil (Fire Rate, Status Chance, Slash, Range, Initial Combo), 1 = pouco (facção, Punch Through, magazine, recarga...) e 0 = inútil (Zoom, Recoil, Projectile Speed, Ammo Maximum, Impact...);
- cada maldição desconta o quanto atrapalha: 3 para as que cortam dano (Critical Chance/Damage, Multishot, Damage), 2 para Fire Rate, 1 para outras, e 0 para as inofensivas (Zoom, Recoil, munição...);
- o riven com maior soma ganha; se empatar, ganha o de roll melhor.

A tabela é uma regra geral, não dado oficial: armas específicas podem fugir dela (uma arma de status vive de Status Chance, por exemplo). No painel, stats inúteis aparecem apagados e maldições inofensivas não ficam em vermelho.
