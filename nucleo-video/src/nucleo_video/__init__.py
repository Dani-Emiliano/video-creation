"""Biblioteca comum do SDLC de vídeo realista (animação 2,5D em Python + ffmpeg, ADR-001).

Módulos:
  homografia   quad validado, matriz H, UI distorcida para os 4 cantos da tela
  camera       transform 2D (escala + translação) igual para a placa e para os cantos
  tela         detecção da tela preta na placa, cantos salvos em JSON
  retoque      desfocar e apagar regiões da placa (sem custo)
  camadas      sobrepor e misturar camadas RGBA
  curvas       suavização, rampas, janelas de opacidade, Bézier
  tempo        quadros ↔ segundos, esticamento de trechos de leitura, cortes de cena
  marca        cores e fontes do projeto (marca.json)
  ui           Tela: desenho com registro de cada texto (caixa e corpo em px)
  legibilidade medir, zoom necessário e checagem com reprovação
  codificador  UM comando ffmpeg (H.264 high, yuv420p, BT.709, setparams), por pasta ou por pipe
  render       quadros em paralelo → pipe do ffmpeg; folha de contato
"""
__version__ = "0.1.0"
