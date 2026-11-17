# Munshi cloud service. Build from the repository root:   docker build -f cloud/Dockerfile -t munshi-cloud .
FROM python:3.11-slim AS build
WORKDIR /src
COPY protocol ./protocol
COPY cloud ./cloud
RUN pip install --no-cache-dir --prefix=/install ./protocol "./cloud[production]"

FROM python:3.11-slim
# A non-root user with no shell and a data directory it owns (the SQLite file lives there when no PostgreSQL URL is given).
RUN useradd --system --uid 10001 --home-dir /data --shell /usr/sbin/nologin munshi && mkdir /data && chown munshi /data
COPY --from=build /install /usr/local
USER munshi
WORKDIR /data
ENV MUNSHI_HOST=0.0.0.0 MUNSHI_PORT=8080 MUNSHI_DB_PATH=/data/munshi-cloud.sqlite PYTHONUNBUFFERED=1
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4).status == 200 else 1)"
# `serve` applies migrations itself on start. Run `python -m munshi_cloud setup` once to create the first operator account.
ENTRYPOINT ["python", "-m", "munshi_cloud"]
CMD ["serve"]
