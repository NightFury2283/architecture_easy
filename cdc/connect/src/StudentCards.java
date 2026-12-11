package practice.cards;

import io.lenses.streamreactor.connect.redis.sink.RedisSinkConnector;
import org.apache.kafka.connect.connector.Task;
import org.apache.kafka.connect.data.Struct;
import org.apache.kafka.connect.sink.SinkRecord;
import org.apache.kafka.connect.sink.SinkTask;
import redis.clients.jedis.Jedis;
import java.time.LocalDate;
import java.util.Collection;
import java.util.Map;

//получает события изменения студентов из Kafka и поддерживает их карточки в Redis. 
// Карточка хранится как Redis Hash под ключом:
//student:23Б1000

public final class StudentCards extends RedisSinkConnector {
    @Override public Class<? extends Task> taskClass() { return HashTask.class; }

    public static final class HashTask extends SinkTask {
        private Jedis redis;
        private static final String[] FIELDS = {"id", "student_card_number", "first_name",
            "last_name", "patronymic", "email", "enrollment_date", "group_id", "department_id"};

        @Override public String version() { return "1"; }
        @Override public void start(Map<String, String> config) {
            //jedis - библиотека для обращения к редису
            redis = new Jedis(config.get("connect.redis.host"), Integer.parseInt(config.get("connect.redis.port")));
            redis.auth(config.get("connect.redis.password"));
        }
        //обновление карточки (с транзакцией)
        @Override public void put(Collection<SinkRecord> records) {
            for (SinkRecord record : records) {
                if (record.value() == null) continue;
                Struct event = (Struct) record.value();
                Struct before = event.getStruct("before");
                Struct after = event.getStruct("after");
                try (var tx = redis.multi()) {
                    if (before != null) tx.del("student:" + before.getString("student_card_number"));
                    if (after != null) {
                        String key = "student:" + after.getString("student_card_number");
                        for (String field : FIELDS) {
                            Object value = after.get(field);
                            if (value == null) tx.hdel(key, field);
                            else if (field.equals("enrollment_date"))
                                tx.hset(key, field, LocalDate.ofEpochDay(((Number)value).longValue()).toString());
                            else tx.hset(key, field, value.toString());
                        }
                    }
                    tx.exec();
                }
            }
        }
        @Override public void stop() { if (redis != null) redis.close(); }
    }
}
