package practice.graph;

import org.apache.kafka.common.config.ConfigDef;
import org.apache.kafka.connect.data.*;
import org.apache.kafka.connect.data.Struct;
import org.apache.kafka.connect.errors.ConnectException;
import org.apache.kafka.connect.sink.SinkRecord;
import org.apache.kafka.connect.transforms.Transformation;
import java.sql.*;
import java.util.*;

/** Attach the current listeners of each affected schedule before the Cypher write. */
public final class GraphEvent implements Transformation<SinkRecord> {
    private Connection db;
    private static Map<String,Object> fields(Struct row) {
        Map<String,Object> values = new HashMap<>();
        if (row != null) for (Field f : row.schema().fields()) {
            Object value = row.get(f);
            if (value instanceof String || value instanceof Number || value instanceof Boolean)
                values.put(f.name(), value);
        }
        return values;
    }
    private void schedules(Set<String> ids, String sql, Object id) throws SQLException {
        if (id == null) return;
        try (PreparedStatement q = db.prepareStatement(sql)) {
            q.setString(1, id.toString());
            try (ResultSet rs = q.executeQuery()) { while (rs.next()) ids.add(rs.getString(1)); }
        }
    }
    private void affected(String table, Map<String,Object> row, Set<String> ids) throws SQLException {
        if (row.isEmpty()) return;
        switch (table) {
            case "schedule" -> ids.add(row.get("id").toString());
            case "attendance" -> ids.add(row.get("schedule_id").toString());
            case "student" -> schedules(ids, "SELECT id FROM schedule WHERE group_id=?::uuid", row.get("group_id"));
            case "student_course" -> {
                try (PreparedStatement q = db.prepareStatement("SELECT s.id FROM schedule s JOIN student st ON st.group_id=s.group_id JOIN lecture l ON l.id=s.lecture_id WHERE st.id=?::uuid AND l.course_id=?::uuid")) {
                    q.setString(1, row.get("student_id").toString());
                    q.setString(2, row.get("course_id").toString());
                    try (ResultSet rs = q.executeQuery()) { while (rs.next()) ids.add(rs.getString(1)); }
                }
            }
            case "lecture_course" -> schedules(ids, "SELECT s.id FROM schedule s JOIN lecture l ON l.id=s.lecture_id WHERE l.course_id=?::uuid", row.get("id"));
            case "lecture" -> schedules(ids, "SELECT id FROM schedule WHERE lecture_id=?::uuid", row.get("id"));
        }
    }
    @Override public SinkRecord apply(SinkRecord record) {
        if (record.value() == null) return null;
        Struct event = (Struct) record.value();
        String table = event.getStruct("source").getString("table");
        String op = event.getString("op");
        if (table.equals("attendance") && op.equals("r")) return null;
        var before = fields(event.getStruct("before"));
        var after = fields(event.getStruct("after"));
        Set<String> ids = new LinkedHashSet<>();
        List<Map<String,Object>> plans = new ArrayList<>();
        try {
            if (db == null || db.isClosed()) db = DriverManager.getConnection("jdbc:postgresql://postgres/practice_db",
                    System.getenv("PGUSER"), System.getenv("PGPASSWORD"));
            if (table.equals("schedule") || !op.equals("r")) {
                affected(table, before, ids);
                affected(table, after, ids);
            }
            if (!ids.isEmpty()) {
                String sql = "SELECT schedule_id, student_id, lecture_id, scheduled_date, present FROM cdc.assignments WHERE schedule_id=ANY(?)";
                try (PreparedStatement q = db.prepareStatement(sql)) {
                    q.setArray(1, db.createArrayOf("uuid", ids.toArray()));
                    try (ResultSet rs = q.executeQuery()) {
                        while (rs.next()) plans.add(Map.of("schedule", rs.getString(1), "student", rs.getString(2),
                                "lecture", rs.getString(3), "date", rs.getString(4), "present", rs.getBoolean(5)));
                    }
                }
            }
        } catch (SQLException ex) { close(); throw new ConnectException("Cannot read lecture assignments", ex); }
        var result = Map.of("op",op,"before",before,"after",after,"schedule_ids",List.copyOf(ids),"plans",plans);
        return record.newRecord(record.topic(), record.kafkaPartition(), record.keySchema(), record.key(),
                null, result, record.timestamp());
    }
    @Override public void configure(Map<String,?> config) {}
    @Override public ConfigDef config() { return new ConfigDef(); }
    @Override public void close() {
        if (db != null) try { db.close(); } catch (SQLException ex) { throw new ConnectException(ex); }
        db = null;
    }
}
