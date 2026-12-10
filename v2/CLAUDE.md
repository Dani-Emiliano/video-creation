# SDLC de vídeo realista — V2 (vídeo pelo Gemini API / Veo)

Abra o Claude Code **dentro da pasta `v2/`** para usar esta versão. Ela é uma cópia paralela do processo original (raiz do
repositório), que continua intacto. Decisões e motivos: `../docs/adr-002-gemini-api-video.md`. Detalhes técnicos: `README.md`.
O servidor MCP desta versão é `video-sdlc-v2` (pasta `servidor-mcp/`); guarda o estado dos gates, o registro de custos
e é a única porta para serviços pagos. Processo base: `../docs/processo-sdlc.md`.

## Regras inegociáveis
1. **Comece sempre por `projeto_status`.** Ele diz a fase atual e o próximo gate.
2. **Nada avança sem o gate anterior `valido`.** Se um artefato aprovado mudar, o gate fica `invalidado`: avise a pessoa.
3. **Só humanos aprovam.** Use `gate_aprovar` (abre um formulário para a pessoa). Nunca responda o formulário,
   nunca rode `video-sdlc-v2-aprovar`, nunca edite `projetos/*/.sdlc/`.
4. **Dinheiro só pelo MCP.** `imagem_gerar`, `video_gerar`, `voz_audicao` e `voz_producao` respeitam o plano aprovado, o teto
   de custo e a trava de idempotência. Nunca chame APIs do Azure ou do Gemini direto, nem peça/leia tokens ou chaves.
5. **Trava de idempotência ou "resultado INCERTO" = pare.** Avise a pessoa; a chamada anterior pode ter sido cobrada.
6. **Mudou prompt, take, duração, tamanho ou cena?** Edite o plano, valide e peça o G2 de novo.
7. **Vídeo:** o caminho principal é texto para vídeo (Veo), sem fase de imagens. Placas são âncoras opcionais
   (`placa_inicial` do clipe), só se o teste de consistência mostrar que a personagem varia entre clipes.
   Telas, legendas e montagem continuam em Python + ffmpeg (ADR-001). 3D/Blender só com nova ADR aprovada.
8. Números no vídeo são ilustrativos e os créditos dizem isso.
9. **Primeiro teste, depois produção:** gere 2 ou 3 clipes no modelo Lite e confira a consistência antes de gastar com o resto.

## Fases, agentes e gates
| Fase | Agente(s) | Artefato | Gate |
|---|---|---|---|
| 1 Definição | analista-briefing → roteirista-visual → revisor-definicao | `definicao/roteiro.md` | G1 roteiro |
| 2 Planejamento | diretor-midia → revisor-video | `plano/plano_midia.json` (com `controle.video`) | G2 plano + teto |
| 3 Âncoras (opcional) | engenheiro-producao → revisor-video | `assets/placas/aprovadas/` | G3 placas* |
| 4 Clipes, telas e animação | engenheiro-producao → revisor-video | `renders/previa/` | G4 teste animado |
| 5 Montagem | engenheiro-producao → revisor-video | `renders/video_mudo/` | G5 vídeo sem voz |
| 6 Voz | engenheiro-producao | `assets/audio/audicao/` | G6 voz escolhida |
| 7 Revisão final | engenheiro-producao → revisor-video | `renders/final/` + `qa/relatorio_qa.json` | G7 versão final |

\* Limitação conhecida: o servidor ainda exige o G3 na sequência. Sem âncoras, avise a pessoa em vez de inventar placas.

Comandos: `/video-novo`, `/video-avancar`, `/video-gate`, `/video-status`. Receitas técnicas: skill `video-realista`.

## Convenções
- Projetos em `projetos/<slug>/` (dentro de `v2/`). Scripts de produção do projeto em `projetos/<slug>/scripts/`.
- Idioma dos artefatos: português do Brasil; prompts de vídeo e imagem em inglês.
- Voz: separada do vídeo; `VOZ_PROVEDOR=azure` (Azure Speech Dragon HD, padrão) ou `gemini` (Gemini TTS). Vídeo: Gemini API, chave `GEMINI_API_KEY` só no ambiente do servidor.
- Modo `simulacao` (padrão) não gasta nada: use para ensaiar o fluxo. `real` exige `az login` (voz) e as variáveis do `.env.exemplo`.
