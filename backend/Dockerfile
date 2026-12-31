FROM maven:3.9-eclipse-temurin-17 AS ecv2-verifier-build

WORKDIR /build
COPY google-pay-verifier/pom.xml ./pom.xml
COPY google-pay-verifier/src ./src
RUN mvn -q -DskipTests package

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app

COPY --from=ecv2-verifier-build /build/target/google-pay-ecv2-verifier-1.0.0.jar /app/google-pay-verifier.jar
COPY --chown=app:app . .
RUN chown app:app /app/google-pay-verifier.jar
USER app

# Render supplies PORT. The default also supports local Docker runs.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port \${PORT:-10000}"]
