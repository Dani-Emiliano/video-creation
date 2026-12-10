---
name: video-realista
description: Receitas técnicas da V2 para vídeo curto realista feito com clipes gerados pelo Gemini API (Veo), telas compostas por homografia e montagem em Python + ffmpeg. Use ao escrever prompts de vídeo, testar consistência da personagem, criar âncoras de imagem (opcionais), retocar, compor telas, montar, legendar, mixar locução ou revisar legibilidade e loudness.
---

# Vídeo realista (V2): receitas

> V2: o caminho principal é **texto para vídeo** (Veo, pelo `video_gerar`). Placas de imagem são âncoras opcionais.
> Decisões: `../../../../docs/adr-002-gemini-api-video.md` (a partir de `v2/.claude/skills/video-realista/`) ou `docs/adr-002-gemini-api-video.md` na raiz do repositório.
> Pendências abertas: o provedor do Veo ainda não foi testado em modo real, e a montagem (`nucleo_video`) ainda **não lê clipes**:
> ela monta a partir de placas. Veja a seção 4b.

## 0. Teste de consistência (antes de gastar com o resto)
1. Gere 2 ou 3 clipes só com texto, no modelo Lite (`GEMINI_MODELO_VIDEO`), de cenas diferentes com a mesma personagem.
2. Compare lado a lado (extraia 1 quadro de cada com ffmpeg): a pessoa, o cabelo, a cor da faixa, o quimono e a medalha se mantêm?
3. Sim → siga sem imagens. Não → crie âncoras (seção 1b) só para as cenas que variam e use `placa_inicial` no plano.
4. Confira também, na documentação oficial do Gemini API, o suporte a 9:16, as durações e o ID do modelo (não verificados).

## 1. Prompts de vídeo (Veo)
Estrutura: **câmera/enquadramento → assunto + ação → lugar → luz/hora → estilo → som ambiente (se quiser) → restrições**.
- Um clipe = uma ação simples, de 4, 6 ou 8 s (valores do plano; confirmar no modelo). Uma cena longa pode pedir dois clipes ou corte.
- Câmera em palavras simples: "static shot", "slow push-in", "handheld, slight shake", "low angle", "close-up on hands".
  Movimentos muito rápidos ou muitos personagens aumentam erros de mãos e corpo.
- **Bloco fixo da personagem** copiado palavra por palavra em todo clipe em que ela aparece (de `blocos_fixos_continuidade`).
  Ex.: "caucasian woman, short curly blue mullet hair, black gi, dark navy blue belt, plain gi no patches, face not visible".
  Descreva cada traço sempre com as mesmas palavras; sinônimos fazem o modelo variar.
- Termine com restrições: `no text, no logos, no subtitles`. Use `negativo` no plano para o que não pode aparecer
  (ex.: "gold medal on the athlete's chest", "blue ribbon", "extra fingers"). Letras geradas saem erradas: texto entra depois, por programa.
- Objetos que precisam ser exatos (medalha lisa com fita cinza, tela do celular) são risco: peça-os de forma simples, confira em cada take
  e, se falhar, use âncora de imagem ou componha por programa.
- Telas: peça a tela preta ou apagada (`blank screen`) e componha a interface depois (seção 3).
- Marca: descreva cor e tipo do equipamento, não o nome da marca.
- Áudio: o Veo gera som próprio. A locução vem do Azure Speech e a mixagem do projeto controla o áudio: **descarte o áudio do clipe**
  na montagem. O custo por segundo pode ou não incluir áudio (fontes divergem): confira o preço oficial.
- Seeds: `seed` do clipe + `take − 1`. Mesmo seed não garante o mesmo vídeo; guarde todos os takes e o prompt usado.

### Triagem de cada clipe (revisor e pessoa, no G4)
Extraia quadros (início, meio, fim) e confira: rosto fora de quadro, mãos e dedos, cor do cabelo e da faixa, quimono sem patches,
medalha (lisa, fita cinza, nunca azul), sem texto ou logos, movimento sem deformação, cobre a duração da cena.
Copie só os aprovados para `assets/clipes/aprovados/<CLIPE>.mp4`.

## 1b. Âncoras de imagem (opcional)
Só se o teste da seção 0 pedir. Uma âncora é a placa aprovada (G3) usada como primeiro quadro (`placa_inicial`).
- Estrutura do prompt de imagem: **assunto + ação → lugar → luz/hora → lente/enquadramento → estilo → restrições**.
  "Photorealistic", "documentary photography", "natural light", lente (35 mm ambiente, 50 mm pessoas, 85 mm retrato); termine com `no text, no logos`.
- Tamanho na proporção do vídeo (ex.: 9:16). Hoje `imagem_gerar` usa FLUX no Azure; um modelo de imagem do Gemini é decisão futura.
- A âncora precisa estar em `assets/placas/aprovadas/<PLACA>.png`; o servidor lê de lá.

## 2. Retoques locais (custo zero)
- **Recolorir para a cor da marca**: máscara HSV do matiz atual do equipamento → troca de matiz preservando luminância; feather de 3–5 px.
- **Apagar letras soltas**: máscara manual (retângulos no JSON do script) + `cv2.inpaint` (TELEA) ou clone de textura vizinha.
- **Controle de cor**: igualar média/desvio em LAB a uma referência; leve curva S comum. Serve para âncoras e, quadro a quadro, para clipes
  quando as cores variam entre takes.
