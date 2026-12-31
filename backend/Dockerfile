FROM maven:3.9.9-eclipse-temurin-17 AS google-pay-build
WORKDIR /build
COPY google-pay-crypto/pom.xml ./pom.xml
COPY google-pay-crypto/src ./src
RUN mvn -q -DskipTests package

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-21-jre-headless \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY --from=google-pay-build /build/target/google-pay-crypto.jar /opt/google-pay-crypto.jar
COPY --chown=app:app . .
USER app
EXPOSE 10000
CMD ["sh", "-c", "java -jar /opt/google-pay-crypto.jar & exec uvicorn main:app --host 0.0.0.0 --port \${PORT:-10000}"]
