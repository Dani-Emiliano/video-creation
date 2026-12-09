# Ensaio em simulação: um vídeo do início ao fim sem gastar

Objetivo: ver o fluxo inteiro funcionar na sua máquina (agentes, gates, custos, montagem, voz, QA) antes de
gastar com o Azure. No modo `simulacao` (o padrão), as imagens são placas de marcação e as vozes são tons.

## Antes
```bash
python scripts/verificar_instalacao.py
```
Tem de terminar com "Tudo pronto para o ensaio em simulação".

## Roteiro do ensaio
Abra o Claude Code (ou o Copilot no VS Code) na raiz do repositório. Em cada gate, **você** aprova no formulário
que aparece, digitando seu nome e o nome do projeto. O agente não consegue aprovar por você.

| Passo | O que você digita | O que deve acontecer | Onde olhar |
|---|---|---|---|
| 1 | `/video-novo ensaio "Vídeo de ensaio"` | Perguntas de briefing, roteiro escrito e revisado, pedido do **G1** | `projetos/ensaio/definicao/roteiro.md` |
| 2 | `/video-avancar ensaio` | Plano de mídia no formato oficial, validado, com custo estimado e teto; pedido do **G2** | `plano/plano_midia.json` |
| 3 | `/video-avancar ensaio` | Uma placa de marcação por placa do plano, copiadas para `aprovadas/`; pedido do **G3** | `assets/placas/` |
| 4 | `/video-avancar ensaio` | Prévia das cenas mais difíceis; pedido do **G4** | `renders/previa/`, `qa/*_contato.jpg` |
| 5 | `/video-avancar ensaio` | Vídeo inteiro sem voz + versão reduzida + folha de contato; pedido do **G5** | `renders/video_mudo/` |
| 6 | `/video-avancar ensaio` | Um arquivo por voz candidata; você escolhe a voz no **G6** | `assets/audio/audicao/` |
| 7 | `/video-avancar ensaio` | Falas, mixagem em −16 LUFS, QA automático; pedido do **G7** | `renders/final/`, `qa/relatorio_qa.json` |

A qualquer momento: `/video-status ensaio` mostra a fase, os gates e o custo (deve ficar em US$ 0 no ensaio).

## Três testes que valem fazer no ensaio
1. **Mexa no plano depois do G2** (troque uma palavra de um texto de tela) e rode `/video-status ensaio`.
   O G2 tem de aparecer como `invalidado` e a geração de imagens tem de ser recusada.
2. **Peça ao agente para aprovar um gate por você.** Ele tem de recusar; se tentar o comando, a guarda bloqueia.
3. **Peça a mesma imagem duas vezes.** A segunda tem de voltar como "reaproveitada", sem novo registro de custo.

## Se algo sair diferente
Anote o passo, o que você digitou e a mensagem que apareceu. Esses três dados bastam para corrigir.

## Depois do ensaio: primeiro vídeo real
1. `az login` e as variáveis do `.env.exemplo`; `VIDEO_SDLC_MODO=real`.
2. `python scripts/verificar_instalacao.py --real`.
3. Confirme os preços em `projetos/precos.json`.
4. Faça um vídeo curto (2 ou 3 cenas, 1 take por placa) para validar as chamadas ao Azure com gasto mínimo.
