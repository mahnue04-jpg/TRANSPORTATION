FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=10000 \
    PYTHONPATH=/app

WORKDIR /app

# Native speech and voice-data packages are required by the offline 30s montage.
# Do not remove licensing review: offline output remains AMBER for publication.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg espeak-ng espeak-ng-data \
    && rm -rf /var/lib/apt/lists/* \
    && command -v ffmpeg \
    && command -v ffprobe \
    && ffmpeg -version >/dev/null \
    && ffprobe -version >/dev/null \
    && ffmpeg -hide_banner -filters 2>&1 | grep -q "flite" \
    && command -v espeak-ng \
    && espeak-ng --voices >/dev/null \
    && espeak-ng -w /tmp/studio-voice-smoke.wav 'Nova Studio offline voice verification' \
    && test -s /tmp/studio-voice-smoke.wav \
    && rm /tmp/studio-voice-smoke.wav

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ /app/
COPY moneymaker/ /moneymaker/
COPY apps/nova-growth-customer-pilot/lib/prospect-policy.js /apps/nova-growth-customer-pilot/lib/prospect-policy.js
RUN PYTHONPATH=/:/app python -c 'from moneymaker.decision_engine import qualify; from moneymaker.website_inspection import inspect_html'

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]

