---
name: video-realista
description: Receitas técnicas para vídeo curto realista feito com fotos geradas por IA, telas compostas por homografia e animação 2,5D em Python + ffmpeg. Use ao escrever prompts de foto, retocar placas, compor telas em monitores/tablets, animar, montar, legendar, mixar locução ou revisar legibilidade e loudness.
---

# Vídeo realista: receitas

## 1. Prompts de foto (FLUX)
Estrutura: **assunto + ação → lugar → luz/hora → lente/enquadramento → estilo → restrições**.
- "Photorealistic", "documentary photography", "natural light", lente (35 mm ambiente, 50 mm pessoas, 85 mm retrato).
- Sempre termine com `no text, no logos`. Letras geradas por IA saem erradas; texto entra depois, por programa.
- Telas: peça `blank screen` / `screen facing camera` para encaixar a interface por homografia.
- Marca: descreva a cor e o tipo do equipamento ("blue tractor"), não o nome da marca. Ajuste fino de cor é retoque local.
- Tamanho múltiplo de 16 na proporção do vídeo (ex.: 2048×1152 para 16:9). Limite de palavras do plano (85). Blocos de continuidade copiados palavra por palavra.

## 2. Retoques locais (custo zero)
- **Recolorir para a cor da marca**: máscara HSV do matiz atual do equipamento → troca de matiz preservando luminância; feather de 3–5 px.
- **Apagar letras soltas**: máscara manual (retângulos no JSON do script) + `cv2.inpaint` (TELEA) ou clone de textura vizinha.
- **Controle de cor**: igualar média/desvio em LAB de todas as placas a uma placa de referência; leve curva S comum.
- Guarde original em `brutas/` e resultado em `aprovadas/`; o script registra os parâmetros usados.

## 3. Telas por homografia (biblioteca `nucleo_video`)
- Desenhe a interface com `nucleo_video.ui.Tela` (cada texto fica registrado com caixa e corpo). Cores e fontes vêm de
  `marca.json` ou da paleta do plano (`nucleo_video.marca`). Peça a foto com a tela **preta uniforme e os 4 cantos visíveis**.
- Cantos: `tela.detectar(rgb)` uma vez → confira na prévia → `tela.salvar_cantos("assets/cantos/<PLACA>.json", ...)`.
  A animação lê com `tela.carregar_cantos`. Ordem: TL, TR, BR, BL.
- Composição: `camera.compor_quadro(placa, ui, quad, cam, tam)`. A placa e os cantos passam pela mesma câmera, então
  a interface não escorrega.
- **Legibilidade**: `legibilidade.zoom_de_leitura(...)` diz o zoom para os textos-chave chegarem ao mínimo;
  `legibilidade.exigir(medidas, 32)` reprova (erro) se algum ficar abaixo. Mínimo 30–32 px em 1080p; vermelho ≥ 40 px.

## 4. Animação 2,5D e montagem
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

## 5. Legendas e textos de tela
- Saem do plano: `textos.gerar_do_plano` grava `TXT-<CENA>.png` e `LEG-<CENA>.png` com as quebras do SRT aprovado.
- Estouro (texto que não cabe na caixa do plano) reprova a montagem: ajuste a caixa ou o texto **no plano** e peça o G2 de novo.
- Legenda: semibold 44 px, até 2 linhas, ~44 caracteres por linha, dentro da `faixa_legenda`; nunca atravessa corte de cena.

## 6. Locução e mixagem
- Audição: mesma frase em 3 vozes HD; a pessoa escolhe (Gate 6).
- Produção: uma fala por cena; se não couber, ajuste o texto ou o `rate` em SSML (máx. +10 %), não a cena.
- Mix: cada fala entra no `inicio_fala_s` do plano; fade-in 50 ms, fade-out 0,4 s no fim; **−16 LUFS integrado, ≤ −1 dBTP**.

## 7. Entrega e QA
- H.264, yuv420p, fps do plano, 1080p + 540p, `+faststart`.
- Folha de contato (1 quadro/s) para a revisão humana.
- Créditos "Dados ilustrativos" visíveis por ≥ 2 s.
