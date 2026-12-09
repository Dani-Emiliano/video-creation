# ADR-001 · Animação 2,5D em Python + ffmpeg, sem Blender

- **Status:** aceita
- **Contexto:** vídeos de ~30 s, feitos de fotos realistas estáticas, com movimentos de câmera simples (push-in, paralaxe, zoom em tela) e grafismos 2D.
- **Opções:** (a) cena 3D no Blender com as fotos como texturas; (b) animação 2,5D por camadas em Python (Pillow/numpy/OpenCV) e codificação com ffmpeg.
- **Decisão:** (b).
- **Motivos:** mais barato e rápido para 30 s; determinístico e versionável (tudo é script); roda em qualquer máquina com Python; fácil de ajustar quadro a quadro; o agente consegue escrever e testar.
- **Consequências:** movimentos de câmera 3D reais (órbita, troca de perspectiva) ficam fora. Se um vídeo precisar disso, abrir ADR nova e pedir aprovação da pessoa antes de usar o Blender.
