# video-sdlc · SDLC de vídeo realista com MCP (Claude Code → GitHub Copilot)

Um processo repetível para produzir vídeos curtos realistas com agentes de IA e aprovação humana:
**7 fases, 7 gates de aprovação humana**, agentes especializados e um servidor MCP que guarda o
estado, controla o custo e é a única porta para o Azure (FLUX para fotos, Speech para voz).

```
Pedido ─► 1 Definição ─G1─► 2 Plano ─G2─► 3 Imagens ─G3─► 4 Telas/animação ─G4─►
          5 Montagem ─G5─► 6 Voz ─G6─► 7 Revisão final ─G7─► vídeo final
```

## O que tem aqui
| Pasta/arquivo | O quê |
|---|---|
| `nucleo-video/` | Biblioteca comum `nucleo_video`: homografia de telas, câmera 2D, UI com registro de textos, leitura do plano (tempos, textos, legendas), legibilidade, linha do tempo, codificação BT.709 e render por pipe |
| `servidor-mcp/` | Servidor MCP `video-sdlc` (Python). 18 ferramentas: projeto, plano (validação e linha do tempo), pareceres, gates, imagens, voz, mix, QA, custos |
| `.claude/agents/` | 6 agentes: analista-briefing, roteirista-visual, revisor-definicao, diretor-midia, revisor-video, engenheiro-producao |
| `.claude/commands/` | `/video-novo`, `/video-avancar`, `/video-gate`, `/video-status` |
| `.claude/skills/video-realista/` | Receitas: prompts de foto, retoques, homografia, 2,5D, legendas, loudness |
| `.claude/settings.json` | Permissões (pago = pergunta sempre; aprovar gate = proibido ao agente) + hook |
| `CLAUDE.md` | Regras do processo para o Claude |
| `.github/`, `.vscode/mcp.json` | **Gerados** para o Copilot por `scripts/replicar_copilot.py` |
| `docs/` | Processo completo, ADR-001 (2,5D × Blender), guia de replicação no Copilot |
| `modelos/plano_midia.exemplo.json` | Exemplo fictício do formato oficial do plano (cenas, prompts, legendas e o bloco `controle` com teto e takes) |

## Como os controles funcionam
- **Gate amarrado ao conteúdo**: a aprovação guarda o SHA-256 do artefato. Editou o roteiro ou o plano depois de aprovar? O gate cai para `invalidado` e tudo que depende dele trava.
- **Só humano aprova**: `gate_aprovar` abre um formulário MCP (*elicitation*) para a pessoa, que digita o nome e o slug do projeto. Alternativa: `video-sdlc-aprovar` no terminal dela. O agente é proibido de rodar esse comando e de mexer em `.sdlc/` (regras + hook).
- **Dinheiro sob controle**: `imagem_gerar`, `imagens_gerar_lote` e `voz_*` só usam o que está no plano aprovado (prompt, takes, seed), checam o teto, **registram antes de chamar** e usam chave de idempotência (repetir não paga de novo; reserva sem conclusão trava e avisa). `imagens_gerar_lote` gera todas as takes do plano numa chamada só (uma permissão no cliente), em sequência e dentro do limite de solicitações por minuto; se uma take der resultado incerto, o lote para ali e devolve o que falta (veja a Fase 3 em `docs/processo-sdlc.md`).
- **Token fora do agente**: o servidor pega o token do Azure em memória com o `az login` de quem o executa.
- **Ensaio grátis**: `VIDEO_SDLC_MODO=simulacao` (padrão) gera imagens e vozes de marcação e percorre G1→G7 sem custo.

## Começar (Claude Code)
```bash
pip install -e "nucleo-video[dev]" -e "servidor-mcp[azure,dev]"
```
```bash
python scripts/verificar_instalacao.py
```
O verificador confere Python, ffmpeg, fontes, a configuração dos agentes e se o servidor MCP sobe do jeito que o
Claude Code o inicia. Não gasta nada. Depois abra o Claude Code na raiz do repositório, aprove o servidor
`video-sdlc` e rode:
```
/video-novo meu_video "Título do vídeo" caminho/para/referencia.html
```
O primeiro vídeo deve ser um **ensaio em simulação**: siga [`docs/ensaio-simulacao.md`](docs/ensaio-simulacao.md).

Para gastar de verdade: `az login`, copie `.env.exemplo` para `.env`, preencha `AZURE_*` e
`VIDEO_SDLC_MODO=real`, reinicie o servidor MCP e rode `python scripts/verificar_instalacao.py --real`.
O servidor lê o `.env` sozinho (o agente continua proibido de abri-lo); variáveis do terminal têm prioridade.
Confira os preços em `projetos/precos.json` (os padrões são só referência).

> Se o comando `python` não existir na sua máquina, troque por `python3` em `.mcp.json` e rode o script de replicação.

## Replicar no GitHub Copilot
```bash
python scripts/replicar_copilot.py
```
Detalhes e diferenças em [`docs/replicar-copilot.md`](docs/replicar-copilot.md).

## O que ajustar antes do primeiro uso real
1. **Corpo da requisição do FLUX**: o padrão é a rota BFL do Azure AI Foundry. O servidor aceita resposta com a imagem em base64, resposta assíncrona (`polling_url`) e resposta com URL de download. Se a sua implantação for diferente, ajuste `_corpo` e `_extrair` em `provedores/flux.py`. Teste com uma imagem só antes de rodar um plano inteiro.
2. **Preços** em `projetos/precos.json`.
3. **Vozes HD** disponíveis na sua região (`controle.voz.vozes_audicao` no plano).
4. **Fontes**: fora do Windows não há Segoe UI; aponte a fonte do projeto em `projetos/<slug>/marca.json`.
