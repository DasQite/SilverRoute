FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0 && useradd --create-home web
RUN mkdir -p public && chown web:web public
COPY --chown=web:web . .
USER web
CMD ["sh","deploy/web.sh"]
