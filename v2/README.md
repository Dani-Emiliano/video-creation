# V2 — vídeo gerado pelo Gemini API (Veo)

Cópia paralela do servidor MCP (`servidor-mcp/`), com a geração de vídeo pelo **Gemini API**. O servidor e o
processo originais não foram alterados. Decisões e motivos: `docs/adr-002-gemini-api-video.md` (escopo aceito; falta o teste real do Veo).

## O que é diferente do original

| | Original | V2 |
|---|---|---|
| Pacote Python | `video_sdlc_mcp` | `video_sdlc_v2_mcp` |
| Servidor MCP | `video-sdlc` | `video-sdlc-v2` |
| Comandos | `video-sdlc-mcp`, `video-sdlc-aprovar` | `video-sdlc-v2-mcp`, `video-sdlc-v2-aprovar` |
| Projetos | `projetos/` | `v2/projetos/` (por `VIDEO_SDLC_RAIZ`) |
| Vídeo | 2,5D em Python + ffmpeg | **`video_gerar`** (Veo) para os clipes do plano; 2,5D continua para telas e montagem |
| Chave | `az login` | `GEMINI_API_KEY` no ambiente do servidor (o agente nunca a vê) |

**Decisões de escopo (ADR-002)**

- **Imagens:** o caminho principal é texto para vídeo, sem fase de imagens. Placas viram *âncoras opcionais* (primeiro quadro do
  clipe), só se o teste mostrar que a atleta, a faixa ou a medalha variam entre clipes. O FLUX/Azure sai do caminho principal.
  O código do FLUX continua na V2 (`imagem_gerar` e `imagens_gerar_lote`) para o caso das âncoras.
- **Voz:** separada do vídeo, com dois provedores à escolha por `VOZ_PROVEDOR`: `azure` (padrão, Azure Speech Dragon HD) ou `gemini`
  (Gemini TTS, só a chave do Gemini). Ver "Voz do Gemini" abaixo.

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

- `placa_inicial` (opcional): âncora aprovada no G3, usada como primeiro quadro (imagem para vídeo). Ajuda a manter a atleta e
  a medalha consistentes. **Sem ela, o clipe é texto para vídeo e exige só o G2** (caminho principal da V2; o validador só avisa
  que a personagem pode variar). Um plano com `takes_por_placa` zerado e clipes sem placa inicial valida sem erros.
- `duracao_s`: 4, 6 ou 8 (confirmar na documentação do modelo). `takes`: de 1 a 6, refações incluídas.
- O custo entra na estimativa do G2 (`video_usd`) e na trava de teto. Preço de referência: US$ 0,12/s (Veo 3.1 Fast,
  1080p). Sobrescreva em `v2/projetos/precos.json`: `{"veo": {"por_segundo_usd": 0.05}}`.
- Exemplo completo: `v2/modelos/plano_midia.exemplo.json`.

## Caminho de placas por IA externa (`controle.video.geracao = "placas"`, ADR-003)

```json
"controle": {
  "takes_por_placa": {"F1": 2, "M0": 2},
  "video": {"geracao": "placas", "clipes": [
    {"id": "V1", "cena": "C1", "placa_inicial": "F1", "duracao_s": 4, "takes": 1, "movimento": "push_in"}
  ]}
}
```

1. `placas_pacote` grava `entrega/pacote_placas.md` (texto para colar no Copilot, ChatGPT ou Gemini, com nome de cada arquivo).
2. A pessoa salva as imagens em `assets/placas/brutas/<placa>_t<take>.png` (sufixo `_<app>` ou subpasta por app para comparar).
3. `placas_importar` confere nome, take, orientação e tamanho. As escolhidas vão para `assets/placas/aprovadas/<placa>.png` → G3.
4. `python -m nucleo_video.clipes_de_placas --projeto projetos/<slug>`: um clipe 2,5D por placa
   (`push_in`, `pull_out`, `pan_esquerda`, `pan_direita`, `subir`, `descer`, `parado`) em `assets/clipes/brutos/` → escolhidos em
   `assets/clipes/aprovados/` → prévia com `python -m nucleo_video.juntar_clipes --projeto … --cenas C2,C3` → G4.
5. `python -m nucleo_video.juntar_clipes --projeto …`: vídeo sem legenda e sem voz em `renders/video_mudo/` → G5.
6. `… --legendar renders/video_mudo/<arquivo>.mp4`: textos queimados em `renders/legendado/` + `.srt` → **G5L** → voz (G6) → G7.

Custo de API zero (imagens e vídeo ficam fora do teto). `imagem_gerar`, `imagens_gerar_lote`, `video_gerar` e `video_pacote` recusam este caminho.

## Placas em lote: `imagens_gerar_lote(slug, placas=None, takes=None)`

