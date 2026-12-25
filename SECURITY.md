# Segurança

## Qual versão recebe correção

Só a [última publicada](../../releases/latest). O overlay avisa quando há uma nova.

## Achou uma falha?

As issues deste projeto são públicas. Se a falha puder ser usada contra outros jogadores, [abra uma issue](../../issues/new) dizendo só que encontrou um problema de segurança e em que parte do programa, sem explicar como explorá-lo. Combinamos por lá uma forma reservada de receber os detalhes.

Nunca publique senha, e-mail, token, nick ou `EE.log` completo.

## O que conta como falha

- Qualquer coisa que faça o overlay tocar no jogo: memória, injeção, rede, teclas ou arquivos. As regras estão em [docs/REGRAS.md](docs/REGRAS.md).
- O atualizador aceitar um instalador que não seja o publicado neste repositório.
- Algum dado do jogador sair do computador além das consultas públicas descritas no [README](README.md#seguranca).

## Baixe só daqui

O instalador oficial sai apenas na página de [Releases](../../releases) deste repositório, montado pelo GitHub a partir do código público. Cada arquivo mostra o SHA-256 ao lado, e o atualizador confere esse número antes de instalar.
