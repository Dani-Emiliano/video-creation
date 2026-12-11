# ADR-003 · Depois do roteiro, dois caminhos: placas por IA externa ou clipes pelo Gemini

- **Status:** aceita pela pessoa em 2026-12-10 (desenho); implementada na V2 em modo simulação
- **Data:** 2026-12-10
- **Complementa:** ADR-001 (2,5D em Python + ffmpeg) e ADR-002 (Gemini API / Veo)

## Contexto

Depois do G1, a pessoa quer escolher entre dois jeitos de produzir o vídeo:

1. **Placas por IA externa:** ela gera as imagens à mão numa IA que já usa (Copilot, ChatGPT, Gemini…), sem API e sem
   custo para o projeto. O Python transforma cada placa num clipe 2,5D e depois junta os clipes no vídeo completo.
   Legenda e voz vêm em gates separados.
2. **Clipes pelo Gemini (Veo):** o caminho da ADR-002 (`api`), ou a variante `manual` (prompts de vídeo para um app da assinatura).

## Decisão

Um só servidor (`video-sdlc-v2`) e um só plano. O caminho é o campo `controle.video.geracao`, aprovado no G2:

| `geracao` | Quem faz o clipe | Custo de API | Gates depois do G2 |
|---|---|---|---|
| `api` | `video_gerar` (Veo) | vídeo, dentro do teto | G3 só com âncoras → G4 → G5 → G6 → G7 |
| `manual` | a pessoa, num app de vídeo (`video_pacote`/`video_importar`) | zero | igual ao `api` |
| `placas` | a pessoa gera as placas (`placas_pacote`/`placas_importar`); o Python faz o clipe 2,5D | zero | G3 placas → G4 clipes → G5 vídeo sem legenda → **G5L legendas** → G6 → G7 |

- **Pacote de placas** (`entrega/pacote_placas.md`): formato genérico, que serve para Copilot, ChatGPT e Gemini. O texto a colar
  já pede o formato vertical e diz o que evitar (esses apps não têm campo de proporção nem de prompt negativo). Cada placa
  tem nome de arquivo fixo (`<placa>_t<take>.png`); um sufixo ou uma subpasta por app permite comparar apps.
- **Placa → clipe:** `nucleo_video.clipes_de_placas`, com o `movimento` do plano (push_in, pull_out, pans, subir, descer, parado).
  É determinístico: o clipe tem sempre `takes = 1`, e as variações ficam nos takes da placa.
- **Clipes → vídeo:** `nucleo_video.juntar_clipes`, que serve aos três caminhos (resolve a pendência "o núcleo não lê clipes").
  Cena sem clipe (crédito) vira fundo escuro. Áudio dos clipes sempre descartado.
- **Legendas com gate próprio (G5L)** só no caminho `placas`: `juntar_clipes --legendar` queima os textos do plano e grava o
  `.srt`. Nos outros caminhos o servidor marca o G5L como dispensado assim que o G5 fica válido, para não mudar o
  andamento dos projetos que já existem. Os números dos gates G1–G7 não mudam.
- `imagem_gerar`, `imagens_gerar_lote`, `video_gerar` e `video_pacote` recusam um plano `placas`.

## Consequências

- Nenhum gasto no caminho de placas: o teto do G2 cobre só a voz.
- A qualidade da imagem depende da IA externa e de quem gera; `placas_importar` barra imagem deitada, pequena demais
  ou com take além do aprovado, e a revisão do G3 cuida do resto (mãos, texto, continuidade).
- Telas compostas (celular, tablet) continuam como cenas próprias do projeto: o script grava o clipe já composto em
  `assets/clipes/aprovados/` e ele entra na montagem como qualquer outro.
- Parallax de verdade (camadas com profundidade) ainda não existe: os movimentos são de câmera sobre a placa inteira.
- ElevenLabs para a voz em modo manual não entrou: fica como próxima decisão, se a pessoa quiser.
