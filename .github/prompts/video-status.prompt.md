---
description: "Mostra em que ponto do SDLC está um projeto de vídeo (ou lista todos)"
agent: coordenador-video
argument-hint: "[slug]"
---
<!-- GERADO por scripts/replicar_copilot.py a partir de .claude/commands/video-status.md. Não edite aqui. -->
Se "${input:argumentos:[slug]}" estiver vazio, chame `projeto_listar` e mostre uma tabela (slug, título, próximo gate).
Senão, chame `projeto_status` para "${input:argumentos:[slug]}" e mostre:
- uma linha por gate (✅ válido, ⏳ pendente, ⚠️ invalidado, 🔒 bloqueado por requisito);
- "📍 Você está aqui": a fase atual e o que falta para o próximo gate;
- custos: comprometido, teto e restante; modo (simulação ou real);
- os 5 eventos mais recentes do histórico.
