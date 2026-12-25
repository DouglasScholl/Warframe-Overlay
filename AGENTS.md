# AGENTS.md

Instruções para agentes de código que trabalham no WF Overlay, um overlay passivo para Warframe (Windows, Python 3.12, PySide6).

A fonte da verdade é [docs/REGRAS.md](docs/REGRAS.md). Leia antes de qualquer tarefa. Em caso de conflito, aquele documento vence.

## Regras inegociáveis

O programa só OBSERVA o jogo. Se a tarefa exigir violar uma regra, pare e explique. Não implemente.

1. Nunca ler a memória do jogo, injetar DLL ou usar hooks.
2. Nunca interceptar tráfego de rede do jogo.
3. Nunca enviar input ao jogo (teclado, mouse, macro).
4. EE.log: abrir somente leitura, nunca escrever, nunca manter lock.
5. Só APIs públicas: warframestat.us, warframe.market (máx. ~3 req/s), dados WFCD. GitHub só para o atualizador (último Release; sozinho 1x por dia, desligável, ou quando o jogador pedir).
6. Processamento local. Nada do jogador sai da máquina além de consultas públicas.
7. Todo teste roda primeiro em conta de teste, nunca na conta principal.
8. Sem aval oficial da Digital Extremes: o README deve manter esse aviso.

## Decisões (não mude por conta própria)

Se algo pedir mudança, avise e espere a decisão.

- Stack: Python 3.12 + PySide6, `mss` para captura, RapidOCR para OCR (Tesseract como alternativa).
- Jogo em inglês. Regiões como frações da tela (0 a 1) em config, calibradas em 1440x900 (16:10); nas outras, a escala é automática, o jogador pode escolher a resolução numa lista e, só se precisar, calibra pela bandeja (um perfil por tamanho de janela).
- Janela borderless ou windowed.
- Leitura de tela 2 a 3 vezes por segundo, só reprocessa quando a imagem muda.
- Gatilho do riven: automático ao detectar riven na tela.
- Mapa atual: EE.log somente leitura; plano B: OCR do nome da missão ou escolha manual.
- Tabela de drops: JSON do WFCD (drops.warframestat.us).
- Imagens dos itens: WFCD (cdn.warframestat.us), com cache em disco; nunca no repositório.
- Visual: Órbita. Antes de mexer em `ui/`, leia [docs/VISUAL.md](docs/VISUAL.md).

## Escopo do MVP

Avaliador de riven, preço no warframe.market, drops do mapa atual, ciclos do mundo e Baro Ki'Teer. O resto fica para depois.

Depois do MVP entraram, a pedido do dono do projeto: fendas do Void, avisos no canto da tela, preço típico das vendas, comparação entre vender e trocar por ducats, lista de desejos (que avisa de relíquias, Baro, Varzia, invasões e alertas), a janela "Hoje no Warframe", a de saúde do overlay e o passo a passo da primeira abertura (2026-12-25).

## Arquitetura

Três fontes de leitura (tela, EE.log, APIs públicas) alimentam os módulos do core; cada módulo vira um painel na interface. A interface só exibe: não faz OCR nem chamadas de rede. Nenhum dado volta para o jogo.

## Estilo

- Código simples e tipado, módulos pequenos, poucas dependências.
- Testes para parsers.
- Nunca invente formatos (ex.: linhas do EE.log, layout de cards). Se faltar amostra real, peça.
- Regex do EE.log deve ser configurável.

## Entrega

Ao terminar uma tarefa, informe: o que mudou, como rodar, o que ficou pendente.

Atualize o [README.md](README.md) quando a mudança alterar o que o usuário vê ou faz.
