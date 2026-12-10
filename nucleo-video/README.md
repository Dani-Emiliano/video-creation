# nucleo_video

Biblioteca comum do SDLC de vídeo realista. Os scripts de um projeto contêm só o que é do vídeo:
curvas e composição de cada cena. Tempos e textos vêm do plano aprovado.

```bash
pip install -e "nucleo-video[dev]"
```

```bash
pytest -q nucleo-video
```

| Módulo | O que faz |
|---|---|
| `homografia` | Quad validado, matriz H, UI distorcida para os 4 cantos, desfoque de movimento |
| `camera` | Câmera 2D igual para a placa e para os cantos; composição do quadro |
| `tela` | Detecta a tela preta, salva e lê os cantos em JSON, refinamento pelos lados |
| `retoque` | Desfocar e apagar regiões da placa |
| `camadas` | Sobrepor, misturar, máscaras |
| `curvas` | Suavização, rampas, janelas, Bézier |
| `tempo` | Quadro ↔ segundo, versão esticada (45 s), cortes de cena a partir do plano |
| `plano` | Lê o plano aprovado: cortes, quadros, eventos, textos de tela, legendas (SRT), falas, prompts; `conferir()` |
| `textos` | Gera as camadas TXT e LEG direto do plano, com aviso de estouro |
| `marca` | Cores e fontes num `marca.json`, com alternativa de fonte fora do Windows |
| `ui` | `Tela`: desenho com registro de cada texto; lista de estouros |
| `legibilidade` | Mede o corpo exibido, calcula o zoom de leitura e **reprova** abaixo do mínimo |
| `codificador` | Um único comando ffmpeg (BT.709 + `setparams`), por pasta ou por pipe; conferência com ffprobe |
| `montagem_basica` | Vídeo ou prévia só com o plano (placa, push-in, TXT, LEG); cenas próprias do projeto por registro |
| `render` | Quadros em paralelo → pipe do ffmpeg, em ordem; folha de contato |
| `clipes_de_placas` | Placa aprovada → clipe 2,5D com o `movimento` do plano (caminho `placas`, ADR-003) |
| `juntar_clipes` | Clipes aprovados → vídeo sem legenda no tempo das cenas (cena sem clipe = fundo escuro); `--legendar` queima TXT/LEG e grava o .srt |

## Garantias cobertas por teste

- **A tela não escorrega**: com a câmera em movimento, os cantos calculados caem a menos de 1 px de onde a
  tela da placa realmente foi parar.
- **Cor**: todo vídeo sai H.264 High, yuv420p, BT.709, faixa tv. `conferir()` reprova o que sair diferente.
- **Sem vídeo pela metade**: se um quadro falha no meio do render, o arquivo de saída é apagado.
- **Sem sobra de rodada anterior**: a codificação por pasta usa só o intervalo pedido e acusa quadro faltando.
- **Erros com nome**: quad torto (`QuadInvalido`), placa sem tela (`TelaNaoEncontrada`), texto pequeno
  (`Ilegivel`), fonte ausente (`FonteNaoEncontrada`).

## Limites conhecidos

- Fora do Windows não há Segoe UI: os testes usam DejaVu, e as larguras de texto mudam com a fonte.
- `tela.detectar` com o método padrão fica alguns pixels para dentro do canto real; `refinar=True` chega a ~1 px.
