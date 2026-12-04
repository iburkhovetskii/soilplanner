FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=contract / backend/erp_contract/
COPY __init__.py main.py erp_mock/
COPY data/ erp_mock/data/

EXPOSE 8000
CMD ["uvicorn", "erp_mock.main:app", "--host", "0.0.0.0", "--port", "8000"]
