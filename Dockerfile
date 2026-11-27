FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 TZ=Europe/Istanbul
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8765
CMD ["streamlit", "run", "app.py", "--server.port", "8765", "--server.address", "0.0.0.0"]
