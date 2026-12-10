package practice.mongo;

import com.mongodb.client.model.*;
import com.mongodb.kafka.connect.sink.MongoSinkTopicConfig;
import com.mongodb.kafka.connect.sink.cdc.CdcHandler;
import com.mongodb.kafka.connect.sink.converter.SinkDocument;
import org.apache.kafka.connect.errors.ConnectException;
import org.bson.*;
import java.sql.*;
import java.util.*;

/** One MongoDB document per university, rebuilt from committed relational data. */
public final class Organization extends CdcHandler {
    public Organization(MongoSinkTopicConfig config) { super(config); }

    @Override public Optional<WriteModel<BsonDocument>> handle(SinkDocument record) {
        if (record.getValueDoc().isEmpty()) return Optional.empty();
        BsonDocument event = record.getValueDoc().get();
        String table = event.getDocument("source").getString("table").getValue();
        String op = event.getString("op").getValue();
        boolean root = table.equals("university");
        // The root snapshot already includes all child tables.
        if (op.equals("r") && !root) return Optional.empty();
        String rootId = root ? event.getDocument(op.equals("d") ? "before" : "after")
                .getString("id").getValue() : null;
        String sql = "SELECT document::text FROM cdc.organization" + (root ? " WHERE id=?::uuid" : "");
        try (Connection db = DriverManager.getConnection("jdbc:postgresql://postgres/practice_db",
                System.getenv("PGUSER"), System.getenv("PGPASSWORD"));
             PreparedStatement statement = db.prepareStatement(sql)) {
            if (root) statement.setString(1, rootId);
            try (ResultSet rs = statement.executeQuery()) {
                if (root) {
                    var filter = Filters.eq("_id", rootId);
                    if (!rs.next()) return Optional.of(new DeleteOneModel<>(filter));
                    return Optional.of(new ReplaceOneModel<>(filter, BsonDocument.parse(rs.getString(1)),
                            new ReplaceOptions().upsert(true)));
                }
                // A moved child can affect two universities. Update both in one WriteModel.
                BsonArray branches = new BsonArray();
                List<String> ids = new ArrayList<>();
                while (rs.next()) {
                    BsonDocument document = BsonDocument.parse(rs.getString(1));
                    ids.add(document.getString("_id").getValue());
                    BsonArray values = new BsonArray(List.of(new BsonString("$_id"), document.get("_id")));
                    branches.add(new BsonDocument("case", new BsonDocument("$eq", values))
                            .append("then", new BsonDocument("$literal", document)));
                }
                if (ids.isEmpty()) return Optional.empty();
                BsonDocument choose = new BsonDocument("branches", branches).append("default", new BsonString("$$ROOT"));
                return Optional.of(new UpdateManyModel<>(Filters.in("_id", ids),
                        List.of(new BsonDocument("$replaceWith", new BsonDocument("$switch", choose)))));
            }
        } catch (SQLException ex) { throw new ConnectException("Cannot read university hierarchy", ex); }
    }
}
