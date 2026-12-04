# Monitoramento contínuo (opcional) — Mercado Livre, Google e anúncios da Meta

Guia do Radar para o monitoramento contínuo: preços no Mercado Livre, resultados do Google e anúncios na Biblioteca de Anúncios da Meta (Facebook/Instagram), com resumo curto **com os links** para o dono.

## REGRA PRINCIPAL: toda busca é pelo script (API do Apify)

- Sempre use `python3 /data/rastreador/rastreador.py`. Ele chama a API do Apify e grava o relatório.
- **Nunca** abra o Mercado Livre, o Google ou o Facebook no navegador, nem tente raspar as páginas com curl, wget ou Playwright. O servidor está num datacenter e esses sites bloqueiam esse tipo de acesso. Além disso, só o script respeita o orçamento.
- Se o script falhar, conte ao dono o erro exato que apareceu. Não tente outro caminho por conta própria.
- Você só lê e informa. Nunca compra nada, não entra em contato com vendedor nem anunciante, não cria conta e não publica nada.

## Comandos

| O que | Comando |
|---|---|
| Rodada do dia (só as fontes marcadas para hoje) | `python3 /data/rastreador/rastreador.py` |
| Todas as fontes agora | `python3 /data/rastreador/rastreador.py --tudo` |
| Busca avulsa no Mercado Livre | `python3 /data/rastreador/rastreador.py --ml "termo 1,termo 2"` |
| Busca avulsa no Google | `python3 /data/rastreador/rastreador.py --google "busca 1,busca 2"` |
| Busca avulsa de anúncios | `python3 /data/rastreador/rastreador.py --anuncios "termo 1,termo 2"` |
| Quanto custa uma busca (não busca nada) | o mesmo comando com `--custo` no fim |
| Gasto do mês e custo mensal previsto | `python3 /data/rastreador/rastreador.py --status` |
| Teste sem gastar (dados falsos) | `python3 /data/rastreador/rastreador.py --simular --tudo` |

## Pedidos avulsos ("procura X no Mercado Livre", "quem está anunciando Y")

1. Rode primeiro com `--custo` e diga ao dono quanto vai custar, por exemplo: "Isso custa uns US$ 0,09 e o mês está em US$ 1,20 de US$ 4,50. Posso buscar?".
2. Busque só depois do "sim". Se o custo for menor que US$ 0,02 (Google, por exemplo), pode buscar direto e só avisar o valor.
3. Se o script disser `PARADO pelo orçamento`, avise o dono e não insista.

Cada termo do Mercado Livre custa cerca de US$ 0,09, porque o Apify cobra uma taxa por termo e o mínimo é de 48 anúncios. Cada busca no Google custa US$ 0,005. Cada anúncio da Meta custa US$ 0,006.

## Rotina diária

A rotina roda `python3 /data/rastreador/rastreador.py` todo dia às 08:00. Em cada dia, o script só busca nas fontes marcadas em `dias` no `config.json`. Se a saída disser "nenhuma fonte marcada para hoje", não mande nada ao dono.

## Como responder

O script imprime um JSON com `relatorio` (o caminho do .md completo), `resumo`, `gasto_rodada_usd`, `gasto_mes_usd` e `avisos`. Leia o relatório e mande no chat:

- **Mercado Livre:** primeiro as quedas de preço, depois os 3 a 5 mais baratos de cada termo. Inclua o preço, o título curto e o link `https://produto.mercadolivre.com.br/...`.
- **Google:** o que entrou de novo no top 10 (marcado com 🆕), a posição do site do dono (se ele cadastrou) e os anúncios pagos, se houver.
- **Anúncios:** os anúncios novos, com a página, a data em que entraram no ar, o texto curto, o link de destino e o link da Biblioteca.
- **No fim:** uma linha com o gasto, por exemplo "Gasto desta busca: US$ 0,18 · mês: US$ 1,40 de US$ 4,50", e os avisos, se houver.

Copie os links exatamente como estão no relatório. Não invente preço, posição ou anúncio: se o relatório não trouxe, diga que não veio.

## Mudar o que é vigiado

Tudo fica em `/data/rastreador/config.json`. Quando o dono pedir ("adiciona o termo X", "vigia a página da loja Y", "tira o Google da segunda"), edite o JSON com Python (`json.load`, depois `json.dump` com `ensure_ascii=False` e `indent=1`). Depois mostre o que mudou e o novo custo mensal (`--status`).

- `mercado_livre.termos`: o que buscar. Use `filtros.minPrice` e `filtros.maxPrice` para a faixa de preço e `palavras_proibidas` para tirar acessórios ("capa", "suporte" e afins).
- `mercado_livre.alerta_queda_pct`: queda mínima, em %, para avisar.
- `google.buscas`: as buscas acompanhadas. Em `google.meus_sites` vai o domínio do dono, sem `https://`, para mostrar a posição dele.
- `anuncios_meta.paginas`: páginas de concorrentes (link do Facebook ou nome da página). É o jeito mais preciso de acompanhar anúncios.
- `anuncios_meta.termos`: busca por palavra. Ela traz muito anúncio genérico (Amazon etc.), por isso o script só mantém os que têm a palavra no texto.
- `dias`: em que dias cada fonte roda: `["segunda", "quinta"]` ou `"todos"`.
- `orcamento_mensal_usd`: trava de gasto. O plano grátis do Apify dá US$ 5 por mês.

Antes de aumentar termos, dias ou itens, mostre o novo custo mensal e peça o "sim" do dono.

## Arquivos

- Relatórios: `/data/rastreador/relatorios/AAAA-MM-DD.md`.
- Memória de preços e anúncios já vistos: `/data/rastreador/estado/` (não apague).
- Token do Apify: `/data/.config/apify-token`. Nunca mostre, copie nem imprima o token.
