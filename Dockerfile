# Stage 1: Build do Frontend React + TypeScript (Vite)
FROM node:24-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Runtime Python + FastAPI (container único para Azure)
FROM python:3.12-slim

# 2. Instala dependencias do sistema operacional necessarias para audio (ffmpeg)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
 && rm -rf /var/lib/apt/lists/*

# 3. Cria e define o diretorio de trabalho da aplicacao
WORKDIR /app

# 4. Instala a versao PyTorch otimizada para CPU (evita baixar gigabytes de pacotes CUDA)
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

# 5. Copia e instala as dependencias Python (aproveitando o cache de camadas)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 6. Copia o codigo-fonte da aplicacao e o bundle estatico do React gerado no Stage 1
COPY . .
COPY --from=frontend-builder /frontend/dist /app/frontend/dist

# 7. Configuracoes de ambiente para Python e cache de modelos de IA
ARG GIT_SHA=desconhecido
ENV PYTHONPATH=/app:/app/src \
    HF_HOME=/cache/huggingface \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GIT_SHA=${GIT_SHA}

# 8. Porta padrao exposta
EXPOSE 8000

# 9. Healthcheck leve usando stdlib Python (sem precisar de curl)
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=3)" || exit 1

# 10. Comando padrao de inicializacao do servidor web (adaptavel a porta da nuvem ou 8000 local)
CMD ["sh", "-c", "uvicorn src.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