- Guarde o original em `brutas/` e o resultado em `aprovadas/`; o script registra os parâmetros usados.

## 3. Telas por homografia (biblioteca `nucleo_video`)
- Desenhe a interface com `nucleo_video.ui.Tela` (cada texto fica registrado com caixa e corpo). Cores e fontes vêm de
  `marca.json` ou da paleta do plano (`nucleo_video.marca`). Peça a foto com a tela **preta uniforme e os 4 cantos visíveis**.
- Cantos: `tela.detectar(rgb)` uma vez → confira na prévia → `tela.salvar_cantos("assets/cantos/<PLACA>.json", ...)`.
  A animação lê com `tela.carregar_cantos`. Ordem: TL, TR, BR, BL.
- Composição: `camera.compor_quadro(placa, ui, quad, cam, tam)`. A placa e os cantos passam pela mesma câmera, então
  a interface não escorrega.
- **Legibilidade**: `legibilidade.zoom_de_leitura(...)` diz o zoom para os textos-chave chegarem ao mínimo;
  `legibilidade.exigir(medidas, 32)` reprova (erro) se algum ficar abaixo. Mínimo 30–32 px em 1080p; vermelho ≥ 40 px.

## 4. Animação 2,5D e montagem (placas e grafismos)
- **Comece pela montagem básica**: `python -m nucleo_video.montagem_basica --projeto projetos/<slug> --cenas c04,c05`
  (prévia) ou sem `--cenas` (vídeo inteiro). Ela já põe placa, push-in, texto de tela e legenda do plano.
- Cena com tela, cartão ou grafismo: escreva `projetos/<slug>/scripts/cenas.py` e registre só essa cena:
  ```python
  from nucleo_video import montagem_basica as mb, camera, curvas
  @mb.registrar("c04")
  def c04(ctx, id_cena, t):
      ini, fim = ctx.plano.intervalo(id_cena)          # tempos vêm do plano
      ...
      return imagem_rgba
  ```
  e rode com `--modulo-cenas projetos/<slug>/scripts/cenas.py`. As outras cenas continuam básicas.
- No código ficam só curvas (`curvas.rampa`, `curvas.janela`, `curvas.bezier`). Tempos, quadros e textos: `ctx.plano`.
- Push-in: 1,00 → 1,04–1,10. Nunca passe de 1,15 numa foto (perde nitidez).
- Vídeo: sempre por `render.renderizar` / `codificador` (H.264 High, yuv420p, BT.709). Não escreva outro comando ffmpeg.
- Faça sempre um **teste curto** das cenas mais difíceis antes da montagem completa (Gate 4).

## 4b. Clipes de vídeo na montagem (a fazer)
O `nucleo_video.montagem_basica` ainda só monta a partir de placas (`ctx.placa_da_cena`). Para usar os clipes aprovados:
- Escreva em `projetos/<slug>/scripts/cenas.py` a cena como função registrada que lê os quadros do `assets/clipes/aprovados/<CLIPE>.mp4`
  (por exemplo com OpenCV/ffmpeg) no tempo `t` da cena, e componha sobre eles tela, grafismo e legenda do plano.
- Ajuste a duração: clipe mais curto que a cena → o plano deve pedir clipe de 8 s ou dividir a cena; mais longo → corte no tempo da cena
  (nunca acelere ou desacelere mais de ±10 %). Não congele quadros sem decidir com a pessoa.
- Cortes entre clipes: respeite os tempos do plano; evite crossfade longo em movimento de personagem.
- Dica de módulo reutilizável: se a leitura de clipes se repetir, proponha em PR uma função `ctx.clipe_da_cena(id_cena)` em `nucleo_video`
  (hoje não existe). Não escreva outro comando ffmpeg de vídeo no projeto.

## 5. Legendas e textos de tela
- Saem do plano: `textos.gerar_do_plano` grava `TXT-<CENA>.png` e `LEG-<CENA>.png` com as quebras do SRT aprovado.
- Estouro (texto que não cabe na caixa do plano) reprova a montagem: ajuste a caixa ou o texto **no plano** e peça o G2 de novo.
- Legenda: semibold 44 px, até 2 linhas, ~44 caracteres por linha, dentro da `faixa_legenda`; nunca atravessa corte de cena.

## 6. Locução e mixagem
- Dois provedores (`VOZ_PROVEDOR`): `azure` (Dragon HD) ou `gemini` (Gemini TTS; ritmo pedido por texto em `GEMINI_VOZ_ESTILO`, duração menos previsível:
  confira cada fala contra a cena). Decisão da ADR-002. Audição: mesma frase em 3 vozes; a pessoa escolhe (Gate 6). Em simulação os áudios são
  silêncio: só a audição real, em modo `real`, permite escolher de verdade. Defina `locucao.frase_audicao`/`cenas_audicao` no plano para a frase vir das cenas certas.
- Produção: uma fala por cena; se não couber, ajuste o texto ou o `rate` em SSML (máx. +10 %), não a cena.
- Mix: cada fala entra no `inicio_fala_s` do plano; fade-in 50 ms, fade-out 0,4 s no fim; **−16 LUFS integrado, ≤ −1 dBTP**.

## 7. Entrega e QA
- H.264, yuv420p, fps do plano, 1080p + 540p, `+faststart`. Clipes do Veo podem vir com fps e resolução próprios: normalize na montagem.
- Folha de contato (1 quadro/s) para a revisão humana.
- Créditos "Dados ilustrativos" visíveis por ≥ 2 s.
