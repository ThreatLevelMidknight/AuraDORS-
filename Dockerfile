FROM python:3.10-slim

WORKDIR /app

# Install system utilities and clean up to keep the image slim
RUN apt-get update && apt-get install -y \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# Install python packages
RUN pip install --no-cache-dir -r requirements.txt

# Warm the model cache at build time to enable instant startup and local portability
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

# Copy source directory
COPY src/ ./src/

EXPOSE 8000

CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
