#!/usr/bin/env python3
"""Dossiê de anúncio do Mercado Livre: o anúncio do dono x os concorrentes que mais vendem.

Passos (tudo pela API do Apify, sem navegador):
  1. Lê o anúncio do dono (título, preço, ficha técnica, descrição, fotos, vídeo, avaliações).
  2. Busca concorrentes pelos termos (ou pelas primeiras palavras do título do dono).
  3. Escolhe os que mais vendem (fora o próprio dono) e lê o anúncio completo de cada um.
  4. Grava o dossiê (.md para ler, .json com tudo para os outros agentes) e imprime um resumo.

Uso:
  dossie.py --anuncio "https://produto.mercadolivre.com.br/MLB-123..." [--termos "a,b"] [--concorrentes 4]
  dossie.py --termos "bomba dagua gol g5"           # só os campeões, sem anúncio do dono
  ... --custo                                       # só mostra o custo, não busca
  ... --simular                                     # dados falsos, não gasta
Saída: /data/rastreador/dossies/AAAA-MM-DD-<MLB ou termo>.md e .json
"""
import argparse, json, re, statistics, sys, unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rastreador as R  # noqa: E402

ATOR_DETALHE = "riseandcode~apify-mercadolivre-product-detail"
R.TETO_MINIMO[ATOR_DETALHE] = 0.10
SAIDA = R.AQUI / "dossies"
PARADAS = set("de da do das dos para com sem e a o as os em no na nos nas por p/ c/ kit 1 un und".split())


def custo(tem_anuncio, n_termos, n_conc, cfg):
    p, d = cfg["precos_usd"], cfg.get("dossie", {})
    revs = int(d.get("avaliacoes_por_anuncio", 5))
    detalhes = (1 if tem_anuncio else 0) + n_conc
    return (n_termos * (p["ml_inicio_por_termo"] + R.ML_MIN_ITENS * p["ml_por_item"]) +
            detalhes * (p.get("ml_detalhe_por_anuncio", 0.05) + revs * p.get("ml_avaliacao", 0.0015)))


def id_ml(txt):
    m = re.search(r"(MLB)-?(\d{6,})", str(txt or "").upper())
    return f"{m.group(1)}{m.group(2)}" if m else None


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def palavras(titulo):
    return [w for w in re.findall(r"[\wº]+", sem_acento(titulo or "")) if w not in PARADAS and len(w) > 1]


def termos_do_titulo(titulo, n=6):
    return " ".join(palavras(titulo)[:n])


def num(v):
    return v if isinstance(v, (int, float)) else None


# ---------------- simulação ----------------
def simular(ator, entrada, teto=0):
    if ator == R.ATOR_ML:
        st, itens, g = R.simulado(ator, entrada)
        for k, it in enumerate(itens):
            it["soldQuantity"] = [5000, 1000, 500, 100, 50, 25, 10, 5][k % 8]
            it["seller"] = f"Loja {k % 8}"
        return st, itens, g
    out = []
    for i, alvo in enumerate(entrada.get("productIds") or entrada.get("productUrls") or []):
        out.append({"status": "ok", "itemId": id_ml(alvo) or f"MLB9000{i}", "title": f"[simulação] Peça modelo {i} Gol G5 1.0",
                    "url": f"https://produto.mercadolivre.com.br/{id_ml(alvo) or 'MLB-9000'}", "brand": "MarcaX",
                    "price": 90 + 10 * i, "seller": f"Loja {i}", "sellerReputation": "5_green",
                    "powerSellerStatus": "platinum" if i % 2 else None, "isOfficialStore": i == 1, "isFull": i % 2 == 0,
                    "freeShipping": True, "rating": 4.5 + i / 20, "ratingCount": 100 * (i + 1),
                    "imageCount": 3 + 2 * i, "videoCount": i % 2, "subtitle": f"Novo | +{1000 * (i + 1)} vendidos",
                    "categoryPath": ["Acessórios para Veículos", "Peças"],
                    "attributes": [{"name": "Marca", "value": "MarcaX"}, {"name": "Número de peça", "value": f"PN{i}"}]
                    + ([{"name": "Código OEM", "value": "030121008"}] if i else []),
                    "description": "[simulação] descrição com aplicação e conteúdo da embalagem.",
                    "reviews": [{"rating": 2, "text": "[simulação] não serviu no meu carro", "date": "Há 2 meses"}]})
    return "SUCCEEDED", out, 0.0


