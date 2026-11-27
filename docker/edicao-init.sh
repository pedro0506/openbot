#!/bin/bash
# Roda a cada início do container, como o usuário openbot, e depois passa para o OpenBot.
# Recria no /data (volume) os atalhos que as skills esperam encontrar na casa do usuário.
mkdir -p /data/.edite-reels/bin /data/whisper-models /data/.claude/skills \
         "/data/Documents/CLAUDE/Edição com IA" 2>/dev/null
for b in ffmpeg ffprobe node npm npx; do
  ln -sf "$(command -v "$b")" "/data/.edite-reels/bin/$b" 2>/dev/null
done
ln -sf /usr/bin/git /data/.edite-reels/bin/git 2>/dev/null
exec "$@"
