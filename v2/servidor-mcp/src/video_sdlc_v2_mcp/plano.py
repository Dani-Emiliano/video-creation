"""Validação do plano de mídia (Gate 2) e estimativa de custo.

Formato oficial (`especificacoes_gerais`, `plano_midia[]`, `geracao_flux`,
`legendas.srt`, …) mais o bloco `controle` com os números que travam custo. A leitura fica em
`nucleo_video.plano`, a mesma que os scripts de produção usam.
Formato reduzido (`placas[]` + `cenas[]`): continua aceito para ensaios rápidos.

As ferramentas do servidor trabalham sobre `normalizar()`, uma visão única dos dois formatos.
"""
from __future__ import annotations

import json
import re
from importlib import resources
from pathlib import Path

import jsonschema
from nucleo_video import plano as leitor

TOLERANCIA_S = 0.05
DURACOES_CLIPE_S = (4, 6, 8)  # confirme na documentação do modelo de vídeo escolhido
RESOLUCOES_VIDEO = ("720p", "1080p")
# "api": o servidor gera os clipes (video_gerar, pago). "manual": o servidor entrega o pacote de prompts (video_pacote)
# para a pessoa gerar num app de vídeo por assinatura, e depois confere os arquivos (video_importar). Custo de API zero.
# "placas": a pessoa gera as PLACAS (imagens) numa IA externa (placas_pacote / placas_importar) e o Python
# transforma cada placa aprovada num clipe 2,5D (nucleo_video.clipes_de_placas). Custo de API zero.
GERACOES_VIDEO = ("api", "manual", "placas")
DURACAO_MAX_MANUAL_S = 15
# Movimentos de câmera 2,5D aceitos no modo "placas" (ver nucleo_video.clipes_de_placas.MOVIMENTOS).
MOVIMENTOS_PLACA = ("push_in", "pull_out", "pan_esquerda", "pan_direita", "subir", "descer", "parado")
# Palavras que indicam pedido de texto dentro da imagem gerada (risco: texto ilegível/errado).
_RE_TEXTO = re.compile(r"[\"“”'].{2,}[\"“”']|\b(text|written|caption|logo|sign that says|lettering)\b", re.I)
_RE_SEM_TEXTO = re.compile(r"\b(no|without) (text|words|letters|lettering|logos?)\b|sem (texto|logos?)", re.I)


def formato(plano: dict) -> str:
    return "oficial" if "plano_midia" in plano else "reduzido"


def schema(qual: str = "oficial") -> dict:
    nome = {"oficial": "plano_midia", "reduzido": "plano_reduzido"}[qual]
    return json.loads(resources.files("video_sdlc_v2_mcp").joinpath(f"schemas/{nome}.schema.json").read_text("utf-8"))


def normalizar(plano: dict) -> dict:
    """Visão única usada pelas ferramentas: projeto, duracao_s, fps, resolucao, teto_custo_usd, locucao,
    placas[{id, prompt, takes, largura, altura, seed?}], cenas[{id, inicio_s, duracao_s, placas, fala,
    inicio_fala_s, legenda, texto_na_tela}], creditos."""
    if formato(plano) == "reduzido":
        n = dict(plano, formato="reduzido")
        n["cenas"] = [dict(c, placas=[c["placa"]] if c.get("placa") else []) for c in plano.get("cenas", [])]
        n["clipes"], n["video"] = [], {}
        return n
    pm = leitor.PlanoMidia(plano)
    ctl = pm.controle
    img = ctl.get("imagem") or {}
    voz = ctl.get("voz") or {}
    loc = (plano.get("audio_geral") or {}).get("locucao") or {}
    falas = {f["cena"]: f for f in pm.falas()}
    uso = pm.uso_das_placas()
    cenas = []
    for c in pm.cenas:
        i, a = c["id_cena"], c.get("audio") or {}
        cenas.append({"id": i, "inicio_s": c["inicio_s"], "duracao_s": round(c["fim_s"] - c["inicio_s"], 4),
                      "descricao": c.get("descricao_visual", ""), "placas": [p for p, cs in uso.items() if i in cs],
                      "fala": a.get("fala"), "inicio_fala_s": falas[i]["inicio_s"] if i in falas else None,
                      "legenda": a.get("legenda_pt"), "texto_na_tela": pm.linhas_texto(i)})
    placas = []
    for p in pm.placas():
        item = {"id": p["id"], "prompt": p["prompt"], "takes": p["takes"] or 0,
                "largura": img.get("largura", pm.tam[0]), "altura": img.get("altura", pm.tam[1])}
        if p["seed"] is not None:
            item["seed"] = p["seed"]
        placas.append(item)
    cenas_aud = voz.get("cenas_audicao") or []
    frase = " ".join(falas[c]["texto"] for c in cenas_aud if c in falas)
    vid = ctl.get("video") or {}
    clipes = [{"id": c["id"], "cena": c.get("cena"), "prompt": c.get("prompt", ""), "placa_inicial": c.get("placa_inicial"),
               "duracao_s": c.get("duracao_s", 8), "takes": c.get("takes", 1), "seed": c.get("seed"),
               "negativo": c.get("negativo"), "movimento": c.get("movimento", "push_in")} for c in vid.get("clipes", [])]
    creditos = ctl.get("creditos") or " ".join(l for c in cenas for l in c["texto_na_tela"] if "ilustrativ" in l.lower())
    return {"formato": "oficial", "projeto": ctl.get("projeto"), "versao": plano.get("versao_plano"),
            "duracao_s": pm.duracao_s, "fps": pm.fps, "resolucao": list(pm.tam),
            "teto_custo_usd": ctl.get("teto_custo_usd"),
            "locucao": {"idioma": voz.get("idioma", "en-US"),
                        "vozes_audicao": voz.get("vozes_audicao") or loc.get("vozes_para_audicao") or [],
                        "frase_audicao": frase},
            "legendas": {"idioma": "pt-BR"}, "placas": placas, "cenas": cenas, "creditos": creditos,
            "video": {"resolucao": vid.get("resolucao", "1080p"), "proporcao": vid.get("proporcao", "9:16"),
                      "geracao": vid.get("geracao", "api"), "app": vid.get("app")},
            "clipes": clipes}


