FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PORT=8000 \
    TECHSOLUTIONS_API=http://backend:8001

WORKDIR /app
COPY src/ ./

EXPOSE 8000

CMD ["python", "app.py", "--port", "8000"]
