FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Amman
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home cafequick
COPY Backend Backend
COPY Database Database
COPY Frontend Frontend
COPY Operations Operations
USER cafequick
EXPOSE 8000
CMD ["sh", "-ec", "if [ \"$CAFEQUICK_DEMO_MENU\" = 1 ]; then python Operations/initialize.py; fi; exec python -m uvicorn Backend.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --proxy-headers --forwarded-allow-ips '*' --no-access-log"]