def _validar_oficial(plano: dict, precos: dict) -> dict:
    if "controle" not in plano:
        return {"ok": False, "avisos": [], "custo": None, "erros": [
            "falta o bloco 'controle': teto_custo_usd, imagem (largura, altura) e takes_por_placa em números. "
            "Sem ele o servidor não tem como travar o gasto. Veja modelos/plano_midia.exemplo.json."]}
    try:
        jsonschema.validate(plano, schema("oficial"))
        pm = leitor.PlanoMidia(plano)
    except jsonschema.ValidationError as e:
        caminho = "/".join(str(p) for p in e.absolute_path) or "(raiz)"
        return {"ok": False, "erros": [f"schema em {caminho}: {e.message}"], "avisos": [], "custo": None}
    except leitor.ErroDePlano as e:
        return {"ok": False, "erros": [str(e)], "avisos": [], "custo": None}
    erros, avisos = pm.conferir()
    takes = pm.controle["takes_por_placa"]
    ids = [p["id"] for p in pm.placas()]
    for pid in ids:
        if pid not in takes:
            erros.append(f"controle.takes_por_placa não diz quantas imagens a placa {pid} pode gerar (use 0 para nenhuma)")
    for pid in takes:
        if pid not in ids:
            erros.append(f"controle.takes_por_placa cita a placa {pid}, que não existe no plano")
    n = normalizar(plano)
    if not n["locucao"]["frase_audicao"] and any(c["fala"] for c in n["cenas"]):
        avisos.append("controle.voz.cenas_audicao não definido: a audição vai usar a fala da primeira cena")
    if not n["creditos"]:
        avisos.append("os créditos não mencionam 'dados ilustrativos'")
    _validar_clipes(n, erros, avisos)
    custo = estimar_custo(n, precos)
    if custo["total_usd"] > n["teto_custo_usd"]:
        erros.append(f"custo estimado US$ {custo['total_usd']:.2f} passa do teto US$ {n['teto_custo_usd']:.2f}")
    return {"ok": not erros, "erros": erros, "avisos": avisos, "custo": custo, "formato": "oficial"}


