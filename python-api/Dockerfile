FROM python:3.13-alpine
WORKDIR /app
COPY requirements.txt ./
COPY app.py ./
EXPOSE 8082
CMD ["python", "-u", "app.py"]
