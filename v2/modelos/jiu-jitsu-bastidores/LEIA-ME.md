# Jiu-jitsu: da medalha aos bastidores — pacote para a V2

Material do projeto de teste, versionado aqui porque `projetos/` não vai para o Git.

| Arquivo | O que é |
|---|---|
| `briefing.md` | briefing consolidado |
| `roteiro.md` | roteiro v3.2, o mesmo aprovado no G1 do projeto de teste da versão original |
| `plano_midia.json` | plano **adaptado para a V2**: sem placas de imagem (`takes_por_placa` zerado), 9 clipes de 4 s (V1 a V9, um por cena C1 a C9), 22 takes, 720p, 9:16, vozes `Kore`/`Aoede`/`Leda` (Gemini TTS) |

A cena C9B (crédito "Dados ilustrativos.") não tem clipe: fundo escuro e texto feitos por programa na montagem.
Custo estimado: ~US$ 10,60 de US$ 15 (preços de referência de blogs de terceiros; confirme os oficiais).

## Como começar na V2 (PowerShell, a partir de `video-creation\v2`)

1. `.env` pronto (veja `v2\README.md`), com `VIDEO_SDLC_MODO=simulacao` no primeiro ensaio. Abra `claude` dentro de `v2`.
2. Peça: "Crie o projeto `jiu-jitsu-bastidores` (30 s, teto US$ 15, narração en-US, legendas pt-BR)".
3. Copie os arquivos para o projeto criado:
   ```powershell
   Copy-Item modelos\jiu-jitsu-bastidores\briefing.md projetos\jiu-jitsu-bastidores\definicao\
   Copy-Item modelos\jiu-jitsu-bastidores\roteiro.md  projetos\jiu-jitsu-bastidores\definicao\
   Copy-Item modelos\jiu-jitsu-bastidores\plano_midia.json projetos\jiu-jitsu-bastidores\plano\
   ```
4. G1 (você aprova pelo formulário) → peça `/video-avancar` para o plano (revisão + G2).
5. **Ensaio em simulação até o G5/G6** para conferir a instalação (custo zero).
6. Para o real: `VIDEO_SDLC_MODO=real`, `GEMINI_API_KEY` preenchida, e **teste de consistência** antes de gastar tudo:
   `GEMINI_MODELO_VIDEO` no modelo Lite, gere só os takes 1 de V1, V3 e V9 e compare (atleta, faixa azul-marinho, medalha lisa com fita cinza).
7. Se a consistência falhar, voltar ao plano: criar âncoras (`placa_inicial`) e pedir o G2 de novo.

## Atenção
- Mudar o plano depois do G2 invalida a aprovação. Mudar o modelo do Veo no `.env` não invalida, mas muda o custo real.
- O G3 ainda é exigido pelo servidor, mesmo sem placas: se travar, avise (limitação conhecida da V2).
- A montagem em `nucleo_video` ainda não lê clipes: cada cena precisa de uma função em `scripts/cenas.py` (veja a skill, seção 4b).
- 1080p no Veo pode exigir clipes de 8 s; por isso o plano usa 720p. Confirme na documentação oficial.