def _validar_clipes(n: dict, erros: list[str], avisos: list[str]) -> None:
    """Confere o bloco opcional controle.video.clipes (vídeo gerado pelo Gemini API / Veo)."""
    clipes = n.get("clipes") or []
    if not clipes:
        return
    geracao = n["video"].get("geracao", "api")
    manual = geracao == "manual"
    de_placas = geracao == "placas"
    if geracao not in GERACOES_VIDEO:
        erros.append(f"controle.video.geracao deve ser uma de {GERACOES_VIDEO}")
    if n["video"]["resolucao"] not in RESOLUCOES_VIDEO:
        erros.append(f"controle.video.resolucao deve ser uma de {RESOLUCOES_VIDEO}")
    ids = [c["id"] for c in clipes]
    if len(ids) != len(set(ids)):
        erros.append("ids de clipes repetidos")
    cenas = {c["id"]: c for c in n["cenas"]}
    placas = {p["id"] for p in n["placas"]}
    for c in clipes:
        i = c["id"]
        if not c["prompt"] and not de_placas:  # no modo placas o prompt é o da placa
            erros.append(f"clipe {i} sem prompt")
        if c["cena"] not in cenas:
            erros.append(f"clipe {i} aponta para a cena {c['cena']}, que não existe")
        if c["placa_inicial"] and c["placa_inicial"] not in placas:
            erros.append(f"clipe {i} usa a placa inicial {c['placa_inicial']}, que não existe no plano")
        if de_placas:
            if not c["placa_inicial"]:
                erros.append(f"clipe {i}: no modo 'placas' todo clipe precisa de placa_inicial (a imagem que ele anima)")
            if c["movimento"] not in MOVIMENTOS_PLACA:
                erros.append(f"clipe {i}: movimento '{c['movimento']}' desconhecido (use {MOVIMENTOS_PLACA})")
            if c["takes"] != 1:
                erros.append(f"clipe {i}: no modo 'placas' o clipe é feito por programa, sempre igual; use takes = 1 "
                             "(as variações ficam nos takes da placa)")
            if not isinstance(c["duracao_s"], (int, float)) or not 0 < c["duracao_s"] <= DURACAO_MAX_MANUAL_S:
                erros.append(f"clipe {i}: duração {c['duracao_s']}s fora da faixa 0–{DURACAO_MAX_MANUAL_S}s")
        elif manual:  # o app de vídeo decide as durações aceitas; só limitamos a faixa
            if not isinstance(c["duracao_s"], int) or not 1 <= c["duracao_s"] <= DURACAO_MAX_MANUAL_S:
                erros.append(f"clipe {i}: duração {c['duracao_s']}s fora da faixa 1–{DURACAO_MAX_MANUAL_S}s")
        elif c["duracao_s"] not in DURACOES_CLIPE_S:
            erros.append(f"clipe {i}: duração {c['duracao_s']}s não permitida (use {DURACOES_CLIPE_S})")
        if not de_placas and (not isinstance(c["takes"], int) or not 1 <= c["takes"] <= 6):
            erros.append(f"clipe {i}: takes deve ser de 1 a 6")
        cena = cenas.get(c["cena"])
        if cena and c["duracao_s"] + TOLERANCIA_S < cena["duracao_s"]:
            avisos.append(f"clipe {i} ({c['duracao_s']}s) é mais curto que a cena {c['cena']} ({cena['duracao_s']}s): "
                          "vai faltar imagem; use clipe mais longo ou corte a cena")
        if not c["placa_inicial"] and not de_placas:
            avisos.append(f"clipe {i} sem placa inicial: a atleta e a medalha podem variar entre clipes")


def carregar(caminho: Path) -> dict:
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def estimar_custo(plano: dict, precos: dict) -> dict:
    preco_img = precos["flux"]["por_imagem_usd"]
    preco_fala = (precos.get("fala_ativa") or precos["fala_hd"])["por_milhao_caracteres_usd"]
    n_imagens = sum(p.get("takes", 1) for p in plano.get("placas", []))
    falas = "".join(c.get("fala") or "" for c in plano.get("cenas", []))
    loc = plano.get("locucao", {})
    audicao = (loc.get("frase_audicao") or "") * len(loc.get("vozes_audicao") or [])
    # Margem para 2 regravações de locução completa.
    chars = len(audicao) + 3 * len(falas)
    geracao = (plano.get("video") or {}).get("geracao")
    # No modo "placas" as imagens são geradas pela pessoa numa IA externa: nada passa pela API nem pelo teto.
    custo_img = 0.0 if geracao == "placas" else round(n_imagens * preco_img, 4)
    custo_fala = round(chars / 1_000_000 * preco_fala, 4)
    seg_video = sum((c["takes"] if isinstance(c["takes"], int) else 0) * c["duracao_s"] for c in plano.get("clipes", []))
    manual = geracao in ("manual", "placas")
    custo_video = 0.0 if manual else round(seg_video * precos.get("veo", {}).get("por_segundo_usd", 0.12), 4)
    return {
        "imagens": n_imagens,
        "imagens_usd": custo_img,
        "caracteres_fala_com_margem": chars,
        "fala_usd": custo_fala,
        "video_segundos_com_takes": seg_video,
        "video_usd": custo_video,
        "video_geracao": {"manual": "manual (app por assinatura, fora do teto)",
                          "placas": "placas por IA externa + 2,5D em Python (fora do teto)"}.get(geracao, "api"),
        "total_usd": round(custo_img + custo_fala + custo_video, 4),
        "aviso": "Estimativa com preços de referência; confirme os preços (Azure e Gemini API) em precos.json.",
    }


