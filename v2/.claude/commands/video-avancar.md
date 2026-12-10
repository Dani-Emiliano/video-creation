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
   - G3 → (V2: opcional, só se o plano tiver placas-âncora) **engenheiro-producao** fase 3 → **revisor-video** (etapa `placas`) → peça o G3. Sem âncoras, o servidor ainda exige o G3: avise a pessoa.
   - G4 → **engenheiro-producao** fase 4 (clipes com `video_gerar`, telas e animação) → **revisor-video** (etapa `previa`) → peça o G4.
   - G5 → **engenheiro-producao** fase 5 → **revisor-video** (etapa `video_mudo`) → peça o G5.
   - G6 → **engenheiro-producao** roda `voz_audicao` → liste os arquivos para a pessoa ouvir → peça o G6 (ela escolhe a voz no formulário).
   - G7 → **engenheiro-producao** fase 6 (produção da voz + mix) e 7 (`qa_final`) → **revisor-video** (etapa `final`) → peça o G7.
3. Pare no pedido do gate. Nunca peça dois gates de uma vez e nunca continue sem a resposta da pessoa.
4. Termine com: o que foi feito, custo acumulado (`custos_resumo`) e o que a pessoa precisa olhar.