# ---------------- leitura ----------------
def detalhar(alvos, cfg, rodar, avisos):
    """alvos: lista de URLs ou IDs MLB."""
    if not alvos:
        return []
    urls = [a for a in alvos if str(a).startswith("http")]
    ids = [a for a in alvos if not str(a).startswith("http")]
    entrada = {"country": "BR", "maxReviewsPerProduct": int(cfg.get("dossie", {}).get("avaliacoes_por_anuncio", 5))}
    if urls:
        entrada["productUrls"] = urls
    if ids:
        entrada["productIds"] = ids
    p = cfg["precos_usd"]
    teto = len(alvos) * (p.get("ml_detalhe_por_anuncio", 0.05) + entrada["maxReviewsPerProduct"] * p.get("ml_avaliacao", 0.0015)) * 1.3
    try:
        st, itens, _ = rodar(ATOR_DETALHE, entrada, teto)
        if st != "SUCCEEDED":
            avisos.append(f"leitura dos anúncios terminou como {st}")
        ruins = [i for i in itens if i.get("status") not in (None, "ok")]
        if ruins:
            avisos.append(f"{len(ruins)} anúncio(s) não puderam ser lidos (podem ter sido pausados ou removidos)")
        return [i for i in itens if i.get("status") in (None, "ok")]
    except Exception as e:
        avisos.append(f"leitura dos anúncios falhou: {e}")
        return []


def vendidos(d):
    m = re.search(r"\+?\s*([\d.]+)\s*(mil)?\s*vendid", str(d.get("subtitle") or ""), re.I)
    if not m:
        return num(d.get("soldQuantity"))
    n = int(m.group(1).replace(".", ""))
    return n * 1000 if m.group(2) else n


def atributos(d):
    return {str(a.get("name")).strip(): str(a.get("value")).strip() for a in d.get("attributes") or [] if a.get("name")}


def ficha(d):
    a = atributos(d)
    return {
        "loja": d.get("seller"), "titulo": d.get("title"), "caracteres_titulo": len(d.get("title") or ""),
        "preco": d.get("price"), "vendidos": vendidos(d), "nota": d.get("rating"), "avaliacoes": d.get("ratingCount"),
        "fotos": d.get("imageCount"), "videos": d.get("videoCount"), "full": d.get("isFull"),
        "frete_gratis": d.get("freeShipping"), "loja_oficial": d.get("isOfficialStore"),
        "reputacao": d.get("sellerReputation"), "mercadolider": d.get("powerSellerStatus"),
        "marca": d.get("brand"), "categoria": " > ".join(d.get("categoryPath") or []),
        "qtd_atributos": len(a), "atributos": a, "descricao": d.get("description") or "",
        "reclamacoes": [r.get("text") for r in d.get("reviews") or [] if (r.get("rating") or 5) <= 3 and r.get("text")],
        "elogios": [r.get("text") for r in d.get("reviews") or [] if (r.get("rating") or 0) >= 4 and r.get("text")][:3],
        "link": R.link_ml(d) if d.get("itemId") else d.get("url"), "itemId": d.get("itemId"),
    }


def sim_nao(v):
    return "sim" if v else ("não" if v is not None else "?")


