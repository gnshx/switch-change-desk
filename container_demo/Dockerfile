FROM python:3.12-alpine
RUN adduser -D -H app
WORKDIR /app
COPY app.py .
USER app
EXPOSE 8080
CMD ["python", "app.py"]
