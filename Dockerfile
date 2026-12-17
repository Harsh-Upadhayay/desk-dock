# One small image: Python's standard library only, no packages to install.
FROM python:3.13-alpine
RUN adduser -D -u 10001 dock && apk add --no-cache tzdata
COPY src/ /app/
USER 10001
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-m", "dock.main"]
