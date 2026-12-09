FROM python:3.11-slim
WORKDIR /srv
COPY backend/requirements.lock /srv/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app /srv/app
COPY config /srv/config
COPY docs/manual /srv/manual
COPY docs/distribution /srv/distribution
COPY docs/guidebook /srv/guides/docs/guidebook
COPY migration/index.html migration/StockYao_Migration_Tools.zip /srv/guides/migration/
ENV GUIDE_DIR=/srv/guides
ENV MANUAL_DIR=/srv/manual PYTHONPATH=/srv DATA_DIR=/data STRATEGY_CONFIG=/srv/config/strategies.yaml
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
