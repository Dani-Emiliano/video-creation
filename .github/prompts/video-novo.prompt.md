---
description: "Inicia um novo vídeo realista no SDLC (cria o projeto e conduz a Fase 1 até o pedido do Gate 1)"
agent: coordenador-video
argument-hint: "<slug> \"<título>\" [arquivos de referência]"
---
<!-- GERADO por scripts/replicar_copilot.py a partir de .claude/commands/video-novo.md. Não edite aqui. -->
Inicie um novo projeto de vídeo com os argumentos: ${input:argumentos:<slug> "<título>" [arquivos de referência]}

1. Crie o projeto com `projeto_criar` (pergunte duração, teto de custo e idiomas se não vierem; padrão 30 s, US$ 15, locução en-US, legenda pt-BR).
2. Faça à pessoa, numa única mensagem, as perguntas do briefing que os arquivos não respondem:
   público, mensagem central, quem executa o quê na história, o que não pode aparecer, marca/cores de equipamentos.
3. Com as respostas, delegue ao agente **analista-briefing** (subagente ou handoff) (passe slug, pedido, respostas e caminhos dos arquivos).
4. delegue ao agente **roteirista-visual** (subagente ou handoff) para escrever `definicao/roteiro.md`.
5. delegue ao agente **revisor-definicao** (subagente ou handoff). Se o veredito for "ajustar", volte ao roteirista com as recomendações (no máximo 2 voltas).
6. Mostre à pessoa a tabela de cenas e peça o **G1** com `gate_aprovar` (resumo: versão do roteiro, o que mudou, pontos do revisor).
