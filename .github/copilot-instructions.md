<!-- GERADO por scripts/replicar_copilot.py a partir de CLAUDE.md. Não edite aqui. -->
# SDLC de vídeo realista

Este repositório produz vídeos curtos realistas (fotos geradas por IA + telas compostas + animação 2,5D +
locução) com um processo de 7 fases e 7 gates de aprovação humana. O processo completo está em
`docs/processo-sdlc.md`. O servidor MCP `video-sdlc` (pasta `servidor-mcp/`) guarda o estado dos gates,
o registro de custos e é a única porta para serviços pagos.

## Regras inegociáveis
1. **Comece sempre por `projeto_status`.** Ele diz a fase atual e o próximo gate.
2. **Nada avança sem o gate anterior `valido`.** Se um artefato aprovado mudar, o gate fica `invalidado`: avise a pessoa.
3. **Só humanos aprovam.** Use `gate_aprovar` (abre um formulário para a pessoa). Nunca responda o formulário,
   nunca rode `video-sdlc-aprovar`, nunca edite `projetos/*/.sdlc/`.
4. **Dinheiro só pelo MCP.** `imagem_gerar`, `imagens_gerar_lote`, `voz_audicao` e `voz_producao` respeitam o plano aprovado, o teto de custo
   e a trava de idempotência. Nunca chame APIs do Azure direto nem peça/leia tokens ou chaves.
5. **Trava de idempotência = pare.** Avise a pessoa; a chamada anterior pode ter sido cobrada.
   Vale para o lote: se `imagens_gerar_lote` devolver `travada`, não tente as `restantes` antes de a pessoa conferir.
6. **Mudou prompt, take, tamanho ou cena?** Edite o plano, valide e peça o G2 de novo.
7. **Animação 2,5D em Python + ffmpeg** é o padrão (ADR-001). 3D/Blender só com nova ADR aprovada.
8. Números no vídeo são ilustrativos e os créditos dizem isso.

## Fases, agentes e gates
| Fase | Agente(s) | Artefato | Gate |
|---|---|---|---|
| 1 Definição | analista-briefing → roteirista-visual → revisor-definicao | `definicao/roteiro.md` | G1 roteiro |
| 2 Planejamento | diretor-midia → revisor-video | `plano/plano_midia.json` | G2 plano + teto |
| 3 Imagens | engenheiro-producao → revisor-video | `assets/placas/aprovadas/` | G3 placas |
| 4 Telas e animação | engenheiro-producao → revisor-video | `renders/previa/` | G4 teste animado |
| 5 Montagem | engenheiro-producao → revisor-video | `renders/video_mudo/` | G5 vídeo sem voz |
| 6 Voz | engenheiro-producao | `assets/audio/audicao/` | G6 voz escolhida |
| 7 Revisão final | engenheiro-producao → revisor-video | `renders/final/` + `qa/relatorio_qa.json` | G7 versão final |

Prompts (digite `/` no chat do Copilot): `/video-novo`, `/video-avancar`, `/video-gate`, `/video-status`. Receitas técnicas: skill `video-realista` (.github/skills).

## Convenções
- Projetos em `projetos/<slug>/`. Scripts de produção do projeto em `projetos/<slug>/scripts/`.
- Idioma dos artefatos: português do Brasil; prompts de imagem em inglês.
- Modo `simulacao` (padrão) não gasta nada: use para ensaiar o fluxo. `real` exige `az login` e as variáveis do `.env.exemplo`.