def validar(plano: dict, precos: dict) -> dict:
    """Devolve {'ok', 'erros', 'avisos', 'custo'}. Erros bloqueiam o Gate 2; avisos vão para o revisor."""
    if formato(plano) == "oficial":
        return _validar_oficial(plano, precos)
    erros: list[str] = []
    avisos: list[str] = []
    try:
        jsonschema.validate(plano, schema("reduzido"))
    except jsonschema.ValidationError as e:
        caminho = "/".join(str(p) for p in e.absolute_path) or "(raiz)"
        return {"ok": False, "erros": [f"schema em {caminho}: {e.message}"], "avisos": [], "custo": None}

    ids_placas = [p["id"] for p in plano["placas"]]
    if len(ids_placas) != len(set(ids_placas)):
        erros.append("ids de placas repetidos")
    ids_cenas = [c["id"] for c in plano["cenas"]]
    if len(ids_cenas) != len(set(ids_cenas)):
        erros.append("ids de cenas repetidos")

    # Linha do tempo contínua, sem buracos nem sobreposição, somando a duração total.
    t = 0.0
    for c in sorted(plano["cenas"], key=lambda c: c["inicio_s"]):
        if abs(c["inicio_s"] - t) > TOLERANCIA_S:
            erros.append(f"cena {c['id']} começa em {c['inicio_s']}s, esperado {round(t, 3)}s (buraco ou sobreposição)")
        t = c["inicio_s"] + c["duracao_s"]
        if not (c.get("placa") or c.get("grafismo")):
            erros.append(f"cena {c['id']} não tem placa nem grafismo")
        if c.get("placa") and c["placa"] not in ids_placas:
            erros.append(f"cena {c['id']} usa a placa {c['placa']}, que não existe em 'placas'")
        if c.get("tela") and not c.get("dispositivo"):
            avisos.append(f"cena {c['id']} tem tela mas não diz o dispositivo (monitor/tablet) para a homografia")
        if c.get("fala"):
            # ~2,7 palavras/s é o teto confortável para locução em inglês.
            ritmo = len(c["fala"].split()) / c["duracao_s"]
            if ritmo > 2.7:
                avisos.append(f"cena {c['id']}: fala com {ritmo:.1f} palavras/s; acima de 2,7 tende a soar corrida")
    if abs(t - plano["duracao_s"]) > TOLERANCIA_S:
        erros.append(f"as cenas somam {round(t, 3)}s, mas a duração do plano é {plano['duracao_s']}s")

    for p in plano["placas"]:
        if p["id"] not in {c.get("placa") for c in plano["cenas"]}:
            avisos.append(f"placa {p['id']} não é usada por nenhuma cena (custo sem uso)")
        if _RE_TEXTO.search(_RE_SEM_TEXTO.sub("", p["prompt"])):
            avisos.append(f"placa {p['id']}: o prompt parece pedir texto na imagem; prefira gerar sem texto e compor depois")
        if not _RE_SEM_TEXTO.search(p["prompt"]):
            avisos.append(f"placa {p['id']}: inclua 'no text, no logos' no prompt para evitar letras soltas")

    if "ilustrativ" not in plano["creditos"].lower():
        avisos.append("os créditos não mencionam 'dados ilustrativos'")
    if plano["legendas"].get("altura_min_px", 30) < 30:
        avisos.append("altura mínima de legenda abaixo de 30 px em 1080p prejudica a leitura")

    custo = estimar_custo(plano, precos)
    if custo["total_usd"] > plano["teto_custo_usd"]:
        erros.append(f"custo estimado US$ {custo['total_usd']:.2f} passa do teto US$ {plano['teto_custo_usd']:.2f}")

    return {"ok": not erros, "erros": erros, "avisos": avisos, "custo": custo}


def chave_voz(texto: str) -> str:
    """Forma comparável de um nome de voz: como o nome do arquivo da audição, sem `.wav` e sem caixa."""
    t = re.sub(r"\.wav$", "", (texto or "").strip(), flags=re.IGNORECASE)
    return re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_").lower()


def resolver_voz(texto: str, candidatas: list[str]) -> str:
    """Devolve a voz da audição que corresponde ao que a pessoa escreveu no G6.

    Aceita o identificador exato (`pt-BR-FranciscaNeural`) ou o nome do arquivo da audição
    (`pt_BR_FranciscaNeural.wav`), com espaços e quebras de linha em volta. O texto vai direto para o
    provedor como nome da voz, então qualquer outra coisa é recusada aqui, antes de gastar.
    """
    chave = chave_voz(texto)
    if not chave:
        raise ValueError("informe a voz escolhida")
    achadas = [v for v in candidatas if chave_voz(v) == chave]
    if len(achadas) == 1:
        return achadas[0]
    if not candidatas:
        return re.sub(r"\.wav$", "", texto.strip(), flags=re.IGNORECASE)
    raise ValueError(f"a voz {texto.strip()!r} não é uma das vozes da audição; escolha uma de: {', '.join(candidatas)}")
