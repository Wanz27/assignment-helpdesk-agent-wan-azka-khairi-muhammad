# Dockerfile IT Helpdesk Assistant
# Mengikuti pola Sesi 14.2: FROM python -> WORKDIR -> COPY -> RUN pip -> CMD

# 1. Base image dengan versi Python yang terkunci
FROM python:3.11-slim

# Output Python langsung tampil di log container dan tidak membuat file .pyc
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# 2. Direktori kerja di dalam container
WORKDIR /app

# 3. Copy requirements.txt terlebih dahulu, lalu install dependencies.
#    Layer ini di-cache sehingga build ulang saat kode berubah jauh lebih cepat.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copy source code aplikasi dan data (knowledge base + mock tiket).
#    File sensitif seperti .env dikecualikan melalui .dockerignore.
COPY app/ ./app/
COPY data/ ./data/

# 5. Port yang digunakan aplikasi
EXPOSE 8000

# 6. Jalankan FastAPI dengan Uvicorn. Host 0.0.0.0 agar dapat diakses dari luar container.
#    API key TIDAK ditanam di image, melainkan disuntikkan saat runtime:
#    docker run -p 8000:8000 --env-file .env it-helpdesk-assistant
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
