# Replicar no GitHub Copilot

A fonte da verdade é a configuração do Claude Code. O script `scripts/replicar_copilot.py` gera os
equivalentes do Copilot; a CI (`.github/workflows/ci.yml`) falha se alguém esquecer de rodá-lo.

```bash
python scripts/replicar_copilot.py
```

## Equivalências
| Claude Code | GitHub Copilot (VS Code, modo agente) | Observação |
|---|---|---|
| `CLAUDE.md` | `.github/copilot-instructions.md` | instruções sempre carregadas |
| `.claude/agents/*.md` (subagentes) | `.github/agents/*.agent.md` (agentes personalizados) | ferramentas mapeadas; ganham **handoffs** (botões para passar à próxima fase) |
| fluxo principal + `/video-avancar` | `coordenador-video.agent.md` | no Copilot o coordenador é um agente explícito |
| `.claude/commands/*.md` | `.github/prompts/*.prompt.md` | `$ARGUMENTS` vira `${input:argumentos}`; rodam no agente coordenador |
| `.claude/skills/video-realista` | `.github/skills/video-realista` | mesmo formato (Agent Skills) |
| `.mcp.json` | `.vscode/mcp.json` | lê `.env` via `envFile` |
| `permissions` + hook em `.claude/settings.json` | `.github/hooks/guarda-gates.json` + aprovação de ferramentas no VS Code | ver abaixo |

Mapa de ferramentas: `Read→read`, `Glob/Grep→search`, `Write/Edit→edit`, `Bash→execute`,
`mcp__video-sdlc__X→video-sdlc/X`. Ajuste `MAPA_FERRAMENTAS` no script se sua versão do Copilot usar outros nomes.

## Passo a passo no VS Code
1. `pip install -e "servidor-mcp[azure]"` no mesmo Python que o VS Code vai usar.
2. Copie `.env.exemplo` para `.env`.
3. Abra o repositório no VS Code. Em `.vscode/mcp.json`, clique em **Start** no servidor `video-sdlc` e confie nele.
4. No chat, escolha o agente **coordenador-video** e digite `/video-novo piloto_c "Título"`.
5. Nas ferramentas pagas (`imagem_gerar`, `imagens_gerar_lote`, `voz_*`) e no `gate_aprovar`, **não** marque "sempre permitir": a confirmação por chamada é parte do controle.

## Diferenças que importam
- **Formulário do gate**: o `gate_aprovar` usa *elicitation* do MCP. O VS Code mostra o formulário; se a sua versão não mostrar,
  a ferramenta devolve o comando `video-sdlc-aprovar` para a pessoa rodar no terminal dela.
- **Proteção do estado**: o Claude Code tem regras `deny` + hook. No Copilot, o hook `.github/hooks/guarda-gates.json`
  usa o mesmo script; confira se a sua versão do Copilot já executa hooks de repositório. Se não, a proteção principal
  continua valendo: o hash do artefato e o formulário humano ficam no servidor, não no agente.
- **Copilot coding agent (na nuvem, via issue/PR)**: não use para as fases 3–7. Ele não tem o `az login` da pessoa,
  não abre formulário de gate e rodaria em outra máquina. Use-o, no máximo, para evoluir o próprio servidor MCP e os scripts,
  com o servidor configurado em modo `simulacao` nas configurações do repositório.
