# Этот Dockerfile собирает образ Kafka Connect 
# со всеми нужными коннекторами.
#Он скачивает плагины Debezium, Elasticsearch, 
#Redis, Neo4j и MongoDB, 
#компилирует Java-обработчики и
# добавляет всё это в готовый образ Kafka Connect.
FROM eclipse-temurin:17-jdk-jammy AS plugins
RUN apt-get update && apt-get install -y --no-install-recommends curl unzip && rm -rf /var/lib/apt/lists/*
WORKDIR /build
ARG MAVEN=https://repo.maven.apache.org/maven2
RUN mkdir -p /plugins/redis /plugins/mongo /plugins/neo4j /plugins/transform /plugins/elasticsearch && \
    curl -fsSL --retry 4 https://github.com/lensesio/stream-reactor/releases/download/8.1.0/kafka-connect-redis-8.1.0.zip -o redis.zip && \
    unzip -q redis.zip -d redis && find redis -name '*.jar' -exec cp {} /plugins/redis/ \; && \
    curl -fsSL --retry 4 "$MAVEN/org/mongodb/kafka/mongo-kafka-connect/1.15.0/mongo-kafka-connect-1.15.0-all.jar" -o /plugins/mongo/mongo.jar && \
    curl -fsSL --retry 4 https://github.com/neo4j/neo4j-kafka-connector/releases/download/5.1.15/neo4j-kafka-connect-5.1.15.jar -o /plugins/neo4j/neo4j.jar && \
    curl -fsSL --retry 4 "$MAVEN/io/debezium/debezium-connector-postgres/2.7.4.Final/debezium-connector-postgres-2.7.4.Final-plugin.tar.gz" -o dbz.tgz && tar xzf dbz.tgz -C /plugins && \
    curl -fsSL --retry 4 https://api.hub.confluent.io/api/plugins/confluentinc/kafka-connect-elasticsearch/versions/14.1.0/archive -o es.zip && unzip -q es.zip -d /plugins/elasticsearch && \
    curl -fsSL --retry 4 "$MAVEN/org/postgresql/postgresql/42.7.5/postgresql-42.7.5.jar" -o /plugins/mongo/postgres.jar && cp /plugins/mongo/postgres.jar /plugins/transform/ && \
    curl -fsSL --retry 4 "$MAVEN/org/apache/kafka/connect-api/3.7.1/connect-api-3.7.1.jar" -o connect.jar && \
    curl -fsSL --retry 4 "$MAVEN/org/apache/kafka/kafka-clients/3.7.1/kafka-clients-3.7.1.jar" -o clients.jar
COPY src/ src/
#компиляция java кода
RUN mkdir -p classes && javac --release 17 -cp 'connect.jar:clients.jar:/plugins/redis/*:/plugins/mongo/*' -d classes src/*.java && \
    jar cf /plugins/redis/cards.jar -C classes practice/cards && \
    jar cf /plugins/mongo/hierarchy.jar -C classes practice/mongo && \
    jar cf /plugins/transform/graph-plan.jar -C classes practice/graph
FROM confluentinc/cp-kafka-connect-base:7.7.1
COPY --from=plugins /plugins /opt/connect
