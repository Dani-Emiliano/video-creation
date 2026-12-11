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
4. **Dinheiro só pelo MCP.** `imagem_gerar`, `imagens_gerar_lote`, `video_gerar`, `voz_audicao` e `voz_producao` respeitam o plano aprovado, o teto
   de custo e a trava de idempotência. Nunca chame APIs do Azure ou do Gemini direto, nem peça/leia tokens ou chaves.
5. **Trava de idempotência ou "resultado INCERTO" = pare.** Avise a pessoa; a chamada anterior pode ter sido cobrada.
   Vale para o lote: se `imagens_gerar_lote` devolver `travada`, não tente as `restantes` antes de a pessoa conferir.
6. **Mudou prompt, take, duração, tamanho ou cena?** Edite o plano, valide e peça o G2 de novo.
7. **Vídeo:** três caminhos, escolhidos no plano (`controle.video.geracao`) e aprovados no G2 (ADR-003):
   `api` (o servidor gera pelo Veo com `video_gerar`, pago); `manual` (`video_pacote` entrega os prompts para a pessoa
   gerar no app de vídeo da assinatura, sem custo de API; ela salva os arquivos em `assets/clipes/brutos/<clipe>_t<take>.mp4`
   e `video_importar` confere); `placas` (`placas_pacote` entrega os prompts de IMAGEM para a pessoa gerar numa IA externa,
   como Copilot, ChatGPT ou Gemini; ela salva em `assets/placas/brutas/<placa>_t<take>.png`, `placas_importar` confere, o G3
   aprova, e o Python faz os clipes 2,5D e o vídeo; as legendas ganham gate próprio, o G5L). Nunca gere vídeo ou imagem
   por outro MCP ou API fora do `video-sdlc-v2`. Nos caminhos `api` e `manual`, placas são âncoras opcionais
   (`placa_inicial` do clipe), só se o teste de consistência mostrar que a personagem varia entre clipes.
   Telas, legendas e montagem continuam em Python + ffmpeg (ADR-001). 3D/Blender só com nova ADR aprovada.
8. Números no vídeo são ilustrativos e os créditos dizem isso.
9. **Primeiro teste, depois produção:** gere 2 ou 3 clipes no modelo Lite e confira a consistência antes de gastar com o resto.

## Fases, agentes e gates
| Fase | Agente(s) | Artefato | Gate |
|---|---|---|---|
| 1 Definição | analista-briefing → roteirista-visual → revisor-definicao | `definicao/roteiro.md` | G1 roteiro |
| 2 Planejamento | diretor-midia → revisor-video | `plano/plano_midia.json` (com `controle.video`) | G2 plano + teto |
| 3 Placas ou âncoras | engenheiro-producao → revisor-video | `assets/placas/aprovadas/` | G3 placas* |
| 4 Clipes, telas e animação | engenheiro-producao → revisor-video | `renders/previa/` + `assets/clipes/aprovados/` | G4 clipes e teste animado |
| 5 Montagem | engenheiro-producao → revisor-video | `renders/video_mudo/` | G5 vídeo sem voz |
| 5L Legendas (só `placas`)** | engenheiro-producao → revisor-video | `renders/legendado/` | G5L legendas |
| 6 Voz | engenheiro-producao | `assets/audio/audicao/` | G6 voz escolhida |
| 7 Revisão final | engenheiro-producao → revisor-video | `renders/final/` + `qa/relatorio_qa.json` | G7 versão final |

\* Sem âncoras no plano aprovado (nenhuma placa com takes e nenhum clipe com `placa_inicial`), o servidor marca o G3 como
dispensado (`status: valido`, `dispensado: true`) e libera a fase 4. Nunca invente placas só para passar pelo G3.
O G4 guarda também o hash de `assets/clipes/aprovados/`: trocar um clipe escolhido depois do G4 invalida o gate.
\** No caminho `placas`, o G5 aprova o vídeo SEM legenda e o G5L aprova o vídeo legendado; a voz (`voz_audicao`) só
começa depois do G5L. Nos caminhos `api` e `manual`, o servidor marca o G5L como dispensado assim que o G5 fica válido.

Comandos: `/video-novo`, `/video-avancar`, `/video-gate`, `/video-status`. Receitas técnicas: skill `video-realista`.

## Convenções
- Projetos em `projetos/<slug>/` (dentro de `v2/`). Scripts de produção do projeto em `projetos/<slug>/scripts/`.
- Idioma dos artefatos: português do Brasil; prompts de vídeo e imagem em inglês.
- Voz: separada do vídeo; `VOZ_PROVEDOR=azure` (Azure Speech Dragon HD, padrão) ou `gemini` (Gemini TTS). Vídeo: Gemini API, chave `GEMINI_API_KEY` só no ambiente do servidor.
- Modo `simulacao` (padrão) não gasta nada: use para ensaiar o fluxo. `real` exige `az login` (voz) e as variáveis do `.env.exemplo`.
