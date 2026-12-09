---
description: "Prepara o pacote de revisão de um gate e pede a aprovação humana"
agent: coordenador-video
argument-hint: "<slug> <G1..G7>"
---
<!-- GERADO por scripts/replicar_copilot.py a partir de .claude/commands/video-gate.md. Não edite aqui. -->
Argumentos: ${input:argumentos:<slug> <G1..G7>}

1. `gate_situacao` para o gate pedido. Se faltar pré-requisito ou artefato, explique o que falta e pare.
2. Monte um resumo curto para a pessoa: artefato e caminho, o que mudou desde a última versão, o parecer mais recente
   do revisor (riscos e recomendações), custo acumulado e, no G2, custo estimado × teto.
3. Mostre o resumo e chame `gate_aprovar` com ele em `resumo_para_aprovador`. A pessoa responde no formulário.
4. Se o formulário não abrir, mostre o comando `video-sdlc-aprovar` devolvido para a pessoa rodar no terminal dela. Não rode você.
5. Se reprovado, liste os ajustes pedidos e proponha o próximo passo.
