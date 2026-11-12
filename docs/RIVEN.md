# Avaliador de riven: dados e fórmula da nota

Implementado em `core/riven.py` e `core/riven_data.py`.

## Estado

| Parte | Situação |
| --- | --- |
| Dados (disposição das armas, valores-base e nomes dos stats) | Pronto, vindo do WFCD |
| Cálculo de range e nota | Pronto, **ainda não conferido contra um riven real** |
| Gatilho automático sem repetição (`RivenTrigger`) | Pronto |
| Detectar o card na tela e extrair arma, stats e rank do OCR | **Pendente: precisa de prints reais em 1440x900** |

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
- **disposição**: a da arma cujo nome está no card.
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

Se algum valor cair fora do range (com tolerância de 0,06 pelo arredondamento do card), o stat é marcado como "fora do range". Isso normalmente indica erro de OCR, rank lido errado ou arma errada, e a nota não deve ser levada a sério.

### O que a nota não mede

A nota mede só a **qualidade do roll** dentro do que era possível. Ela não diz se os stats são bons para a arma: um riven com nota 100 em Zoom e Ammo Maximum continua sendo ruim.

## Suposições a validar com rivens reais

1. **Os multiplicadores e o intervalo de ±10%** são conhecimento da comunidade (wiki do Warframe). Eles não estão nos dados do WFCD e não foram conferidos nesta implementação. O teste é simples: os valores de um riven real precisam cair dentro do range calculado.
2. **Disposição usada**: a da arma com o nome exato do card. Um riven vale para todas as variantes (Braton, Braton Prime, ...), e cada variante tem a sua disposição; falta confirmar qual delas o card usa para mostrar os valores.
3. **Faction damage** ("Damage to Grineer" etc.): o template do jogo é `|val| Damage to ...`, sem `%`. Falta ver em um card real como esse valor é exibido para convertê-lo.
4. **Stats com dois valores** nos dados (ex.: Critical Chance de melee, "x2 for Heavy Attacks"): só o primeiro valor é usado.
5. **Nomes dos stats**: vêm do `locTag` com o ícone removido. Falta confirmar que o card mostra exatamente esse texto (por exemplo, se "Fire Rate (x2 for Bows)" aparece com os parênteses).
