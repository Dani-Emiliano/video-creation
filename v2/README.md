# V2 — vídeo gerado pelo Gemini API (Veo)

Cópia paralela do servidor MCP (`servidor-mcp/`), com a geração de vídeo pelo **Gemini API**. O servidor e o
processo originais não foram alterados. Proposta e motivos: `docs/adr-002-gemini-api-video.md`.

## O que é diferente do original

| | Original | V2 |
|---|---|---|
| Pacote Python | `video_sdlc_mcp` | `video_sdlc_v2_mcp` |
| Servidor MCP | `video-sdlc` | `video-sdlc-v2` |
| Comandos | `video-sdlc-mcp`, `video-sdlc-aprovar` | `video-sdlc-v2-mcp`, `video-sdlc-v2-aprovar` |
| Projetos | `projetos/` | `v2/projetos/` (por `VIDEO_SDLC_RAIZ`) |
| Vídeo | 2,5D em Python + ffmpeg | **`video_gerar`** (Veo) para os clipes do plano; 2,5D continua para telas e montagem |
| Chave | `az login` | `GEMINI_API_KEY` no ambiente do servidor (o agente nunca a vê) |

Imagens (FLUX) e voz (Azure Speech) **continuam iguais** por enquanto: ainda não foi decidido trocar.

## Plano de mídia: bloco novo `controle.video`

```json
"controle": {
  "video": {
    "resolucao": "1080p",
    "proporcao": "9:16",
    "clipes": [
      {"id": "V01", "cena": "c02", "prompt": "…, no text, no logos", "placa_inicial": "P01",
       "duracao_s": 8, "takes": 2, "seed": 100}
    ]
  }
}
```

- `placa_inicial` (opcional): placa aprovada no G3, usada como primeiro quadro (imagem para vídeo). Mantém a atleta e
  a medalha consistentes. Sem ela, o clipe é texto para vídeo e exige só o G2.
- `duracao_s`: 4, 6 ou 8 (confirmar na documentação do modelo). `takes`: de 1 a 6, refações incluídas.
- O custo entra na estimativa do G2 (`video_usd`) e na trava de teto. Preço de referência: US$ 0,12/s (Veo 3.1 Fast,
  1080p). Sobrescreva em `v2/projetos/precos.json`: `{"veo": {"por_segundo_usd": 0.05}}`.
- Exemplo completo: `v2/modelos/plano_midia.exemplo.json`.

## Ferramenta nova: `video_gerar(slug, clipe, take=1)`

Mesmas regras de `imagem_gerar`: chave de idempotência registrada antes da chamada, teto de custo, gate válido.
Saída em `assets/clipes/brutos/<clipe>_t<take>.mp4` (`_sim` em simulação). Se uma operação for aceita pelo Gemini
e o download falhar, o resultado é **incerto**: o nome da operação fica em `<clipe>_t<take>.operacao.json` e a chave
trava até uma pessoa conferir no portal e liberar.

## Como usar

```bash
cd v2/servidor-mcp
pip install -e ../../nucleo-video -e .
cp ../.env.exemplo ../.env           # preencha GEMINI_API_KEY só no seu terminal
VIDEO_SDLC_RAIZ=../projetos python -m video_sdlc_v2_mcp
PYTHONPATH=src python -m pytest -q    # 24 testes, modo simulação
```

Registro no Claude Code (a partir da raiz do repositório): use `v2/.mcp.json` como modelo.

## Antes do primeiro uso real (não verificado)

O provedor `provedores/veo.py` foi escrito com base em documentação de terceiros, porque a página oficial do Gemini API
não pôde ser lida. Confirme: nome do campo da imagem inicial (`image.bytesBase64Encoded`), suporte a 9:16, durações
permitidas, ID atual do modelo (`GEMINI_MODELO_VIDEO`), por quanto tempo o arquivo fica disponível e os preços.
Teste um clipe com o modelo Lite antes de gastar mais. Em caso de HTTP 400 nada é cobrado.

## Ainda não feito

- Agentes, skills e comandos do Claude Code apontam para `mcp__video-sdlc__*`; para usar `video_gerar` com eles,
  copiar `.claude/` para a V2 trocando o prefixo para `mcp__video-sdlc-v2__*`, e ajustar G3/G4 no `CLAUDE.md` da V2.
- Voz e imagens pelo Gemini (decisão em aberto na ADR-002).
- O hook `scripts/hooks/guarda_gates.py` na raiz já bloqueia `video-sdlc-v2-aprovar`; se a V2 for aberta como projeto
  próprio, copie o hook junto.
