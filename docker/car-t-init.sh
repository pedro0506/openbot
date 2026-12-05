#!/bin/sh
# Instala/atualiza o kit do Esquadrão Car-T em /data a cada subida do contêiner e depois inicia o OpenBot.
# - rastreador.py, dossie.py, MONITORAMENTO.md e /data/car-t/validar.py: sempre atualizados com a versão da imagem.
# - config.json e politicas.md: copiados só na primeira vez (não apaga o que o dono ajustou).
# - Token do Apify: se a variável APIFY_TOKEN existir, grava em /data/.config/apify-token (só o dono lê).
KIT=/opt/car-t-kit
mkdir -p /data/rastreador/relatorios /data/rastreador/estado /data/rastreador/dossies \
         /data/car-t/produtos /data/.config 2>/dev/null
for f in rastreador.py dossie.py MONITORAMENTO.md; do
  cp -f "$KIT/$f" "/data/rastreador/$f" 2>/dev/null
done
cp -f "$KIT/validar.py" /data/car-t/validar.py 2>/dev/null
[ -f /data/rastreador/config.json ] || cp "$KIT/config.json" /data/rastreador/config.json 2>/dev/null
cp -f "$KIT/config.json" /data/rastreador/config.exemplo.json 2>/dev/null
[ -f /data/car-t/politicas.md ] || cp "$KIT/politicas.md" /data/car-t/politicas.md 2>/dev/null
# Atualiza a instrução completa dos agentes já importados (imported/INSTRUCOES.md),
# reconhecendo cada agente pela primeira linha do arquivo ("# Agente: Radar — ...").
for alvo in /data/OpenBot/Agents/*/imported/INSTRUCOES.md; do
  [ -f "$alvo" ] || continue
  cab=$(head -n 1 "$alvo")
  for novo in "$KIT"/agentes/*.md; do
    if [ "$(head -n 1 "$novo")" = "$cab" ] && ! cmp -s "$novo" "$alvo"; then
      cp -f "$novo" "$alvo" && echo "car-t-init: instrução atualizada em $alvo"
    fi
  done
done
if [ -n "$APIFY_TOKEN" ]; then
  (umask 077; printf '%s' "$APIFY_TOKEN" > /data/.config/apify-token)
fi
unset APIFY_TOKEN
exec "$@"
