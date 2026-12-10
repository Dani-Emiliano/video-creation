---
description: Mostra em que ponto do SDLC está um projeto de vídeo (ou lista todos)
argument-hint: [slug]
---

Se "$ARGUMENTS" estiver vazio, chame `projeto_listar` e mostre uma tabela (slug, título, próximo gate).
Senão, chame `projeto_status` para "$ARGUMENTS" e mostre:
- uma linha por gate (✅ válido, ⏳ pendente, ⚠️ invalidado, 🔒 bloqueado por requisito);
- "📍 Você está aqui": a fase atual e o que falta para o próximo gate;
- custos: comprometido, teto e restante; modo (simulação ou real);
- os 5 eventos mais recentes do histórico.
