# Build the real GGDS stylesheet, then ship only the small Python app.
FROM node:22-bookworm-slim AS ggds-assets
WORKDIR /build
COPY package.json ./
RUN npm install --ignore-scripts --no-audit --no-fund
COPY app.py core.py moderation.py preview.py ./
COPY tools/ ./tools/
COPY static/ ./static/
RUN npm run ggds:assets

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py core.py moderation.py preview.py ./
COPY static/ ./static/
COPY --from=ggds-assets /build/static/ggds.min.css ./static/ggds.min.css
EXPOSE 10000
CMD ["sh","-c","exec uvicorn app:app --host 0.0.0.0 --port $PORT"]
