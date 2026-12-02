# Kurbelwerk-Server: nur Python-Standardbibliothek, keine Zusatzpakete.
FROM python:3.12-slim
ARG BUILD_SHA=dev
LABEL org.opencontainers.image.title="Kurbelwerk-Server" \
      org.opencontainers.image.description="Gemeinsam fahren, Gruppenfahrten und Bestenlisten für Kurbelwerk" \
      org.opencontainers.image.source="https://github.com/Marwaeck/kurbelwerk-server" \
      org.opencontainers.image.revision="${BUILD_SHA}"
WORKDIR /app
COPY kurbelwerk_server.py icon.png VERSION ./
ENV PYTHONUNBUFFERED=1 KURBELWERK_DATA=/data KURBELWERK_PORT=8080
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=2)"
CMD ["python", "/app/kurbelwerk_server.py"]
