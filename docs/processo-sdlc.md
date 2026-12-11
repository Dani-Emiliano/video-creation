# Processo: SDLC de vídeo realista

Este documento formaliza o fluxo de produção de vídeo realista como um ciclo de
vida com fases, artefatos versionados, revisões por agentes e **gates de aprovação humana**. Segue a
lógica APQC 3.0 (*Market and Sell*): definição → planejamento → produção → revisão.

## Princípios
1. **Artefato antes de avançar.** Cada fase termina num arquivo concreto, versionado e revisado.
2. **Aprovação amarrada ao conteúdo.** O gate guarda o hash SHA-256 do artefato. Mudou o arquivo, a aprovação cai.
3. **Gasto controlado.** Só o servidor MCP chama serviços pagos, só com o plano aprovado, dentro do teto, com registro antes da chamada e chave de idempotência.
4. **Segredos fora do agente.** O token do Azure é obtido em memória pelo processo do servidor (`az login` da pessoa). O agente nunca vê token nem chave.
5. **Ensaio grátis.** O modo `simulacao` percorre o fluxo inteiro com imagens e vozes de marcação, sem custo.
6. **Local quando der.** Retoques, telas, animação e montagem são programas locais (sem custo de IA).

## Papéis (RACI resumido)
| Papel | Tipo | Responsável por | Aprova? |
|---|---|---|---|
| Pessoa solicitante/aprovadora | Humano | pedido, respostas do briefing, todas as decisões | **Sim, G1–G7** |
| analista-briefing | Agente | `definicao/briefing.md` | Não |
| roteirista-visual | Agente | `definicao/roteiro.md` | Não |
| revisor-definicao | Agente | parecer da definição | Não |
| diretor-midia | Agente | `plano/plano_midia.json` | Não |
| revisor-video | Agente | pareceres de plano, placas, prévia, vídeo mudo e final | Não |
| engenheiro-producao | Agente | geração, scripts locais, montagem, voz, mix, QA | Não |
| servidor MCP `video-sdlc` | Programa | estado, gates, custos, chamadas pagas, QA objetivo | Não (registra) |

## Fases

### Fase 1 · Definição → **G1 Roteiro aprovado**
- Entradas: pedido + arquivos de referência.
- Atividades: perguntas de briefing à pessoa → briefing consolidado → roteiro cena a cena → revisão.
- Saídas: `definicao/briefing.md`, `definicao/roteiro.md`, `definicao/pareceres/*.json`.
- Critérios do gate: público e mensagem batem com o briefing; cenas cabem na duração; nada promete dado real.

### Fase 2 · Planejamento → **G2 Plano de mídia e teto de custo**
- Atividades: roteiro → plano de mídia JSON (placas com prompt/seed/takes, cenas com tempos, telas, falas, legendas, vozes de audição, teto).
- Formato oficial: plano por cenas mais o bloco `controle` (ver `modelos/plano_midia.exemplo.json`).
- Checagens automáticas (`plano_validar`): schema; cenas contínuas; quadros e mapa de quadros iguais aos tempos; um prompt por placa, com limite de palavras, bloco negativo e blocos de continuidade literais; SRT igual a `legenda_pt` e nos tempos das cenas; fala dentro da cena e ritmo; caixas dentro do quadro e fora da faixa da legenda; takes de todas as placas; custo ≤ teto.
- `plano_linha_do_tempo` entrega tempos, quadros, textos de tela, legendas e falas já em números para os scripts.
- Saídas: `plano/plano_midia.json`, `plano/pareceres/*.json` (obrigatório).
- Critérios do gate: validador sem erros, parecer lido, teto aceito.

### Fase 3 · Imagens → **G3 Placas aprovadas**
- `imagens_gerar_lote` (exige G2) é o caminho padrão: gera todas as takes do plano numa chamada só, com **uma** permissão
  no cliente (`placas=[...]` e `takes=[...]` restringem o lote). `imagem_gerar` continua para refazer uma take avulsa.
  As duas usam só prompts/takes/seeds do plano aprovado, registram antes de chamar e reaproveitam o que já foi concluído.
- O lote chama o FLUX em sequência, com intervalo entre as chamadas (`VIDEO_SDLC_LOTE_INTERVALO_S`, padrão 13 s, para uma
  implantação de 5 solicitações por minuto). A chamada demora (conte uns 30 s por imagem): não a repita enquanto ela roda
  e não dispare `imagem_gerar` em paralelo.
- Antes de começar, o lote confere se cabe inteiro no teto; se não couber, não gera nada e diz quanto falta.
- **Quando o lote para numa take** (`travada` no resultado: resultado incerto ou trava de idempotência), ele não tenta as
  seguintes e devolve as `restantes`. O agente para e avisa a pessoa; ela confere no portal do Azure se houve cobrança e,
  se não houve, libera a chave com `video-sdlc-aprovar --liberar-chave`. Depois é só chamar o lote de novo: as concluídas
  voltam como `reaproveitadas`, sem custo. Enquanto a pessoa confere, as outras placas podem seguir com `placas=[...]`.
- Falha **sem cobrança** (recusa do serviço, sem conexão) não para o lote: fica em `falhas` e é refeita ao repetir a chamada.
- Retoques locais: cor da marca, apagar letras soltas, controle de cor.
- Saídas: `assets/placas/brutas/`, `assets/placas/aprovadas/<PLACA>.png`, parecer `placas`.

### Fase 4 · Telas e animação → **G4 Teste animado**
- Telas fictícias, homografia no monitor/tablet, medição de legibilidade (≥ 30–32 px), teste animado das cenas difíceis.
- Saídas: `assets/telas/`, `renders/previa/*.mp4`, parecer `previa`.

### Fase 5 · Montagem → **G5 Vídeo sem voz**
- Todos os quadros (paralelo), legendas, grafismos, créditos; H.264 no tamanho/fps do plano; folha de contato.
- Saídas: `renders/video_mudo/*.mp4`, `qa/contato.png`, parecer `video_mudo`.

### Fase 6 · Voz → **G6 Voz escolhida**
- `voz_audicao` (exige G5): mesma frase com as vozes candidatas. A pessoa escolhe **no formulário do gate** (a voz fica gravada no gate).
- `voz_producao` (exige G6): uma fala por cena com a voz escolhida; avisa se alguma fala não cabe na cena.
- `audio_mixar`: falas nos tempos das cenas, −16 LUFS / −1 dBTP, fades, junta ao vídeo sem recodificar a imagem.

### Fase 7 · Revisão final → **G7 Versão final**
- `qa_final`: resolução, fps, duração, codec, presença de áudio, loudness, créditos; grava `qa/relatorio_qa.json` com o hash de `renders/final/`.
- O G7 só abre se o QA passou e `renders/final/` não mudou depois do QA.

## Estados de um gate
`pendente` → `valido` (aprovado e requisitos válidos) → `invalidado` (artefato mudou) ou bloqueado (um requisito caiu).
Reprovar apaga a aprovação e registra a observação no histórico.
