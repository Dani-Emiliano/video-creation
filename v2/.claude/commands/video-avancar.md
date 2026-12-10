---
description: Avança o projeto de vídeo para a próxima fase do SDLC, com o agente certo, até o próximo gate
argument-hint: <slug>
---

Projeto: $ARGUMENTS

1. Chame `projeto_status`. Identifique o `proximo_gate` e se algum gate está `invalidado` (artefato mudou depois da aprovação).
   Se houver gate invalidado, explique o que mudou e pergunte se é para pedir nova aprovação ou desfazer a mudança.
2. Execute a fase correspondente:
   - G1 pendente → siga `/video-novo` a partir do passo 3.
   - G2 → **diretor-midia** escreve e valida o plano → **revisor-video** (etapa `plano`) → peça o G2 mostrando custo estimado e teto.
   - G3 → (V2: opcional, só se o plano tiver placas-âncora) **engenheiro-producao** fase 3 → **revisor-video** (etapa `placas`) → peça o G3. Sem âncoras no plano aprovado, o servidor marca o G3 como dispensado e o próximo gate já é o G4.
     No caminho `placas` (IA externa de imagem): `placas_pacote` → a pessoa gera as placas e salva em `assets/placas/brutas/`
     → `placas_importar` → cópia das escolhidas para `assets/placas/aprovadas/` → **revisor-video** (etapa `placas`) → G3.
   - G4 → **engenheiro-producao** fase 4 (clipes: plano `api` → `video_gerar`; plano `manual` → `video_pacote`, a pessoa
     gera no app e salva em `assets/clipes/brutos/`, depois `video_importar`; plano `placas` →
     `python -m nucleo_video.clipes_de_placas --projeto <pasta>`; telas e animação) → **revisor-video** (etapa `previa`) → peça o G4.
   - G5 → **engenheiro-producao** fase 5 → **revisor-video** (etapa `video_mudo`) → peça o G5. No caminho `placas`, o vídeo
     sai SEM legenda: `python -m nucleo_video.juntar_clipes --projeto <pasta>`.
   - G5L (só no caminho `placas`) → `python -m nucleo_video.juntar_clipes --projeto <pasta> --legendar <video do G5>`
     (sai em `renders/legendado/`, com o .srt) → **revisor-video** (etapa `video_mudo`) → peça o G5L. Fora desse caminho
     o servidor marca o G5L como dispensado.
   - G6 → **engenheiro-producao** roda `voz_audicao` → liste os arquivos para a pessoa ouvir → peça o G6 (ela escolhe a voz no formulário).
   - G7 → **engenheiro-producao** fase 6 (produção da voz + mix) e 7 (`qa_final`) → **revisor-video** (etapa `final`) → peça o G7.
3. Pare no pedido do gate. Nunca peça dois gates de uma vez e nunca continue sem a resposta da pessoa.
4. Termine com: o que foi feito, custo acumulado (`custos_resumo`) e o que a pessoa precisa olhar.
