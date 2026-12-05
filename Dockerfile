FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY durcheck ./durcheck
COPY data/snapshot.sqlite ./data/snapshot.sqlite
COPY server.py .
ENV MCP_PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "server.py"]
