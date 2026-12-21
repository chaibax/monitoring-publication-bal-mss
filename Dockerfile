# Deux images : le site statique et le collecteur. Voir la décision 13.
FROM python:3.12-slim AS dsfr
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /site
COPY web/ ./
RUN bash fetch-dsfr.sh && rm -f ./*.sh

FROM nginx:1.29-alpine AS web
COPY serveur/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=dsfr /site/ /usr/share/nginx/html/

FROM python:3.12-slim AS collecteur
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=Europe/Paris
WORKDIR /app
COPY ingest/ ingest/
COPY serveur/ serveur/
COPY .github/tchap.py .github/tchap.py
USER 1000:1000
CMD ["python", "-m", "serveur.boucle"]
