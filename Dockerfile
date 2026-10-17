FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py schemaorg-current-https.jsonld ./

# Données et résultats montés en volume : /app/WDC_Analysis
VOLUME /app/WDC_Analysis

ENTRYPOINT ["python", "main.py"]
