# ADR-002 · Gemini API (Veo) no lugar do Azure para gerar vídeo

- **Status:** aceita pela pessoa em 2026-12-10 quanto ao escopo; **pendente de validação com um teste real do Veo** (ver "Teste de validação")
- **Data:** 2026-12-10
- **Implementação inicial:** pasta `v2/` (cópia paralela do servidor MCP, sem alterar o original). Ver `v2/README.md`.

## Contexto

O servidor `video-sdlc` usa Azure AI Foundry (FLUX, imagens) e Azure AI Speech (vozes HD), com `az login` e Entra ID.
Isso é pensado para uso empresarial e pesa para um uso individual: conta Azure, implantações, IDs de recurso e login.
A pessoa prefere uma opção mais barata e simples, e quer gerar **vídeo** (texto para vídeo), não só imagens.
A ADR-001 define animação 2,5D em Python + ffmpeg como padrão. Esta ADR a complementa para as cenas em que a pessoa escolher vídeo gerado.

## Opções

1. **Gemini API (Google AI Studio), com Veo 3.1** — chave de API, sem conta de nuvem corporativa.
2. Vertex AI (hoje "Gemini Enterprise Agent Platform") — mesma classe de complexidade do Azure.
3. Gemini Omni Flash (cobrança por token) — pouca informação confirmada.
4. Agregadores de terceiros — um intermediário a mais.

## Decisões

1. **Vídeo: Gemini API (opção 1).** Chave `GEMINI_API_KEY` guardada **só no ambiente do servidor MCP**; o agente nunca a vê.
   Nova ferramenta `video_gerar` e provedor `provedores/veo.py`, no mesmo padrão de `imagem_gerar`: plano aprovado, teto de custo,
   trava de idempotência e registro de custo. Modelos: `veo-3.1-lite` (testes), `veo-3.1-fast` (padrão), `veo-3.1` só se o teto permitir.
2. **Imagens: o caminho principal passa a ser texto para vídeo, sem fase de imagens.** O FLUX/Azure sai do caminho principal da V2.
   Placas de imagem ficam **opcionais**, como *âncoras* (primeiro quadro do clipe, imagem para vídeo), e só entram se o teste de
   consistência mostrar que a atleta, a faixa ou a medalha variam entre clipes. Se forem necessárias, devem vir de um modelo de
   imagem do Gemini, não do FLUX no Azure (decisão a confirmar na hora).
3. **Voz: separada do vídeo, com dois provedores à escolha por `VOZ_PROVEDOR`.** `azure` (padrão): Azure Speech Dragon HD, a voz realista que já
   tínhamos. `gemini`: Gemini TTS, só com a chave do Gemini (implementado em `v2/` como `fala_gemini.py`, testado com servidor falso). A pessoa
   deve ouvir as vozes do Gemini no Google AI Studio antes de escolher. A audição real das vozes ainda não aconteceu
   (em simulação os áudios são silêncio), então a escolha da Emma no G6 do projeto de teste foi só um ensaio.
4. **Telas e legendas** continuam compostas por nós (modelos de vídeo erram texto e números). A ADR-001 segue valendo para elas e
   para a montagem.

## Teste de validação (antes de produzir um vídeo inteiro)

1. Confirmar na documentação oficial do Gemini API: suporte a **9:16**, durações por clipe, ID atual do modelo, imagem como
   primeiro quadro, imagens de referência (um relato de fórum diz "Not Supported"), por quanto tempo o arquivo fica disponível, preços.
2. Gerar 2 ou 3 clipes só com texto, no modelo Lite, com o bloco fixo de prompt da atleta (mullet azul curto encaracolado,
   quimono preto, faixa azul-marinho, rosto fora de quadro).
3. Olhar: a atleta e a faixa se mantêm entre os clipes? A medalha sai lisa, com fita cinza? Mãos e dedos? Texto indevido?
   - Sim → seguir sem imagens.
   - Não → gerar âncoras só para as cenas que variam e usar imagem para vídeo.

## O que muda no processo (proposta; ainda não implementado nos agentes e gates)

| Item | Original | V2 |
|---|---|---|
| Fase 3 | placas por `imagem_gerar`, G3 | opcional: só âncoras, se o teste pedir; o G3 só vale para quem as usa |
| Fase 4 | prévia 2,5D | prévia de um clipe Veo por tipo de cena + telas compostas |
| Plano de mídia | placas e takes | acrescenta `controle.video.clipes` (duração, resolução, takes, seed, placa inicial opcional) |
| Config | `AZURE_*` | acrescenta `GEMINI_API_KEY`, `GEMINI_MODELO_VIDEO`; preços em `precos.json` |
| Teto do G2 | imagem e voz | imagem (se houver), vídeo (por segundo) e voz |

## Riscos

- Consistência da personagem e da medalha entre clipes: é o risco principal; o teste acima decide.
- A operação de vídeo é assíncrona e pode demorar: a trava de idempotência trata "pedido aceito, vídeo não baixado" como resultado incerto.
- Custo: ~US$ 1,50 (Lite) a US$ 3,60 (Fast) por passada de 30 s; o Standard (~US$ 12) estoura o teto de US$ 15 com refações.
  Preços vêm de blogs de terceiros (outubro de 2026) e precisam de confirmação oficial.
- O provedor `veo.py` foi escrito sem acesso à página oficial do Gemini API; nomes de campos podem precisar de ajuste.

## Consequências

- Remove `az login` do caminho do vídeo; fica uma chave de API para o vídeo e, se a voz for a do Gemini, nenhuma conta Azure é necessária.
- Sai a garantia de determinismo da animação 2,5D nas cenas geradas: o mesmo prompt pode dar clipes diferentes, então cada take é guardado e registrado.
- Aumenta o trabalho de revisão no G4 (rosto, mãos, medalha e texto em cada clipe).
- Se o Gemini API não cumprir 9:16 ou a qualidade/consistência esperada, esta ADR é revista antes de produzir um vídeo real.
