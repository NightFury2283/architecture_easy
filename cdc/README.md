# Лабораторные работы 4 и 5

Выполняйте команды в PowerShell из папки `practice01-databases`. Проект Compose называется `practice-cdc`. У него отдельные тома и порты. Для Swagger используются существующие `labs/.env` и RSA-ключи ЛР1–3. На новой машине подготовьте их командами `python -m pip install cryptography` и `python scripts/prepare_local.py`.

## ЛР4. Первый запуск

```powershell
$env:COMPOSE_FILE = 'cdc/compose.yaml'
$env:COMPOSE_ENV_FILES = 'labs/.env'
docker compose up -d --build postgres broker schema-registry kafka-connect kafka-ui redis elasticsearch
docker compose exec postgres psql -U admin -d practice_db -c "SHOW wal_level" -c "TABLE pg_publication"
docker compose exec postgres psql -U admin -d practice_db -c "SELECT * FROM pg_create_logical_replication_slot('verify_wal2json','wal2json',true)"
docker compose exec postgres psql -U admin -d practice_db -c "SELECT count(*) FROM student"
```

При первом запуске в пустую базу загрузите данные. **Генератор очищает таблицы перед вставкой**. Если база уже заполнена, пропустите следующую команду.

```powershell
docker compose run --rm generator --only pg
```

Дождитесь ответа REST API и зарегистрируйте конфигурации.

```powershell
Invoke-RestMethod http://localhost:18083/connector-plugins | Select-Object class
python cdc/register.py 4
Invoke-RestMethod 'http://localhost:18083/connectors?expand=status' | ConvertTo-Json -Depth 10
```

В [Kafka UI](http://localhost:18080) откройте Topics → practice.public.student → Messages. Старые строки приходят с `op=r`. В PostgreSQL после `COMMIT` вставка, изменение и удаление дают соответственно `c`, `u`, `d`. Временный слот выше проверяет наличие wal2json и закрывается вместе с сеансом. Рабочий слот `practice_slot` использует pgoutput и публикацию pub. Schema Registry хранит схемы Avro.
