# ADR-002 · Gemini API (Veo) no lugar do Azure para gerar mídia

- **Status:** proposta (precisa de aprovação da pessoa antes de qualquer código; ver regra 7 do `CLAUDE.md`)
- **Data:** 2026-12-10
- **Implementação inicial:** pasta `v2/` (cópia paralela do servidor MCP, sem alterar o original). Ver `v2/README.md`.

## Contexto

O servidor `video-sdlc` usa Azure AI Foundry (FLUX, imagens) e Azure AI Speech (vozes HD), com `az login` e Entra ID.
Isso é pensado para uso empresarial e pesa para um uso individual: conta Azure, implantações, IDs de recurso e login.
A pessoa prefere uma opção mais barata e simples, e quer gerar **vídeo** (texto para vídeo e imagem para vídeo), não só imagens.
A ADR-001 define animação 2,5D em Python + ffmpeg como padrão. Esta ADR a complementa para as cenas em que a pessoa escolher vídeo gerado.

## Opções

1. **Gemini API (Google AI Studio), com Veo 3.1** — chave de API, sem conta de nuvem corporativa.
2. Vertex AI (hoje "Gemini Enterprise Agent Platform") — mesma classe de complexidade do Azure.
3. Gemini Omni Flash (cobrança por token) — pouca informação confirmada.
4. Agregadores de terceiros — um intermediário a mais.

## Decisão (proposta)

Opção 1: **Gemini API**, chave de API guardada **só no ambiente do servidor MCP** (`GEMINI_API_KEY`). O agente nunca vê nem pede a chave.

- **Vídeo:** novo provedor `provedores/veo.py` e nova ferramenta MCP `video_gerar`, no mesmo padrão de `imagem_gerar`: lê o plano aprovado, respeita o teto de custo, usa trava de idempotência e registra o custo. Modelos configuráveis: `veo-3.1-lite` (testes), `veo-3.1-fast` (padrão), `veo-3.1` (só se o teto permitir).
- **Imagem para vídeo:** as placas aprovadas no G3 servem de primeiro quadro, para manter a atleta consistente entre cenas. Texto puro só para cenas sem a atleta.
- **Telas e legendas:** continuam compostas por nós (modelos de vídeo erram texto e números). A ADR-001 segue valendo para elas e para as montagens.
- **Voz:** a locução fica separada do vídeo. Decisão em aberto: Gemini TTS ou manter Azure só para voz.
- **Imagens (placas):** decisão em aberto: manter FLUX no Azure ou usar um modelo de imagem do Gemini.

## O que muda no processo

| Item | Hoje | Proposta |
|---|---|---|
| Fase 3 | placas por `imagem_gerar` | placas (imagem) como primeiro quadro, como hoje |
| Fase 4 | prévia 2,5D | prévia de **um clipe Veo** por tipo de cena + telas compostas |
| Plano de mídia | só placas/takes | acrescenta clipes: duração (4 a 8 s), modelo, resolução, takes máximos, custo |
| Config | `AZURE_*` | acrescenta `GEMINI_API_KEY`, `GEMINI_MODELO_VIDEO`; preços em `precos.json` |
| Teto G2 | inclui imagem e voz | inclui também vídeo (por segundo) |

## Riscos e pontos a verificar antes de implementar

- Confirmar na documentação oficial: suporte a **9:16**, imagem como primeiro quadro e imagens de referência no Gemini API (um relato no fórum diz que referência dá "Not Supported"), duração máxima por clipe, e por quanto tempo o arquivo gerado fica disponível para download.
- Confirmar os preços na página oficial (as fontes encontradas são blogs de terceiros, de outubro de 2026, e divergem quanto ao áudio incluso).
- Consistência da personagem e da medalha entre clipes: fazer um teste manual de um clipe de 8 s no AI Studio antes de gastar.
- A operação de vídeo é assíncrona e pode demorar: a trava de idempotência precisa tratar "enviado, resultado ainda não baixado".
- Custo: ~US$ 1,50 (Lite) a US$ 3,60 (Fast) por passada de 30 s; o Standard (~US$ 12) estoura o teto de US$ 15 com refações.

## Consequências

- Remove `az login` e IDs de recurso do caminho do vídeo; fica só uma chave de API.
- Sai a garantia de determinismo da animação 2,5D nas cenas geradas: o mesmo prompt pode dar clipes diferentes, então cada take é guardado e registrado.
- Aumenta o trabalho de revisão no G4 (olhar rosto, mãos, medalha e texto em cada clipe).
- Se o Gemini API não cumprir 9:16 ou imagem como primeiro quadro, esta ADR é revista antes de qualquer implementação.