Gera todas as takes das placas do plano numa chamada só (uma permissão no cliente em vez de uma por imagem); `placas` e
`takes` restringem o lote. Mesmas regras de `imagem_gerar` para cada take. As chamadas são sequenciais, com intervalo de
`VIDEO_SDLC_LOTE_INTERVALO_S` segundos (padrão 13, para 5 solicitações por minuto). Antes de começar confere se o lote
cabe no teto. Se uma take der resultado **incerto** ou trava de idempotência, o lote para ali e devolve `travada` e
`restantes`: a pessoa confere no portal, libera a chave com `video-sdlc-v2-aprovar --liberar-chave` se não houve cobrança,
e o lote é chamado de novo (as concluídas são reaproveitadas sem custo). Falha sem cobrança só entra em `falhas`.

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
PYTHONPATH=src python -m pytest -q    # 31 testes, modo simulação
```

### Claude Code na V2

**`.env`:** o Claude Code não carrega `.env`. O servidor da V2 lê o `v2/.env` sozinho ao iniciar (sem sobrescrever variáveis já definidas no terminal
e sem imprimir valores). Depois de editar o `.env`, reconecte o servidor (`/mcp` no Claude Code) ou reabra o `claude`.

Abra o Claude Code **dentro de `v2/`** (`cd v2 && claude`). Ele lê `v2/.mcp.json` (servidor `video-sdlc-v2`), `v2/CLAUDE.md` e
`v2/.claude/` (agentes, comandos, skill e permissões com o prefixo `mcp__video-sdlc-v2__*`), e usa o hook de `v2/scripts/hooks/`,
que bloqueia aprovação de gates e edição de `.sdlc/` pelos agentes. Os projetos ficam em `v2/projetos/`.
`VIDEO_SDLC_RAIZ` padrão: `./projetos` (relativo a `v2/`).

## Voz do Gemini (`VOZ_PROVEDOR=gemini`)

- Provedor `provedores/fala_gemini.py`, com a mesma interface da Azure: mesmas ferramentas (`voz_audicao`, `voz_producao`), mesmo
  registro de custo e idempotência (provedor `fala_gemini` no resumo de custos). Saída: WAV 48 kHz mono, como na Azure.
- Modelo: `GEMINI_MODELO_VOZ`. Vozes: nomes pré-definidos do Gemini (padrão da audição: `Kore`, `Aoede`, `Leda`); defina as suas em
  `controle.voz.vozes_audicao` do plano. A voz escolhida no G6 é um texto livre (ex.: `Kore`).
- Ritmo: sem SSML; se quiser controlar, use `GEMINI_VOZ_ESTILO` (ex.: "Say in a calm documentary tone at a steady pace"). A duração é menos
  previsível que na Azure: `voz_producao` avisa quando uma fala não cabe na cena (limite do projeto: cada fala em até 2,7 s).
- Preço de referência: US$ 20 por milhão de caracteres (valor conservador; a cobrança real é por token de áudio). Sobrescreva em
  `precos.json`: `{"fala_gemini": {"por_milhao_caracteres_usd": 10}}`.
- **Não verificado:** o ID do modelo, os nomes das vozes e o formato exato da resposta vêm do que se conhece da API, não da documentação
  oficial (inacessível ao escrever). Os testes usam um servidor HTTP falso. Ouça as vozes no Google AI Studio antes de escolher.
- Troca de provedor no meio do projeto: as falas já geradas ficam registradas por provedor; gere a audição de novo ao trocar.

## Teste de validação antes de produzir um vídeo inteiro

1. Confirmar a documentação oficial (lista abaixo).
2. Gerar 2 ou 3 clipes só com texto, no Lite, com o bloco fixo de prompt da atleta.
3. Olhar a consistência (atleta, faixa azul-marinho, medalha lisa com fita cinza, mãos, texto indevido). Se variar, criar âncoras
   só para as cenas que variam e usar `placa_inicial`.

## Antes do primeiro uso real (não verificado)

O provedor `provedores/veo.py` foi escrito com base em documentação de terceiros, porque a página oficial do Gemini API
não pôde ser lida. Confirme: nome do campo da imagem inicial (`image.bytesBase64Encoded`), suporte a 9:16, durações
permitidas, ID atual do modelo (`GEMINI_MODELO_VIDEO`), por quanto tempo o arquivo fica disponível e os preços.
Teste um clipe com o modelo Lite antes de gastar mais. Em caso de HTTP 400 nada é cobrado.

## Ainda não feito

- (Feito) Fluxo de gates sem imagens: o G3 fica dispensado quando o plano aprovado não tem âncoras (ver `v2/CLAUDE.md`).
- (Feito) O G4 também protege `assets/clipes/aprovados/`: trocar um clipe escolhido depois do G4 invalida o gate.
- Audição real da voz Azure (ainda só simulada) e, se a pessoa quiser, comparação com a voz do Gemini TTS.
