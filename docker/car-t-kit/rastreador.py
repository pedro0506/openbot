#!/usr/bin/env python3
"""Rastreador de preços e anúncios (Apify) para um agente do OpenBot.

Fontes (cada uma roda nos dias marcados em config.json):
  - Mercado Livre: busca por termo -> mais baratos, quedas de preço e anúncios novos.
  - Google: busca orgânica -> top N, o que entrou de novo e a posição do seu site.
  - Anúncios da Meta (Facebook/Instagram): Biblioteca de Anúncios por palavra ou por página
    de concorrente -> anúncios ativos novos.
Não abre navegador e não baixa imagem nem vídeo: só links.
Relatório em /data/rastreador/relatorios/AAAA-MM-DD.md + resumo em JSON na saída.

Uso:
  rastreador.py                       # rodada do dia (só as fontes marcadas para hoje)
  rastreador.py --tudo                # todas as fontes agora, qualquer dia
  rastreador.py --ml "termo a,termo b"        # busca avulsa no Mercado Livre
  rastreador.py --google "busca a,busca b"    # busca avulsa no Google
  rastreador.py --anuncios "termo a,termo b"  # busca avulsa na Biblioteca de Anúncios
  rastreador.py --custo [--ml ...]    # só mostra quanto a busca vai custar, não busca
  rastreador.py --simular [--tudo]    # dados falsos, não gasta
  rastreador.py --status              # gasto do mês e custo previsto

Token: /data/.config/apify-token (só o dono lê). Nunca imprime o token.
"""
import argparse, datetime as dt, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error
from pathlib import Path

AQUI = Path(__file__).resolve().parent
CASA = Path(os.environ.get("HOME", "/data"))
SAIDA = AQUI / "relatorios"
ESTADO = AQUI / "estado"
TOKEN_ARQ = CASA / ".config" / "apify-token"
API = "https://api.apify.com/v2"
ATOR_ML = "riseandcode~apify-mercadolivre-search"
ATOR_GOOGLE = "apify~google-search-scraper"
ATOR_META = "apify~facebook-ads-scraper"
# o Apify recusa execução com teto abaixo destes valores; o teto é só um limite, o custo real é menor
TETO_MINIMO = {ATOR_ML: 0.10, ATOR_GOOGLE: 0.50, ATOR_META: 0.10}
ML_MIN_ITENS = 48  # o ator do Mercado Livre exige no mínimo 48 itens por termo
BRT = dt.timezone(dt.timedelta(hours=-3))
DIA_NUM = {"segunda": 0, "terca": 1, "terça": 1, "quarta": 2, "quinta": 3, "sexta": 4,
           "sabado": 5, "sábado": 5, "domingo": 6}


def agora():
    return dt.datetime.now(dt.timezone.utc)


def hoje_brt():
    return agora().astimezone(BRT)


def mes_atual():
    return hoje_brt().strftime("%Y-%m")


def ler_json(p, padrao):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return padrao


def gravar_json(p, dados):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def reais(v):
    try:
        return "R$ " + f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return "?"


def roda_hoje(dias):
    if not dias or dias == "todos" or dias == ["todos"]:
        return True
    if isinstance(dias, str):
        dias = [dias]
    return hoje_brt().weekday() in {DIA_NUM.get(str(d).lower().strip(), -1) for d in dias}


def lista(txt):
    return [p.strip() for p in (txt or "").split(",") if p.strip()]


def curto(txt, n=280):
    t = " ".join(str(txt or "").split())
    return t[:n] + ("…" if len(t) > n else "")