# ---------------- comparação ----------------
def comparar(meu, campeoes, precos_busca):
    fatos = []
    if precos_busca:
        med = statistics.median(precos_busca)
        fatos.append(f"Preço na busca: mínimo {R.reais(min(precos_busca))}, mediana {R.reais(med)}, máximo {R.reais(max(precos_busca))} "
                     f"({len(precos_busca)} anúncios).")
    if campeoes:
        pc = [c["preco"] for c in campeoes if num(c["preco"])]
        if pc:
            fatos.append(f"Preço dos campeões: {R.reais(min(pc))} a {R.reais(max(pc))} (média {R.reais(sum(pc) / len(pc))}).")
    if not meu:
        return fatos
    if precos_busca and num(meu["preco"]):
        dif = (meu["preco"] / statistics.median(precos_busca) - 1) * 100
        fatos.append(f"Seu preço {R.reais(meu['preco'])} está {abs(dif):.0f}% {'acima' if dif > 0 else 'abaixo'} da mediana da busca.")
    pc = [c["preco"] for c in campeoes if num(c["preco"])]
    if pc and num(meu["preco"]):
        dif = (meu["preco"] / (sum(pc) / len(pc)) - 1) * 100
        fatos.append(f"Seu preço está {abs(dif):.0f}% {'acima' if dif > 0 else 'abaixo'} da média dos campeões de venda.")
    if campeoes:
        def media(k):
            v = [c[k] for c in campeoes if num(c[k]) is not None]
            return sum(v) / len(v) if v else None
        for k, nome in (("fotos", "fotos"), ("qtd_atributos", "atributos preenchidos"), ("caracteres_titulo", "caracteres no título")):
            m = media(k)
            if m is not None and num(meu[k]) is not None:
                fatos.append(f"{nome.capitalize()}: você {meu[k]}, média dos campeões {m:.0f}.")
        cv = sum(1 for c in campeoes if (c["videos"] or 0) > 0)
        fatos.append(f"Vídeo: você {'tem' if (meu['videos'] or 0) > 0 else 'não tem'}; {cv} de {len(campeoes)} campeões têm.")
        cf = sum(1 for c in campeoes if c["full"])
        fatos.append(f"Full: você {sim_nao(meu['full'])}; {cf} de {len(campeoes)} campeões são Full.")
        # atributos que os campeões têm e o dono não
        meus = {sem_acento(k) for k in meu["atributos"]}
        cont = Counter(k for c in campeoes for k in c["atributos"] if sem_acento(k) not in meus)
        faltam = [f"{k} ({n}/{len(campeoes)})" for k, n in cont.most_common() if n >= max(2, len(campeoes) // 2)]
        if faltam:
            fatos.append("Atributos que a maioria dos campeões preenche e você não: " + ", ".join(faltam[:15]) + ".")
        # palavras recorrentes nos títulos campeões que faltam no título do dono
        mp = set(palavras(meu["titulo"]))
        cw = Counter(w for c in campeoes for w in set(palavras(c["titulo"])) if w not in mp)
        pw = [f"{w} ({n}/{len(campeoes)})" for w, n in cw.most_common() if n >= max(2, len(campeoes) // 2)]
        if pw:
            fatos.append("Palavras que aparecem nos títulos da maioria dos campeões e não no seu: " + ", ".join(pw[:12]) + ".")
    if meu["reclamacoes"]:
        fatos.append(f"Seu anúncio tem {len(meu['reclamacoes'])} avaliação(ões) negativa(s) entre as lidas: veja abaixo.")
    return fatos


def bloco_anuncio(f, titulo):
    L = [f"### {titulo}", "",
         f"- **Título** ({f['caracteres_titulo']} caracteres): {f['titulo']}",
         f"- **Preço:** {R.reais(f['preco'])} · **vendidos:** {f['vendidos'] if f['vendidos'] is not None else '?'} · "
         f"**nota:** {f['nota'] or '?'} ({f['avaliacoes'] or 0} avaliações)",
         f"- **Loja:** {f['loja'] or '?'} · oficial: {sim_nao(f['loja_oficial'])} · reputação: {f['reputacao'] or '?'} · "
         f"MercadoLíder: {f['mercadolider'] or 'não'}",
         f"- **Fotos:** {f['fotos'] if f['fotos'] is not None else '?'} · **vídeos:** {f['videos'] or 0} · Full: {sim_nao(f['full'])} · "
         f"frete grátis: {sim_nao(f['frete_gratis'])}",
         f"- **Categoria:** {f['categoria'] or '?'}",
         f"- **Link:** {f['link']}", "",
         f"**Ficha técnica ({f['qtd_atributos']} atributos)**"]
    L += [f"- {k}: {v}" for k, v in f["atributos"].items()] or ["- (vazia)"]
    desc = f["descricao"].strip()
    L += ["", "**Descrição**", "", "```", desc[:2500] + ("\n[…cortada; completa no .json]" if len(desc) > 2500 else "") if desc else "(sem descrição)", "```"]
    if f["reclamacoes"]:
        L += ["", "**Avaliações negativas (≤ 3 estrelas)**"] + [f"- “{R.curto(t, 300)}”" for t in f["reclamacoes"]]
    if f["elogios"]:
        L += ["", "**Avaliações positivas**"] + [f"- “{R.curto(t, 200)}”" for t in f["elogios"]]
    return L + [""]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--anuncio", help="link ou código MLB do anúncio do dono")
    ap.add_argument("--termos", help="termos de busca dos concorrentes, separados por vírgula")
    ap.add_argument("--concorrentes", type=int, help="quantos campeões ler por completo (padrão da config)")
    ap.add_argument("--custo", action="store_true")
    ap.add_argument("--simular", action="store_true")
    a = ap.parse_args()
    if not (a.anuncio or a.termos):
        sys.exit("Informe --anuncio (link ou MLB) e/ou --termos.")

    cfg = R.ler_json(R.AQUI / "config.json", None) or sys.exit("config.json não encontrado")
    dcfg = cfg.setdefault("dossie", {})
    n_conc = max(1, min(a.concorrentes or int(dcfg.get("concorrentes", 4)), 8))
    alvo = a.anuncio.strip() if a.anuncio else None
    if alvo:
        # link de produto de catálogo (/p/MLB...) vai como link; os demais viram o código MLB do anúncio
        if not (alvo.startswith("http") and "/p/MLB" in alvo.upper().replace("/P/", "/p/")):
            alvo = id_ml(alvo) or sys.exit("Não reconheci o código do anúncio (esperado um link do Mercado Livre ou MLB1234567890).")
    termos = R.lista(a.termos)
    n_termos = len(termos) or 1
    previsto = custo(bool(alvo), n_termos, n_conc, cfg)

    est_arq = R.ESTADO / ("simulacao" if a.simular else "") / "estado.json"
    est = R.ler_json(est_arq, {"gasto": {}})
    gasto_local = est.setdefault("gasto", {}).get(R.mes_atual(), 0.0)
    token = None
    if not a.simular:
        try:
            token = R.TOKEN_ARQ.read_text().strip() or None
        except Exception:
            token = None
        if not token and not a.custo:
            sys.exit(f"Token do Apify não encontrado em {R.TOKEN_ARQ}.")
    apify = R.Apify(token) if token else None
    gasto_apify = apify.gasto_mes_usd() if apify else None
    gasto_mes = max(gasto_local, gasto_apify or 0.0)
    orc = float(cfg["orcamento_mensal_usd"])

    if a.custo:
        print(json.dumps({"custo_previsto_usd": round(previsto, 3), "gasto_mes_usd": round(gasto_mes, 3),
                          "orcamento_mes_usd": orc, "cabe_no_orcamento": gasto_mes + previsto <= orc,
                          "anuncio": alvo, "termos": termos or "(do título do anúncio)", "concorrentes": n_conc},
                         ensure_ascii=False, indent=1))
        return
    if gasto_mes + previsto > orc:
        sys.exit(f"PARADO pelo orçamento: gasto do mês US$ {gasto_mes:.2f} + este dossiê US$ {previsto:.2f} "
                 f"passaria de US$ {orc:.2f}. Nada foi buscado.")

    rodar = simular if a.simular else apify.rodar
    avisos = []
    meu = None
    if alvo:
        lido = detalhar([alvo], cfg, rodar, avisos)
        if not lido:
            sys.exit("Não consegui ler o anúncio informado. Confira o link. " + " ".join(avisos))
        meu = ficha(lido[0])
    if not termos:
        termos = [termos_do_titulo(meu["titulo"])]
        avisos.append(f"termo de busca tirado do título: “{termos[0]}” (para outro, use --termos)")

    # busca de concorrentes
    try:
        entrada = {"searchTerms": termos, "country": "BR", "maxItems": R.ML_MIN_ITENS, "sortBy": "relevance"}
        if dcfg.get("so_novos", True):
            entrada["condition"] = "new"
        st, achados, _ = rodar(R.ATOR_ML, entrada, len(termos) * 0.1)
        if st != "SUCCEEDED":
            avisos.append(f"busca de concorrentes terminou como {st}")
    except Exception as e:
        achados = []
        avisos.append(f"busca de concorrentes falhou: {e}")
    meu_id = meu["itemId"] if meu else None
    minha_loja = sem_acento(meu["loja"] or "") if meu else ""
    proib = [sem_acento(w) for w in dcfg.get("palavras_proibidas", [])]
    vistos, validos = set(), []
    posicao_meu = None
    for it in achados:
        iid = it.get("itemId")
        if iid == meu_id:
            posicao_meu = posicao_meu or it.get("position")
            continue
        if not iid or iid in vistos or not num(it.get("price")):
            continue
        if minha_loja and sem_acento(it.get("seller") or "") == minha_loja:
            continue
        if any(w in sem_acento(it.get("title") or "") for w in proib):
            continue
        vistos.add(iid)
        validos.append(it)
    precos = [it["price"] for it in validos]
    ordenados = sorted(validos, key=lambda i: (-(i.get("soldQuantity") or 0), -(i.get("rating") or 0), i.get("position") or 99))
    escolhidos = ordenados[:n_conc]
    campeoes = [ficha(d) for d in detalhar([i["itemId"] for i in escolhidos], cfg, rodar, avisos)]
    campeoes.sort(key=lambda c: -(c["vendidos"] or 0))

    # relatório
    hoje = R.hoje_brt()
    chave = meu_id or re.sub(r"[^a-z0-9]+", "-", sem_acento(termos[0]))[:40].strip("-")
    nome = f"{hoje.strftime('%Y-%m-%d')}-{chave}" + ("-SIMULACAO" if a.simular else "")
    if (SAIDA / (nome + ".md")).exists():
        nome += "-" + hoje.strftime("%Hh%M")
    fatos = comparar(meu, campeoes, precos)
    L = [f"# Dossiê Mercado Livre — {meu['titulo'] if meu else termos[0]}" + (" (SIMULAÇÃO)" if a.simular else ""), "",
         f"Gerado em {hoje.strftime('%d/%m/%Y %H:%M')} · busca: {', '.join('“' + t + '”' for t in termos)} · "
         f"{len(validos)} anúncios concorrentes válidos · {len(campeoes)} campeões lidos por completo.", ""]
    L += [f"⚠️ {x}" for x in avisos] + ([""] if avisos else [])
    if meu:
        L.append(f"Posição do seu anúncio na busca: {posicao_meu}º." if posicao_meu else
                 "Seu anúncio não apareceu entre os 48 primeiros resultados dessa busca.")
        L.append("")
    L += ["## Comparação objetiva (fatos medidos, sem opinião)", ""] + [f"- {x}" for x in fatos] + [""]
    L += ["## Tabela dos campeões de venda", "",
          "| # | Loja | Título | Preço | Vendidos | Nota (aval.) | Fotos/Vídeo | Full | Atributos | Link |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for i, c in enumerate(campeoes, 1):
        L.append(f"| {i} | {c['loja'] or '?'} | {R.curto(c['titulo'], 70)} | {R.reais(c['preco'])} | {c['vendidos'] or '?'} | "
                 f"{c['nota'] or '?'} ({c['avaliacoes'] or 0}) | {c['fotos'] or '?'}/{c['videos'] or 0} | {sim_nao(c['full'])} | "
                 f"{c['qtd_atributos']} | {c['link']} |")
    if meu:
        L.append(f"| **Você** | {meu['loja'] or '?'} | {R.curto(meu['titulo'], 70)} | {R.reais(meu['preco'])} | {meu['vendidos'] or '?'} | "
                 f"{meu['nota'] or '?'} ({meu['avaliacoes'] or 0}) | {meu['fotos'] or '?'}/{meu['videos'] or 0} | {sim_nao(meu['full'])} | "
                 f"{meu['qtd_atributos']} | {meu['link']} |")
    L.append("")
    if meu:
        L += ["## Seu anúncio", ""] + bloco_anuncio(meu, "Anúncio atual")
    L += ["## Campeões em detalhe", ""]
    for i, c in enumerate(campeoes, 1):
        L += bloco_anuncio(c, f"{i}. {c['loja'] or '?'} — {c['vendidos'] or '?'} vendidos")
    L += ["## Outros concorrentes da busca (por vendas)", ""]
    for it in ordenados[n_conc:n_conc + 15]:
        L.append(f"- {R.reais(it['price'])} · {R.curto(it.get('title'), 80)} · {it.get('seller') or 'vendedor ?'} · "
                 f"{it.get('soldQuantity') or '?'} vendidos · {R.link_ml(it)}")
    L += ["", "_Os dados técnicos dos concorrentes (OEM, aplicação, medidas) são o que eles declaram no anúncio. "
          "Não são confirmação: confira no catálogo do fabricante ou em 2 fontes confiáveis._"]

    SAIDA.mkdir(parents=True, exist_ok=True)
    (SAIDA / (nome + ".md")).write_text("\n".join(L), encoding="utf-8")
    R.gravar_json(SAIDA / (nome + ".json"), {
        "gerado_em": hoje.isoformat(), "termos": termos, "posicao_na_busca": posicao_meu,
        "meu_anuncio": meu, "campeoes": campeoes, "comparacao": fatos,
        "busca": [{k: it.get(k) for k in ("itemId", "title", "price", "seller", "soldQuantity", "rating",
                                          "isOfficialStore", "isFull", "isFreeShipping", "discountPercentage", "position")}
                  | {"link": R.link_ml(it)} for it in ordenados],
        "avisos": avisos})
    est["gasto"][R.mes_atual()] = round(gasto_local + previsto, 4)
    R.gravar_json(est_arq, est)
    print(json.dumps({"dossie": str(SAIDA / (nome + ".md")), "dados": str(SAIDA / (nome + ".json")),
                      "campeoes": [{"loja": c["loja"], "preco": c["preco"], "vendidos": c["vendidos"], "link": c["link"]} for c in campeoes],
                      "comparacao": fatos, "gasto_usd": round(previsto, 3),
                      "gasto_mes_usd": round(max(gasto_local + previsto, gasto_apify or 0), 3),
                      "orcamento_mes_usd": orc, "avisos": avisos}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
