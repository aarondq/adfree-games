FROM python:3.12-alpine
WORKDIR /app
COPY index.html mahjong.html tilematch.html solitaire.html balloons.html fun.js track.js sw.js stats.html manifest.webmanifest server.py ./
COPY icons ./icons
ENV HOST=0.0.0.0 PORT=8080 DATA_DIR=/data
EXPOSE 8080
VOLUME ["/data"]
CMD ["python3", "server.py"]
