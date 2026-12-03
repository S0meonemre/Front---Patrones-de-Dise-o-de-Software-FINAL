FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8001 \
    TECHSOLUTIONS_API=http://backend:8001

WORKDIR /app

COPY src/ ./

EXPOSE 8001

CMD ["python", "app.py"]
