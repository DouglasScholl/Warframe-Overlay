# WF Overlay: Projeto e Regras

## Visão e escopo

O WF Overlay é um overlay passivo para Warframe: lê a tela e dados públicos, e nunca interage com o jogo. O MVP tem cinco módulos:

- Avaliador de roll de riven, disparado automaticamente quando um riven aparece na tela
- Preço no warframe.market ao passar o mouse sobre um item dropado de relíquia ou do inventário
- Drops do mapa atual
- Ciclos do mundo
- Baro Ki'Teer

O que não está nessa lista fica para depois do MVP.

Depois do MVP entraram, a pedido do dono do projeto: fendas do Void, avisos no canto da tela, preço típico das vendas, comparação entre vender e trocar por ducats, lista de desejos (que avisa de relíquias, Baro, Varzia, invasões e alertas), a janela "Hoje no Warframe", a de saúde do overlay e o passo a passo da primeira abertura (2026-12-25).

## Regras inegociáveis

O overlay só olha e nunca toca no jogo. Se uma tarefa exigir quebrar qualquer regra abaixo, pare e avise, não implemente.

1. Proibido ler a memória do jogo, injetar DLL ou usar hooks.
2. Proibido interceptar tráfego de rede do jogo.
3. Proibido enviar input ao jogo: sem macros, cliques ou teclas automáticas.
4. O EE.log é aberto somente para leitura, sem escrever e sem manter lock no arquivo.
5. Só APIs públicas: warframestat.us, warframe.market (respeitar o limite de cerca de 3 requisições por segundo) e dados da comunidade (WFCD). Exceção única: o GitHub, só para ver se há versão nova do próprio overlay (último Release público; sozinho no máximo uma vez por dia, desligável, e também quando o jogador pedir pelo menu, decidido em 2026-12-24) e baixar o instalador quando o jogador pedir.
6. Todo processamento é local. Nada do jogador sai da máquina além das consultas públicas.
7. Todo teste roda primeiro em conta de teste, nunca na conta principal.
8. O projeto não tem aval oficial da Digital Extremes: uso é por conta e risco, e o README deve dizer isso.

## Decisões tomadas

As decisões abaixo valem para todo o projeto. Não mude nenhuma por conta própria: se algo pedir mudança, avise e espere a decisão.

| Tema | Decisão |
| --- | --- |
| Stack | Python 3.12 com PySide6 (leve, overlay transparente e click-through) |
| Captura de tela | mss, por regiões em fração da tela (0 a 1) |
| OCR | RapidOCR; Tesseract como alternativa |
| Gatilho do riven | Automático ao detectar riven na tela |
| Frequência de leitura | 2 a 3 vezes por segundo, só reprocessa quando a imagem muda |
| Resolução base | Calibração em 1440x900 (16:10), o monitor de uso, decidido em 2026-11-12; regiões em fração da tela. Outras resoluções: escala automática, resolução escolhida em lista (pedido de 2026-12-25) e, só quando necessário, calibração manual pelo jogador, um perfil por tamanho de janela, decidido em 2026-12-24; as regiões padrão nelas ficam como não verificadas |
| Idioma do jogo | Inglês |
| Modo de janela | Borderless ou windowed (fullscreen exclusivo bloqueia o overlay) |
| Mapa atual | EE.log somente leitura; plano B: OCR do nome da missão ou escolha manual |
| Tabela de drops | JSON do WFCD em drops.warframestat.us (a tabela da DE já convertida), decidido em 2026-11-12 |
| Imagens dos itens | Do WFCD (cdn.warframestat.us), baixadas uma vez e guardadas em disco; nunca no repositório nem no instalador, decidido em 2026-12-25 |
| Fendas e avisos | Fazem parte do overlay. Usam a mesma consulta dos ciclos, sem pedido novo à API. O aviso aparece no canto superior direito por alguns segundos, decidido em 2026-12-25 |
| Hoje no Warframe | Sortie, Archon, Nightwave e Steel Path vêm da mesma consulta dos ciclos. O jogador marca à mão o que fez: o overlay não tenta descobrir pelo jogo. As marcas ficam só na máquina, decidido em 2026-12-25 |
| Visual | Órbita: as regras estão em [VISUAL.md](VISUAL.md), decidido em 2026-12-25 |
| Ambiente de teste | Conta de teste, nunca a conta principal |

## Arquitetura e módulos

O overlay só exibe: três fontes de leitura (tela, EE.log e APIs públicas) alimentam os módulos do core, e cada módulo vira um painel ou uma janela na interface PySide6. Nenhum dado volta para o jogo, e a interface não faz OCR nem chamadas de rede.

| Módulo | Fonte de dados | Resultado no overlay |
| --- | --- | --- |
| Avaliador de riven | Tela do jogo (captura por região e OCR) | Nota do roll contra os ranges |
| Preço no market | Tela (item sob o cursor) e warframe.market | Menor preço de venda e por quanto costuma sair (vendas dos últimos 7 dias) |
| Ciclos, Baro, fendas, tarefas e avisos | warframestat.us | Ciclos do mundo, Baro, fendas do filtro, "Hoje no Warframe" e avisos com hora |
| Saúde do overlay | O que os outros módulos já sabem de si; nada novo é lido | O que funciona, o que falta e o que fazer |
| Mapa atual e drops | EE.log (somente leitura) e tabela de drops da DE, via JSON do WFCD | Drops do mapa atual |

## Riscos e zona cinza

O maior risco de banimento é qualquer coisa que leia a memória ou a rede do jogo, e isso está proibido. O EE.log é zona cinza: é lido por ferramentas conhecidas da comunidade, mas a Digital Extremes não endossa nenhuma ferramenta externa.

| Risco | Por quê | Mitigação |
| --- | --- | --- |
| Ban por leitura de memória | O EULA proíbe software que leia áreas de RAM do jogo | Regra 1; auditar o código contra as regras |
| Ban por ler o EE.log | Sem aval oficial; a DE diz que software externo é por conta e risco | Leitura somente leitura, conta de teste primeiro, plano B sem log |
| Formato do EE.log mudar | A DE já removeu dados do log antes (etapas de bounty) | Regex configurável e plano B por OCR ou escolha manual |
| OCR errar a fonte do jogo | Fonte estilizada, texto pequeno | Pré-processamento, testes com prints reais, trocar de motor se preciso |
| Overlay não aparecer | Fullscreen exclusivo bloqueia janelas por cima | Exigir borderless ou windowed |
| API de terceiros cair ou mudar | warframestat.us e warframe.market não são da DE | Cache, tratamento de erro, mensagem clara no overlay |

Fontes (resultados de busca, não lidos na íntegra): Third-Party Software and You (DE), fórum do Alecaframe, WarframeBountyChecker. Consulta feita em 2026-11-12.
