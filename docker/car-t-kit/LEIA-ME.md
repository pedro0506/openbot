# Esquadrão Car-T: instalação pelo Coolify

Esta branch (`amigo`) monta o OpenBot oficial e acrescenta as ferramentas do Esquadrão Car-T:
- `dossie.py`: seu anúncio contra os campeões de venda no Mercado Livre, pela API do Apify;
- `rastreador.py`: monitoramento diário opcional, que vem desligado.

A cada deploy, o contêiner copia as ferramentas para `/data/rastreador/`. O `config.json` e o `/data/car-t/politicas.md` só são copiados na primeira vez, então os seus ajustes ficam.

## 1. Deploy no Coolify
1. Na aplicação do OpenBot, em **Configuration → General**, preencha:
   - repositório: `https://github.com/pedro0506/openbot`
   - branch: `amigo`
   - Base Directory: `/docker`
   - Docker Compose Location: `/compose.yaml`
2. Em **Environment Variables**, crie `APIFY_TOKEN` com o token do Apify. Ele fica em apify.com → Settings → API & Integrations.
3. Clique em **Deploy**. Na primeira vez, entre na aba **Terminal** do contêiner e rode `openbot login`.

Os dados ficam no volume `openbot-data`: trocar a branch ou fazer novo deploy não apaga agentes nem conversas.

## 2. Importar os agentes
1. Baixe `esquadrao-car-t-openbot.zip` desta pasta. No GitHub: abra o arquivo e clique em **Download raw file**.
2. No OpenBot, vá em **Server settings → Import**, escolha o zip e importe os 5 agentes e o grupo **Esquadrão Car-T**.
3. Em cada agente, confira se o provedor está escolhido e se a pesquisa na web está ligada.

## 3. Preencher as políticas da loja
Peça a qualquer agente: "Preenche `/data/car-t/politicas.md` com: garantia de 90 dias…".

## Uso
No grupo **Esquadrão Car-T**, mande sempre começando com `@Radar`:

> @Radar otimiza este anúncio: https://produto.mercadolivre.com.br/MLB-... — termos: "bomba dagua gol g5 1.0"

O Radar mostra o custo (cerca de US$ 0,38 por dossiê) e pede o "sim". Depois, a cadeia Radar → Lupa → Escriba → Prisma → Sentinela entrega o `PACOTE-FINAL.md` em `/data/car-t/produtos/<código>/`. Nenhum agente publica no Mercado Livre.

Sem o `@Radar` no começo, o roteador do grupo pode mandar o pedido para vários agentes ao mesmo tempo, e o OpenBot recusa a passagem de vez entre eles. Se a cadeia parar, o último agente deixa pronta uma linha `@Próximo sua vez: pasta …` para você mandar no grupo.

A cada deploy, a instrução completa dos 5 agentes (`imported/INSTRUCOES.md`) é atualizada sozinha.