# ---------------- Apify ----------------
class Apify:
    def __init__(self, token):
        self.token = token

    def _req(self, metodo, caminho, corpo=None, consulta=None):
        url = API + caminho + ("?" + urllib.parse.urlencode(consulta) if consulta else "")
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(url, data=dados, method=metodo, headers={
            "Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"Apify respondeu {e.code}: {msg}") from None

    def gasto_mes_usd(self):
        try:
            return float(self._req("GET", "/users/me/limits")["data"]["current"]["monthlyUsageUsd"])
        except Exception:
            return None

    def rodar(self, ator, entrada, teto_usd, espera_max_s=900):
        teto = max(teto_usd, TETO_MINIMO.get(ator, 0.10))
        run = self._req("POST", f"/acts/{ator}/runs", entrada, {"maxTotalChargeUsd": f"{teto:.4f}"})["data"]
        rid, inicio = run["id"], time.time()
        while run["status"] in ("READY", "RUNNING"):
            if time.time() - inicio > espera_max_s:
                self._req("POST", f"/actor-runs/{rid}/abort")
                raise RuntimeError(f"a busca passou de {espera_max_s}s e foi cancelada")
            time.sleep(8)
            run = self._req("GET", f"/actor-runs/{rid}")["data"]
        itens = self._req("GET", f"/datasets/{run['defaultDatasetId']}/items", consulta={"clean": "true"})
        if isinstance(itens, dict):
            itens = itens.get("data", itens.get("items", []))
        return run["status"], itens, run.get("usageTotalUsd")


def simulado(ator, entrada, teto_usd=0):
    """Dados falsos no formato dos reais. Preços variam um pouco a cada chamada para testar quedas."""
    semente = int(time.time()) % 7
    itens = []
    if ator == ATOR_ML:
        for t in entrada["searchTerms"]:
            for j in range(8):
                base = 100 + 35 * j
                itens.append({"searchTerm": t, "position": j + 1, "itemId": f"MLB90000{j}{len(t)}",
                              "title": f"[simulação] {t} modelo {j}", "seller": f"Loja {j}",
                              "isOfficialStore": j % 3 == 0, "condition": "new",
                              "price": round(base * (0.8 if (j + semente) % 4 == 0 else 1.0), 2),
                              "originalPrice": base * 1.3, "discountPercentage": 20,
                              "rating": 4.5, "soldQuantity": 100 * j, "isFreeShipping": j % 2 == 0,
                              "isSponsored": j == 0, "url": "https://click1.mercadolivre.com.br/x"})
    elif ator == ATOR_GOOGLE:
        for q in entrada["queries"].split("\n"):
            itens.append({"searchQuery": {"term": q}, "organicResults": [
                {"position": k + 1, "title": f"[simulação] resultado {k} de {q}",
                 "url": f"https://site{(k + semente) % 12}.com.br/{k}", "description": "texto de exemplo"}
                for k in range(10)], "paidResults": [
                {"title": "[simulação] anúncio pago", "url": "https://loja-anuncio.com.br", "description": "oferta"}]})
    elif ator == ATOR_META:
        for u in entrada["startUrls"]:
            for k in range(entrada.get("resultsLimit", 5)):
                itens.append({"inputUrl": u["url"], "adArchiveID": f"SIM{semente}{k}{len(u['url'])}",
                              "pageName": f"Concorrente {k}", "isActive": True,
                              "startDateFormatted": (agora() - dt.timedelta(days=k)).isoformat(),
                              "publisherPlatform": ["FACEBOOK", "INSTAGRAM"],
                              "snapshot": {"body": {"text": f"[simulação] oferta {k}"}, "ctaText": "Comprar",
                                           "linkUrl": "https://loja.com.br/produto", "cards": []}})
    return "SUCCEEDED", itens, 0.0


# ---------------- custos ----------------
def custo_ml(termos, cfg):
    c = cfg["mercado_livre"]
    n = max(int(c.get("itens_por_termo", ML_MIN_ITENS)), ML_MIN_ITENS)
    return len(termos) * (cfg["precos_usd"]["ml_inicio_por_termo"] + n * cfg["precos_usd"]["ml_por_item"])


def custo_google(buscas, cfg):
    p = int(cfg["google"].get("paginas", 1))
    return len(buscas) * p * cfg["precos_usd"]["google_por_pagina"] + (0.0001 if buscas else 0)


def custo_meta(alvos, cfg):
    return len(alvos) * int(cfg["anuncios_meta"].get("anuncios_por_busca", 10)) * cfg["precos_usd"]["meta_por_anuncio"]


def custo_mensal(cfg):
    def vezes(dias):  # quantas vezes por mês
        if not dias or dias == "todos" or dias == ["todos"]:
            return 30
        return 4.3 * len([dias] if isinstance(dias, str) else dias)
    ml, go, me = cfg["mercado_livre"], cfg["google"], cfg["anuncios_meta"]
    return (custo_ml(ml.get("termos", []), cfg) * vezes(ml.get("dias")) +
            custo_google(go.get("buscas", []), cfg) * vezes(go.get("dias")) +
            custo_meta(alvos_meta(me.get("termos", []), me.get("paginas", []), cfg), cfg) * vezes(me.get("dias")))


# ---------------- Mercado Livre ----------------
def link_ml(it):
    m = re.match(r"^([A-Z]{3})(\d+)$", str(it.get("itemId") or ""))
    if m:
        return f"https://produto.mercadolivre.com.br/{m.group(1)}-{m.group(2)}"
    return it.get("url")


def buscar_ml(termos, cfg, rodar, avisos):
    c = cfg["mercado_livre"]
    entrada = {"searchTerms": termos, "country": "BR",
               "maxItems": max(int(c.get("itens_por_termo", ML_MIN_ITENS)), ML_MIN_ITENS),
               "sortBy": c.get("ordem", "relevance")}
    for k, v in (c.get("filtros") or {}).items():
        if v not in (None, "", False):
            entrada[k] = v
    try:
        st, itens, gasto = rodar(ATOR_ML, entrada, custo_ml(termos, cfg) * 1.2)
        if st != "SUCCEEDED":
            avisos.append(f"Mercado Livre terminou como {st}")
        return itens, gasto
    except Exception as e:
        avisos.append(f"Mercado Livre falhou: {e}")
        return [], None


def relatorio_ml(termos, itens, cfg, est):
    c = cfg["mercado_livre"]
    precos = est.setdefault("ml_precos", {})
    queda_min = float(c.get("alerta_queda_pct", 10))
    obrig = [w.lower() for w in c.get("palavras_obrigatorias", [])]
    proib = [w.lower() for w in c.get("palavras_proibidas", [])]
    termos_vistos = est.setdefault("ml_termos", [])
    L, resumo, hoje = [], [], hoje_brt().strftime("%Y-%m-%d")
    for termo in termos:
        primeira = termo not in termos_vistos
        bons = []
        for it in itens:
            if it.get("searchTerm") != termo or not isinstance(it.get("price"), (int, float)):
                continue
            t = str(it.get("title") or "").lower()
            if obrig and not all(w in t for w in obrig) or any(w in t for w in proib):
                continue
            if c.get("ignorar_patrocinados") and it.get("isSponsored"):
                continue
            bons.append(it)
        quedas, novos = [], []
        for it in bons:
            k, p = str(it.get("itemId") or link_ml(it)), float(it["price"])
            ant = precos.get(k)
            if ant is None:
                novos.append(it)
            elif ant["preco"] > 0 and (ant["preco"] - p) / ant["preco"] * 100 >= queda_min:
                quedas.append((it, ant["preco"]))
            precos[k] = {"preco": p, "visto": hoje, "menor": min(p, (ant or {}).get("menor", p)),
                         "titulo": str(it.get("title") or "")[:120]}
        baratos = sorted(bons, key=lambda i: i["price"])[: int(c.get("top", 10))]
        L += [f"### Mercado Livre — “{termo}”", "",
              f"{len(bons)} anúncios válidos. Menor preço: {reais(baratos[0]['price']) if baratos else '—'}.", ""]
        if quedas:
            L.append(f"**Quedas de preço (≥ {queda_min:.0f}% desde a última busca)**")
            for it, ant in sorted(quedas, key=lambda x: x[0]["price"] / x[1]):
                L.append(f"- {reais(ant)} → **{reais(it['price'])}** · {curto(it.get('title'), 90)} · "
                         f"{(it.get('seller') or 'vendedor ?')} · {link_ml(it)}")
            L.append("")
        L.append("**Mais baratos agora**")
        for i, it in enumerate(baratos, 1):
            extras = [x for x in [
                f"-{it['discountPercentage']}%" if it.get("discountPercentage") else "",
                "frete grátis" if it.get("isFreeShipping") else "",
                "loja oficial" if it.get("isOfficialStore") else "",
                f"{it['soldQuantity']}+ vendidos" if it.get("soldQuantity") else "",
                f"nota {it['rating']}" if it.get("rating") else "",
                "patrocinado" if it.get("isSponsored") else "",
                "🆕 novo" if it in novos and not primeira else ""] if x]
            L.append(f"{i}. **{reais(it['price'])}** · {curto(it.get('title'), 90)} · {(it.get('seller') or 'vendedor ?')}"
                     f"{' · ' + ', '.join(extras) if extras else ''} · {link_ml(it)}")
        L.append("")
        if primeira:
            termos_vistos.append(termo)
        resumo.append({"termo": termo, "validos": len(bons), "quedas": len(quedas), "novos": 0 if primeira else len(novos),
                       "menor_preco": baratos[0]["price"] if baratos else None,
                       "link_menor": link_ml(baratos[0]) if baratos else None})
    return L, resumo


# ---------------- Google ----------------
def dominio(url):
    try:
        return urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


def buscar_google(buscas, cfg, rodar, avisos):
    g = cfg["google"]
    entrada = {"queries": "\n".join(buscas), "maxPagesPerQuery": int(g.get("paginas", 1)),
               "countryCode": g.get("pais", "br"), "languageCode": g.get("idioma", "pt-BR"),
               "saveHtml": False, "saveHtmlToKeyValueStore": False, "includeIcons": False}
    try:
        st, itens, gasto = rodar(ATOR_GOOGLE, entrada, custo_google(buscas, cfg) * 1.5)
        if st != "SUCCEEDED":
            avisos.append(f"Google terminou como {st}")
        return itens, gasto
    except Exception as e:
        avisos.append(f"Google falhou: {e}")
        return [], None


def relatorio_google(buscas, itens, cfg, est):
    g = cfg["google"]
    vistos = est.setdefault("google_vistos", {})
    meus = [d.lower().removeprefix("www.") for d in g.get("meus_sites", [])]
    L, resumo = [], []
    for busca in buscas:
        paginas = [i for i in itens if (i.get("searchQuery") or {}).get("term") == busca]
        org = sorted([r for p in paginas for r in p.get("organicResults", [])],
                     key=lambda r: r.get("position") or 99)
        pagos = [r for p in paginas for r in p.get("paidResults", []) + p.get("paidProducts", [])]
        antes = set(vistos.get(busca, []))
        novos = [r for r in org[: int(g.get("top", 10))] if r.get("url") not in antes] if antes else []
        L += [f"### Google — “{busca}”", ""]
        if meus:
            pos = [f"{dominio(r['url'])} em {r.get('position')}º" for r in org if dominio(r.get("url", "")) in meus]
            L += [f"Seu site: {', '.join(pos) if pos else 'fora das páginas buscadas'}.", ""]
        for r in org[: int(g.get("top", 10))]:
            L.append(f"{r.get('position', '?')}. {'🆕 ' if r in novos else ''}{curto(r.get('title'), 90)} · "
                     f"{dominio(r.get('url', ''))} · {r.get('url')}")
        if pagos:
            L += ["", "**Anúncios pagos na página**"]
            for r in pagos[:8]:
                L.append(f"- {curto(r.get('title'), 90)} · {dominio(r.get('url', ''))} · {r.get('url')}")
        L.append("")
        vistos[busca] = [r.get("url") for r in org[:30]]
        resumo.append({"busca": busca, "resultados": len(org), "novos_no_top": len(novos), "pagos": len(pagos)})
    return L, resumo


# ---------------- Anúncios da Meta ----------------
def alvos_meta(termos, paginas, cfg):
    pais = cfg["anuncios_meta"].get("pais", "BR")
    alvos = []
    for t in termos:
        q = urllib.parse.urlencode({"active_status": "active", "ad_type": "all", "country": pais,
                                    "q": t, "search_type": "keyword_unordered", "media_type": "all"})
        alvos.append(("palavra", t, "https://www.facebook.com/ads/library/?" + q))
    for p in paginas:
        url = p if p.startswith("http") else "https://www.facebook.com/" + p.lstrip("@/")
        alvos.append(("página", p, url))
    return alvos


def buscar_meta(alvos, cfg, rodar, avisos):
    m = cfg["anuncios_meta"]
    entrada = {"startUrls": [{"url": u} for _, _, u in alvos],
               "resultsLimit": int(m.get("anuncios_por_busca", 10)), "activeStatus": "active"}
    if m.get("dias_janela"):
        entrada["onlyAdsNewerThan"] = (hoje_brt() - dt.timedelta(days=int(m["dias_janela"]))).strftime("%Y-%m-%d")
    try:
        st, itens, gasto = rodar(ATOR_META, entrada, custo_meta(alvos, cfg) * 1.2)
        if st != "SUCCEEDED":
            avisos.append(f"Biblioteca de Anúncios terminou como {st}")
        return itens, gasto
    except Exception as e:
        avisos.append(f"Biblioteca de Anúncios falhou: {e}")
        return [], None


def texto_anuncio(ad):
    sn = ad.get("snapshot") or {}
    cards = sn.get("cards") or []
    corpo = (sn.get("body") or {}).get("text") if isinstance(sn.get("body"), dict) else sn.get("body")
    titulo = sn.get("title")
    if cards:
        corpo = corpo if corpo and "{{" not in corpo else cards[0].get("body")
        titulo = titulo if titulo and "{{" not in titulo else cards[0].get("title")
    destino = sn.get("linkUrl") or (cards[0].get("linkUrl") if cards else None)
    return curto(titulo, 100), curto(corpo, 280), destino, sn.get("ctaText")


def relatorio_meta(alvos, itens, cfg, est):
    vistos = est.setdefault("meta_vistos", {})
    hoje = hoje_brt().strftime("%Y-%m-%d")
    L, resumo = [], []
    for tipo, nome, url in alvos:
        ads = [a for a in itens if a.get("inputUrl") == url and a.get("adArchiveID")]
        fora_tema = 0
        if tipo == "palavra" and cfg["anuncios_meta"].get("exigir_termo_no_texto", True):
            palavras = [w for w in nome.lower().split() if len(w) > 2]
            def no_tema(ad):
                t, c, _, _ = texto_anuncio(ad)
                txt = (t + " " + c).lower()
                return all(w in txt for w in palavras)
            fora_tema = len([a for a in ads if not no_tema(a)])
            ads = [a for a in ads if no_tema(a)]
        novos = [a for a in ads if str(a["adArchiveID"]) not in vistos]
        novos.sort(key=lambda a: str(a.get("startDateFormatted") or ""), reverse=True)
        L += [f"### Anúncios — {tipo} “{nome}”", "",
              f"{len(ads)} anúncios ativos no tema, {len(novos)} novos desde a última busca"
              + (f" ({fora_tema} fora do tema ignorados)" if fora_tema else "") + ".", ""]
        for a in novos[: int(cfg["anuncios_meta"].get("top", 10))]:
            titulo, corpo, destino, cta = texto_anuncio(a)
            inicio = str(a.get("startDateFormatted") or "")[:10]
            plats = ", ".join(p.lower() for p in (a.get("publisherPlatform") or []))
            L += [f"- **{a.get('pageName') or (a.get('snapshot') or {}).get('pageName', '?')}** · no ar desde {inicio}"
                  f"{' · ' + plats if plats else ''}",
                  f"  - {titulo + ' — ' if titulo else ''}{corpo}",
                  f"  - Destino: {destino or '—'}{' (' + cta + ')' if cta else ''}",
                  f"  - Na Biblioteca: https://www.facebook.com/ads/library/?id={a['adArchiveID']}"]
        L.append("")
        for a in ads:
            vistos[str(a["adArchiveID"])] = hoje
        resumo.append({"alvo": nome, "tipo": tipo, "no_tema": len(ads), "fora_do_tema": fora_tema, "novos": len(novos)})
    return L, resumo


# ---------------- principal ----------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ml")
    ap.add_argument("--google")
    ap.add_argument("--anuncios")
    ap.add_argument("--tudo", action="store_true", help="roda todas as fontes da config hoje")
    ap.add_argument("--custo", action="store_true", help="só mostra o custo previsto")
    ap.add_argument("--simular", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()

    cfg = ler_json(AQUI / "config.json", None) or sys.exit("config.json não encontrado ao lado do script")
    ml_cfg, go_cfg, me_cfg = cfg["mercado_livre"], cfg["google"], cfg["anuncios_meta"]
    est_arq = ESTADO / ("simulacao" if a.simular else "") / "estado.json"
    est = ler_json(est_arq, {"gasto": {}})
    gasto_local = est.setdefault("gasto", {}).get(mes_atual(), 0.0)

    token = None
    if not a.simular:
        try:
            token = TOKEN_ARQ.read_text().strip() or None
        except Exception:
            token = None
        if not token and not (a.status or a.custo):
            sys.exit(f"Token do Apify não encontrado em {TOKEN_ARQ}. O dono do servidor precisa gravar.")
    apify = Apify(token) if token else None
    gasto_apify = apify.gasto_mes_usd() if apify else None
    gasto_mes = max(gasto_local, gasto_apify or 0.0)

    avulsa = bool(a.ml or a.google or a.anuncios)
    if avulsa:
        termos_ml, buscas_go, alvos_me = lista(a.ml), lista(a.google), alvos_meta(lista(a.anuncios), [], cfg)
    else:
        termos_ml = list(ml_cfg.get("termos", [])) if (a.tudo or roda_hoje(ml_cfg.get("dias"))) else []
        buscas_go = list(go_cfg.get("buscas", [])) if (a.tudo or roda_hoje(go_cfg.get("dias"))) else []
        alvos_me = (alvos_meta(me_cfg.get("termos", []), me_cfg.get("paginas", []), cfg)
                    if (a.tudo or roda_hoje(me_cfg.get("dias"))) else [])
    prev = {"mercado_livre": custo_ml(termos_ml, cfg) if termos_ml else 0.0,
            "google": custo_google(buscas_go, cfg) if buscas_go else 0.0,
            "anuncios_meta": custo_meta(alvos_me, cfg) if alvos_me else 0.0}
    total = sum(prev.values())
    orc = float(cfg["orcamento_mensal_usd"])

    if a.status or a.custo:
        print(json.dumps({
            "gasto_mes_usd": round(gasto_mes, 4), "orcamento_mes_usd": orc,
            "gasto_apify_usd": gasto_apify, "custo_mensal_previsto_usd": round(custo_mensal(cfg), 2),
            "esta_busca": {"mercado_livre": termos_ml, "google": buscas_go,
                           "anuncios_meta": [n for _, n, _ in alvos_me]},
            "custo_desta_busca_usd": {k: round(v, 4) for k, v in prev.items()},
            "custo_total_desta_busca_usd": round(total, 4),
            "cabe_no_orcamento": gasto_mes + total <= orc,
        }, ensure_ascii=False, indent=1))
        return
    if not (termos_ml or buscas_go or alvos_me):
        print(json.dumps({"aviso": "nenhuma fonte marcada para hoje; nada foi buscado"}, ensure_ascii=False))
        return
    if gasto_mes + total > orc:
        sys.exit(f"PARADO pelo orçamento: gasto do mês US$ {gasto_mes:.2f} + esta busca US$ {total:.2f} "
                 f"passaria de US$ {orc:.2f}. Nada foi buscado.")

    rodar = simulado if a.simular else apify.rodar
    avisos, gasto_rodada, L, resumo = [], 0.0, [], {}
    hoje = hoje_brt()
    L += [f"# Rastreador — {hoje.strftime('%d/%m/%Y %H:%M')}" + (" (SIMULAÇÃO, dados falsos)" if a.simular else ""), ""]

    if termos_ml:
        itens, g = buscar_ml(termos_ml, cfg, rodar, avisos)
        gasto_rodada += max(g or 0.0, prev["mercado_livre"])
        bloco, resumo["mercado_livre"] = relatorio_ml(termos_ml, itens, cfg, est)
        L += ["## Mercado Livre", ""] + bloco
    if buscas_go:
        itens, g = buscar_google(buscas_go, cfg, rodar, avisos)
        gasto_rodada += max(g or 0.0, prev["google"])
        bloco, resumo["google"] = relatorio_google(buscas_go, itens, cfg, est)
        L += ["## Google", ""] + bloco
    if alvos_me:
        itens, g = buscar_meta(alvos_me, cfg, rodar, avisos)
        gasto_rodada += max(g or 0.0, prev["anuncios_meta"])
        bloco, resumo["anuncios_meta"] = relatorio_meta(alvos_me, itens, cfg, est)
        L += ["## Anúncios na Meta (Facebook/Instagram)", ""] + bloco
    if avisos:
        L[2:2] = [f"⚠️ {x}" for x in avisos] + [""]

    nome = hoje.strftime("%Y-%m-%d") + ("-avulsa" if avulsa else "") + ("-SIMULACAO" if a.simular else "")
    if (SAIDA / (nome + ".md")).exists():
        nome += "-" + hoje.strftime("%Hh%M")
    SAIDA.mkdir(parents=True, exist_ok=True)
    (SAIDA / (nome + ".md")).write_text("\n".join(L), encoding="utf-8")

    # limpa memória antiga (90 dias) e anota o gasto
    limite = (hoje - dt.timedelta(days=90)).strftime("%Y-%m-%d")
    est["ml_precos"] = {k: v for k, v in est.get("ml_precos", {}).items() if v.get("visto", "") >= limite}
    est["meta_vistos"] = {k: d for k, d in est.get("meta_vistos", {}).items() if d >= limite}
    est["gasto"][mes_atual()] = round(gasto_local + gasto_rodada, 4)
    gravar_json(est_arq, est)

    print(json.dumps({
        "relatorio": str(SAIDA / (nome + ".md")), "resumo": resumo,
        "gasto_rodada_usd": round(gasto_rodada, 4),
        "gasto_mes_usd": round(max(gasto_local + gasto_rodada, gasto_apify or 0), 4),
        "orcamento_mes_usd": orc, "avisos": avisos,
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
