#!/usr/bin/env python3
"""Checagem automática do pacote de um produto do Esquadrão Car-T (usada pelo Sentinela).

Uso:  python3 /data/car-t/validar.py /data/car-t/produtos/<código>/

Faz numa só execução o que antes eram várias chamadas de ferramenta:
- arquivos 01 a 04 presentes;
- pelo menos 2 fontes (URLs) no 01-radar.md;
- títulos do Escriba: até 60 caracteres, contagem informada correta, sem termos proibidos,
  sem pontuação de propaganda, com o código do fabricante ou o OEM;
- códigos do bloco `dados` do Radar idênticos no 03 e no 04 (acusa grafias diferentes do mesmo código);
- seções obrigatórias da descrição e as 5 fotos do briefing;
- pendências [VALIDAR_CATALOGO] de cada arquivo;
- política da Car-T ainda com [PREENCHER].

Imprime um relatório curto e grava validacao.json na pasta. Sai sempre com código 0:
quem decide aprovar ou bloquear é o Sentinela, lendo o relatório.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

LIMITE_TITULO = 60
PROIBIDOS = ["promoção", "promocao", "original", "envio rápido", "envio rapido", "oferta", "top"]
SECOES_03 = ["CODIGOS DE REFERENCIA", "APLICACAO DETALHADA", "ESPECIFICACOES TECNICAS",
             "CONTEUDO DA EMBALAGEM", "GARANTIA"]
SEP = r"[\s.\-/]?"


def sem_acento(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def ler(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def bloco_dados(texto):
    """Lê o bloco ```dados ... ``` (linhas chave: valor). Retorna {} se não houver."""
    m = re.search(r"```dados\s*\n(.*?)```", texto or "", re.S)
    if not m:
        return {}
    d = {}
    for linha in m.group(1).splitlines():
        if ":" in linha:
            k, v = linha.split(":", 1)
            d[k.strip().lower()] = v.strip()
    return d


def lista(valor):
    return [x.strip() for x in re.split(r"[;,]", valor or "") if x.strip()
            and "VALIDAR" not in x.upper() and x.strip() not in ("-", "?", "n/a")]


def ocorrencias(codigo, texto):
    """(exatas, variantes): quantas vezes o código aparece igual e quais grafias diferentes aparecem."""
    norm = re.sub(r"[^0-9A-Za-z]", "", codigo)
    if len(norm) < 3:
        return texto.count(codigo), []
    padrao = r"(?<![0-9A-Za-z])" + SEP.join(re.escape(c) for c in norm) + r"(?![0-9A-Za-z])"
    achados = re.findall(padrao, texto, re.I)
    exatas = sum(1 for a in achados if a == codigo)
    variantes = sorted({a for a in achados if a != codigo})
    return exatas, variantes


def main():
    if len(sys.argv) < 2:
        print("Uso: python3 /data/car-t/validar.py /data/car-t/produtos/<código>/")
        return
    pasta = Path(sys.argv[1])
    falhas, avisos, ok = [], [], []
    arq = {n: pasta / f for n, f in
           [("01", "01-radar.md"), ("02", "02-lupa.md"), ("03", "03-escriba.md"), ("04", "04-prisma.md")]}
    txt = {n: ler(p) for n, p in arq.items()}

    faltando = [arq[n].name for n in arq if txt[n] is None]
    if faltando:
        falhas.append("Arquivos ausentes: " + ", ".join(faltando))
    else:
        ok.append("Arquivos 01 a 04 presentes")
    txt = {n: (t or "") for n, t in txt.items()}

    # Fontes do Radar
    urls = sorted(set(re.findall(r"https?://[^\s)>\]]+", txt["01"])))
    dominios = sorted({re.sub(r"^www\.", "", u.split("/")[2]) for u in urls})
    if len(dominios) >= 2:
        ok.append(f"Fontes no 01: {len(dominios)} sites diferentes")
    else:
        falhas.append(f"Fontes no 01: só {len(dominios)} site(s) diferente(s); a regra pede 2 ou mais")

    radar = bloco_dados(txt["01"])
    escriba = bloco_dados(txt["03"])
    if not radar:
        falhas.append("01-radar.md sem o bloco ```dados (cod_fabricante, oem)")
    if not escriba:
        falhas.append("03-escriba.md sem o bloco ```dados (titulo_1, titulo_2)")

    codigos = lista(radar.get("cod_fabricante")) + lista(radar.get("oem"))

    # Títulos
    extras = []
    try:
        cfg = json.loads(Path("/data/rastreador/config.json").read_text())
        extras = [p.lower() for p in cfg.get("dossie", {}).get("palavras_proibidas", [])]
    except Exception:
        pass
    for chave in ("titulo_1", "titulo_2"):
        t = escriba.get(chave, "").strip().strip('"').strip()
        if not t:
            if escriba:
                falhas.append(f"{chave} vazio no bloco dados do 03")
            continue
        n = len(t)
        prob = []
        if n > LIMITE_TITULO:
            prob.append(f"{n} caracteres (máx. {LIMITE_TITULO})")
        m = re.search(re.escape(t) + r".{0,15}?\((\d+)\s*caracteres", txt["03"])
        if m and int(m.group(1)) != n:
            prob.append(f"contagem informada {m.group(1)}, real {n}")
        baixo = t.lower()
        termos = [w for w in PROIBIDOS + extras if re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", baixo)]
        if termos:
            prob.append("termo proibido: " + ", ".join(termos))
        if re.search(r"[!?]|\.\.\.|\*", t):
            prob.append("pontuação de propaganda")
        caixa = [w for w in re.findall(r"[A-Za-zÀ-ú]{4,}", t) if w.isupper()]
        if len(caixa) >= 2:
            avisos.append(f"{chave}: palavras em caixa alta ({', '.join(caixa)}); confira se é marca")
        if codigos and not any(c in t for c in codigos):
            prob.append("sem o código do fabricante nem o OEM")
        if prob:
            falhas.append(f"{chave} \"{t}\": " + "; ".join(prob))
        else:
            ok.append(f"{chave} \"{t}\" ({n} caracteres)")

    # Códigos idênticos no texto e nas artes
    if radar and not codigos:
        avisos.append("Bloco dados do 01 sem código confirmado (cod_fabricante/oem vazio ou [VALIDAR_CATALOGO])")
    for c in codigos:
        e3, v3 = ocorrencias(c, txt["03"])
        e4, v4 = ocorrencias(c, txt["04"])
        prob = []
        if e3 < 2:
            prob.append(f"aparece {e3}x no 03 (esperado na ficha e na descrição)")
        if e4 < 1:
            prob.append("não aparece no 04 (arte de identificação)")
        if v3 or v4:
            prob.append("grafia diferente: " + ", ".join(sorted(set(v3 + v4))))
        if prob:
            falhas.append(f"Código {c}: " + "; ".join(prob))
        else:
            ok.append(f"Código {c}: idêntico no 03 ({e3}x) e no 04 ({e4}x)")

    # Seções obrigatórias
    t3 = sem_acento(txt["03"]).upper()
    sem_secao = [s for s in SECOES_03 if s not in t3]
    if sem_secao:
        falhas.append("Descrição do 03 sem as seções: " + ", ".join(sem_secao))
    elif txt["03"]:
        ok.append("Descrição com as 5 seções obrigatórias")
    sem_foto = [f"Foto {i}" for i in range(1, 6) if not re.search(rf"foto\s*{i}\b", txt["04"], re.I)]
    if sem_foto:
        falhas.append("Briefing do 04 sem: " + ", ".join(sem_foto))
    elif txt["04"]:
        ok.append("Briefing com as 5 fotos")

    # Pendências
    pend = {}
    for n in arq:
        linhas = [l.strip()[:140] for l in txt[n].splitlines() if "[VALIDAR_CATALOGO" in l]
        if linhas:
            pend[arq[n].name] = linhas
    pol = ler(Path("/data/car-t/politicas.md"))
    if pol and "[PREENCHER]" in pol:
        avisos.append("/data/car-t/politicas.md ainda tem [PREENCHER] (garantia da Car-T)")

    rel = {"pasta": str(pasta), "falhas": falhas, "avisos": avisos, "ok": ok,
           "pendencias_validar_catalogo": pend, "titulos": {k: escriba.get(k) for k in ("titulo_1", "titulo_2")},
           "codigos": codigos, "fontes": urls}
    try:
        (pasta / "validacao.json").write_text(json.dumps(rel, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass

    print(f"VALIDAÇÃO {pasta}")
    for f in falhas:
        print("FALHA  " + f)
    for a in avisos:
        print("AVISO  " + a)
    for o in ok:
        print("OK     " + o)
    total = sum(len(v) for v in pend.values())
    print(f"PENDÊNCIAS [VALIDAR_CATALOGO]: {total}")
    for nome, linhas in pend.items():
        for l in linhas[:8]:
            print(f"  {nome}: {l}")
        if len(linhas) > 8:
            print(f"  {nome}: ... mais {len(linhas) - 8}")
    print(f"RESULTADO: {len(falhas)} falha(s), {len(avisos)} aviso(s)")


if __name__ == "__main__":
    main()
