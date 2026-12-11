package practice.graph;

import org.apache.kafka.common.config.ConfigDef;
import org.apache.kafka.connect.data.*;
import org.apache.kafka.connect.data.Struct;
import org.apache.kafka.connect.errors.ConnectException;
import org.apache.kafka.connect.sink.SinkRecord;
import org.apache.kafka.connect.transforms.Transformation;
import java.sql.*;
import java.util.*;

// Подготавливает событие Kafka перед выполнением Cypher в Neo4j Sink.
public final class GraphEvent implements Transformation<SinkRecord> {
    private Connection db;

    // Превращает before/after в словарь простых значений.
    // Если строки нет, возвращает пустой словарь.
    private static Map<String,Object> fields(Struct row) {
        Map<String,Object> values = new HashMap<>();
        if (row != null) for (Field f : row.schema().fields()) {
            Object value = row.get(f);
            if (value instanceof String || value instanceof Number || value instanceof Boolean)
                values.put(f.name(), value);
        }
        return values;
    }

    // Выполняет SQL с одним параметром и собирает ID найденных проведений.
    private void schedules(Set<String> ids, String sql, Object id) throws SQLException {
        if (id == null) return;
        try (PreparedStatement q = db.prepareStatement(sql)) {
            q.setString(1, id.toString());
            try (ResultSet rs = q.executeQuery()) {
                while (rs.next()) ids.add(rs.getString(1));
            }
        }
    }

    // Определяет, какие проведения затронуты изменением исходной строки.
    private void affected(String table, Map<String,Object> row, Set<String> ids) throws SQLException {
        if (row.isEmpty()) return;
        switch (table) {
            // Изменилось проведение — берём его ID.
            case "schedule" -> ids.add(row.get("id").toString());

            // Изменилась явка — берём ID соответствующего проведения.
            case "attendance" -> ids.add(row.get("schedule_id").toString());

            // Изменился студент — проверяем проведения его группы.
            case "student" -> schedules(ids,
                    "SELECT id FROM schedule WHERE group_id=?::uuid",
                    row.get("group_id"));

            // Изменилась запись на электив — находим проведения курса
            // для группы этого студента.
            case "student_course" -> {
                try (PreparedStatement q = db.prepareStatement(
                        "SELECT s.id FROM schedule s " +
                        "JOIN student st ON st.group_id=s.group_id " +
                        "JOIN lecture l ON l.id=s.lecture_id " +
                        "WHERE st.id=?::uuid AND l.course_id=?::uuid")) {
                    q.setString(1, row.get("student_id").toString());
                    q.setString(2, row.get("course_id").toString());
                    try (ResultSet rs = q.executeQuery()) {
                        while (rs.next()) ids.add(rs.getString(1));
                    }
                }
            }

            // Изменился курс — находим все проведения его занятий.
            case "lecture_course" -> schedules(ids,
                    "SELECT s.id FROM schedule s " +
                    "JOIN lecture l ON l.id=s.lecture_id WHERE l.course_id=?::uuid",
                    row.get("id"));

            // Изменилась тема занятия — находим все её проведения.
            case "lecture" -> schedules(ids,
                    "SELECT id FROM schedule WHERE lecture_id=?::uuid",
                    row.get("id"));
        }
    }

    // Kafka Connect вызывает этот метод для каждого входящего сообщения.
    @Override public SinkRecord apply(SinkRecord record) {
        // Пропускаем tombstone — сообщение с пустым значением.
        if (record.value() == null) return null;

        // Узнаём исходную таблицу и тип операции Debezium.
        Struct event = (Struct) record.value();
        String table = event.getStruct("source").getString("table");
        String op = event.getString("op");

        // Явки первоначального снимка учитываются при обработке schedule.
        if (table.equals("attendance") && op.equals("r")) return null;

        // Получаем прежнюю и новую версии строки.
        var before = fields(event.getStruct("before"));
        var after = fields(event.getStruct("after"));

        // ID проведений без повторов и их актуальные назначения.
        Set<String> ids = new LinkedHashSet<>();
        List<Map<String,Object>> plans = new ArrayList<>();

        try {
            // Открываем соединение с PostgreSQL при первом обращении.
            if (db == null || db.isClosed())
                db = DriverManager.getConnection(
                        "jdbc:postgresql://postgres/practice_db",
                        System.getenv("PGUSER"),
                        System.getenv("PGPASSWORD"));

            // Для schedule обрабатываем также снимок.
            // Для остальных таблиц назначения пересчитываем при изменениях.
            // Проверяем before и after, чтобы учесть старые и новые связи.
            if (table.equals("schedule") || !op.equals("r")) {
                affected(table, before, ids);
                affected(table, after, ids);
            }

            // Читаем актуальных слушателей, даты и явки затронутых проведений.
            if (!ids.isEmpty()) {
                String sql =
                        "SELECT schedule_id, student_id, lecture_id, scheduled_date, present " +
                        "FROM cdc.assignments WHERE schedule_id=ANY(?)";

                try (PreparedStatement q = db.prepareStatement(sql)) {
                    q.setArray(1, db.createArrayOf("uuid", ids.toArray()));

                    // Одна строка результата — назначение одному студенту.
                    try (ResultSet rs = q.executeQuery()) {
                        while (rs.next())
                            plans.add(Map.of(
                                    "schedule", rs.getString(1),
                                    "student", rs.getString(2),
                                    "lecture", rs.getString(3),
                                    "date", rs.getString(4),
                                    "present", rs.getBoolean(5)));
                    }
                }
            }
        } catch (SQLException ex) {
            // Закрываем соединение и сообщаем Kafka Connect об ошибке.
            close();
            throw new ConnectException("Cannot read lecture assignments", ex);
        }

        // Формируем значение, которое Cypher получит как __value.
        // schedule_ids — какие старые рёбра удалить, plans — какие записать.
        var result = Map.of(
                "op", op,
                "before", before,
                "after", after,
                "schedule_ids", List.copyOf(ids),
                "plans", plans);

        // Возвращаем сообщение с подготовленным значением для Neo4j Sink.
        // Исходное сообщение в топике Kafka сохраняется в прежнем виде.
        return record.newRecord(
                record.topic(),
                record.kafkaPartition(),
                record.keySchema(),
                record.key(),
                null,
                result,
                record.timestamp());
    }

    // Дополнительные параметры преобразования отсутствуют.
    @Override public void configure(Map<String,?> config) {}
    @Override public ConfigDef config() { return new ConfigDef(); }

    // Освобождаем соединение с PostgreSQL при завершении работы.
    @Override public void close() {
        if (db != null)
            try {
                db.close();
            } catch (SQLException ex) {
                throw new ConnectException(ex);
            }
        db = null;
    }
}