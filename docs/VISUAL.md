# Visual: Órbita

Regras da aparência do WF Overlay, escolhidas em 2026-12-25 entre três propostas. Valem para toda tela nova ou alterada. Mudar uma regra é decisão do dono do projeto.

**A ideia:** sem moldura, e tudo que tem tempo é um anel. O jogador bate o olho no meio da luta e entende sem ler.

## Regras

1. **O círculo é a única forma.** Ele mostra quanto falta (anel), quanto vale (círculo cheio) ou qual a nota (número dentro). Nas janelas, campos e botões são cápsulas. Nada de cartões, caixas ou bordas coloridas.
2. **Em missão não há painel.** O texto fica direto sobre a borda da tela, que só escurece atrás do conteúdo, com passagem suave. O jogador escolhe quanto escurece, até nada (2026-12-25); por isso texto, anéis e ícones têm um contorno escuro fino, sempre igual, que os mantém visíveis em cena clara. O centro da tela é do jogo.
3. **Preto e branco.** A única cor é a brasa, e ela só avisa: está acabando, atrapalha ou deu errado. Se não é aviso, não tem cor.
4. **Branco cheio é o escolhido.** A recompensa mais valiosa, a linha sob o mouse, o botão principal, a opção ligada. Um destaque por lista.
5. **O número vem primeiro**, grande e fino. Nome e detalhe ficam ao lado, menores.
6. **Nada abaixo de 14 px em 1080p.** Em missão, tudo acompanha a altura do jogo; nas janelas, a do monitor. O mínimo vale para o tamanho normal: o jogador pode reduzir o que vê em missão até 60%.
7. **Ícone só quando ajuda a reconhecer.** Um traço só, de 1.6 numa grade de 24. Sem emoji.
8. **Foto do item só onde se escolhe ou se procura** um item: Codex, Market e recursos do mapa.
9. **Frase curta e comum**, com maiúscula só no começo. Nada de TÍTULOS EM CAIXA ALTA. O erro diz o que houve e, se der, o que fazer.
10. **Nada pisca nem se mexe sozinho.** O anel anda porque o tempo passa.

## Cores

| Nome | Valor | Uso |
| --- | --- | --- |
| Vazio | `#0d0f10` | Fundo das janelas, texto sobre branco |
| Campo | `#24282a` | Busca, listas de escolha, linha selecionada de tabela |
| Linha | `#34393b` | Separador e trilho de barra |
| Luz | `#ffffff` | Texto, anel e o que está escolhido |
| Névoa | `#c3c8ca` | Texto secundário em missão |
| Cinza | `#aeb4b6` | Texto secundário nas janelas |
| Brasa | `#ff9a6b` | Aviso |

## Letras

[Saira](https://github.com/Omnibus-Type/Saira) (licença OFL), embutida em `ui/assets/fonts` em três pesos: fina para números e títulos, normal para texto, média para nomes e botões. Para gerar de novo: `tools/build_fonts.py`.

| Uso em 1080p | Tamanho |
| --- | --- |
| Valor de buff | 27 fina |
| Título de janela, tempo de ciclo | 25 fina |
| Título de seção | 19 fina |
| Nome de buff | 18 média |
| Texto de janela | 16 |
| Detalhe | 15 |

## Lugar em missão

- Esquerda, abaixo do objetivo: buffs. Nas telas de menu: riven e preço.
- Direita, entre o esquadrão e a arma: recursos em missão ou fendas fora dela, ciclos e Baro.
- Canto superior direito, logo abaixo dos 9%: um aviso por vez, por 8 segundos. Aparece e some sem animação. Não usa a brasa, porque é notícia e não problema, e divide o escurecido com a coluna de baixo.
- Embaixo de cada recompensa de relíquia: o menor preço no círculo e, em cápsulas, os ducats e por quanto a peça costuma sair. A estrela dentro do círculo é a da lista de desejos.
- Nada, nem o escurecido, entra nos 9% do alto da tela, onde o leitor procura os buffs e o nome da tela.

## Marca

Um planeta branco com a sua órbita, sobre um disco escuro com aro fino, escolhida em 2026-12-25 entre seis propostas. O aro existe para o disco não sumir no papel de parede escuro. É a mesma no executável, no atalho, na bandeja, nas janelas, no instalador e na capa do README. Até 24 px o traço engrossa e o vão entre o planeta e o anel abre. Nada da arte da Digital Extremes.

## No código

| Arquivo | O que tem |
| --- | --- |
| `ui/theme.py` | Cores, letras, escala e o estilo das janelas. Cor e tamanho novos entram aqui |
| `ui/icons.py` | Os ícones |
| `ui/tray.py` | A marca, na bandeja e em todo o resto |
| `ui/hud.py` | As peças em missão: anel, linha, nota, preço, aviso, e o contorno delas |
| `ui/panels.py` | O que cada painel mostra, montado com essas peças |
| `ui/window.py` | A janela padrão, a busca, as listas e os controles |

`tests/test_visual.py` confere o que dá para conferir sozinho: cores, tamanho mínimo, fontes e se as colunas cabem na tela.

As fotos são da Digital Extremes, servidas pelo WFCD. Elas não vão no programa nem no repositório: o overlay baixa a que precisa e guarda no computador do jogador.
