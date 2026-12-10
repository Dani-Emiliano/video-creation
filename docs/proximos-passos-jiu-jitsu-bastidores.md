# Próximos passos — `jiu-jitsu-bastidores`

Estado ao sair da sessão na nuvem (2026-12-10). Branch: `claude/awesome-hawking-nid285` (PR #1, rascunho).

## Onde o projeto está

- Modo `simulacao`, custo US$ 0,00 de US$ 15,00 (22 chamadas simuladas).
- G1 a G6 `valido`. **G7 `pendente`**: o servidor bloqueia o pedido porque o QA reprovou por loudness (−∞ LUFS; alvo −16 ±1 LUFS e ≤ −1 dBTP). A locução da simulação é silêncio.
- Parecer da etapa final: **ajustar** (serve como ensaio, não como produção).
- Voz escolhida no G6: Emma (en-US, Dragon HD). Foi escolhida sobre áudios mudos, então vale reouvir no modo real.
- G4 e G5 foram registrados com `aprovado_por` "DESC" e "desc" (G1, G2, G3 e G6: "Daniela Emiliano"). Confira se está correto.

## Atenção: `projetos/` não está no Git

`projetos/` está no `.gitignore`. Roteiro, plano v2, scripts, placas, renders e o estado dos gates (`.sdlc/`) existiam só no contêiner da nuvem. O que está versionado é a correção da montagem em `nucleo-video/` (PR #1).
Se o contêiner foi perdido, refaça o projeto a partir do resumo abaixo ou recupere o arquivo `.zip`, se foi enviado.

## Passo a passo para o modo real

1. `az login` com conta que acessa o Azure AI Foundry (FLUX) e o Azure AI Speech.
2. `cp .env.exemplo .env` e preencher:
   - `VIDEO_SDLC_MODO=real`
   - `AZURE_FLUX_URL=https://<recurso>.services.ai.azure.com/providers/blackforestlabs/v1/flux-2-pro`
   - `AZURE_SPEECH_REGIAO=eastus`
   - `AZURE_SPEECH_RESOURCE_ID=/subscriptions/.../accounts/<nome>`
   - Não coloque chaves ou tokens no arquivo.
3. Criar `projetos/precos.json` (preços reais para o teto de custo; hoje o servidor usa preços de referência, estimativa US$ 1,33 a 1,67).
4. Reiniciar o servidor MCP `video-sdlc` e abrir sessão nova com `/video-status`. Confirme `modo: real`.

## Ajustes no plano (invalidam o G2 → pedir G2 de novo)

- Definir `locucao.frase_audicao` para a audição usar C8/C9 (hoje o servidor usa a primeira fala).
- Aumentar o crédito "Dados ilustrativos." (cerca de 36 px; mínimo 40 px ou mais). Considerar ≥ 2 s de duração (hoje ~1,3 s na C9B).
- Remover o texto do prompt das placas (só existe nos placeholders da simulação).
- Conferir se o áudio mono vale para a versão final.
- Corrigir o `inicio_s` das falas, que o servidor reporta como início da cena e não `inicio_fala_s` (0,2 s de diferença). Verificar na mixagem real.

## Fases a refazer no modo real

| Fase | O que fazer | Gate |
|---|---|---|
| 3 Imagens | Gerar as 10 placas (M0, F1–F8, P1), até 26 takes. Triagem: rosto fora de quadro, mullet azul vivo, faixa azul-marinho, medalha lisa com fita cinza (nunca azul), cinco dedos em F4/F6/M0, sem texto/logos. | G3 |
| 4 Telas e animação | Recalibrar os 4 cantos de `tela_celular` (C2) e `tela_tablet` (C6); a legenda da C2 toca o pé do celular. Refazer prévia. | G4 |
| 5 Montagem | Refazer `renders/video_mudo/` com as placas reais. | G5 |
| 6 Voz | Audição de Ava, Emma e Aria sobre C8 e C9; escolher voz ouvindo. | G6 |
| 7 Final | `voz_producao` + `audio_mixar` + `qa_final` (−16 ±1 LUFS, ≤ −1 dBTP); parecer `final`; conferir sincronia voz × legenda e pronúncia. | G7 |

Limites de voz: cada fala ≤ 2,7 s; C8 termina até 24,7 s; **C9 termina até 28,5 s**.

## Resumo do projeto (para recriar, se preciso)

- Título: "Jiu-jitsu: da medalha aos bastidores". 30 s, 9:16 (1080x1920, 30 fps), teto US$ 15. Narração en-US, legendas pt-BR.
- Mensagem: "alguns só vêem a medalha e outros seguem por de trás das cortinas".
- Atleta Dani Emiliano: mulher caucasiana, mullet curto encaracolado azul vivo, quimono preto, faixa azul-marinho, rosto sempre fora de quadro. Dourado só na medalha. Sem CTA e sem trilha (só som ambiente). Números ilustrativos, com crédito.
- Cenas: C1 0–3 · C2 3–6 · C3 6–10 · C4 10–13 · C5 13–16 · C6 16–19 · C7 19–22 · C8 22–25 · C9 25–28,5 · C9B 28,5–30 (crédito).
- Bloco fixo de prompt: "caucasian woman, short curly blue mullet hair, black gi, dark navy blue belt, plain gi no patches, face not visible".

## Regras que seguem valendo

- Só você aprova gates (formulário de `gate_aprovar`). Nenhum agente aprova no seu lugar.
- Gasto só pelo MCP, dentro do teto. "Trava de idempotência" = parar e avisar.
- Mudou prompt, take, tamanho ou cena → editar o plano, validar e pedir G2 de novo.

## Pendências do repositório

- PR #1 (rascunho): correção de `nucleo-video/src/nucleo_video/montagem_basica.py`. Revisor sugeriu declarar explicitamente, no módulo de cenas, quais cenas dispensam a checagem de legenda de 1 linha (hoje a isenção usa "a cena está em CENAS").
