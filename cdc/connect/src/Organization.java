package practice.mongo;

import com.mongodb.client.model.*;
import com.mongodb.kafka.connect.sink.MongoSinkTopicConfig;
import com.mongodb.kafka.connect.sink.cdc.CdcHandler;
import com.mongodb.kafka.connect.sink.converter.SinkDocument;
import org.apache.kafka.connect.errors.ConnectException;
import org.bson.*;
import java.sql.*;
import java.util.*;

// Обработчик MongoDB Sink: по событию Kafka обновляет иерархию университета.
public final class Organization extends CdcHandler {
    // Передаём настройки коннектора родительскому обработчику.
    public Organization(MongoSinkTopicConfig config) {
        super(config);
    }

    // Возвращает операцию записи, которую выполнит MongoDB Sink.
    @Override public Optional<WriteModel<BsonDocument>> handle(SinkDocument record) {
        // Пропускаем сообщение без значения — tombstone.
        if (record.getValueDoc().isEmpty()) return Optional.empty();

        // Получаем событие Debezium, исходную таблицу и тип операции.
        BsonDocument event = record.getValueDoc().get();
        String table = event.getDocument("source").getString("table").getValue();
        String op = event.getString("op").getValue();

        // university соответствует корневому документу MongoDB.
        boolean root = table.equals("university");

        // При снимке университет сразу читается со всей вложенной структурой.
        // События снимка дочерних таблиц повторно её не пересобирают.
        if (op.equals("r") && !root) return Optional.empty();

        // Для события университета берём его ID.
        // При удалении ID находится в before, иначе — в after.
        String rootId = root
                ? event.getDocument(op.equals("d") ? "before" : "after")
                       .getString("id").getValue()
                : null;

        // Представление cdc.organization собирает вложенные документы в SQL.
        // Для университета читаем один документ, для дочерней таблицы — все.
        String sql = "SELECT document::text FROM cdc.organization"
                + (root ? " WHERE id=?::uuid" : "");

        // Открываем PostgreSQL и подготавливаем запрос.
        // Соединение и запрос автоматически закроются после блока try.
        try (Connection db = DriverManager.getConnection(
                    "jdbc:postgresql://postgres/practice_db",
                    System.getenv("PGUSER"),
                    System.getenv("PGPASSWORD"));
             PreparedStatement statement = db.prepareStatement(sql)) {

            // Подставляем ID, если обрабатывается конкретный университет.
            if (root) statement.setString(1, rootId);

            try (ResultSet rs = statement.executeQuery()) {
                // Событие самой таблицы university.
                if (root) {
                    var filter = Filters.eq("_id", rootId);

                    // Университета уже нет в PostgreSQL — удаляем документ.
                    if (!rs.next())
                        return Optional.of(new DeleteOneModel<>(filter));

                    // Заменяем документ актуальной иерархией.
                    // upsert создаёт его, если он ещё отсутствует в MongoDB.
                    return Optional.of(new ReplaceOneModel<>(
                            filter,
                            BsonDocument.parse(rs.getString(1)),
                            new ReplaceOptions().upsert(true)));
                }

                // Для изменений дочерних таблиц готовим актуальные документы
                // всех существующих университетов, включая обе стороны переноса.
                BsonArray branches = new BsonArray();
                List<String> ids = new ArrayList<>();

                while (rs.next()) {
                    // Превращаем JSON из PostgreSQL в BSON-документ MongoDB.
                    BsonDocument document =
                            BsonDocument.parse(rs.getString(1));
                    ids.add(document.getString("_id").getValue());

                    // Условие: ID текущего документа MongoDB равен ID университета.
                    BsonArray values = new BsonArray(List.of(
                            new BsonString("$_id"),
                            document.get("_id")));

                    // Если ID совпал, выбираем новую иерархию этого университета.
                    // $literal позволяет использовать документ как готовые данные.
                    branches.add(
                            new BsonDocument("case",
                                    new BsonDocument("$eq", values))
                            .append("then",
                                    new BsonDocument("$literal", document)));
                }

                // Если университетов нет, операция записи не требуется.
                if (ids.isEmpty()) return Optional.empty();

                // $switch выбирает новый документ по совпадению ID.
                // $$ROOT сохраняет текущий документ, если совпадений нет.
                BsonDocument choose = new BsonDocument("branches", branches)
                        .append("default", new BsonString("$$ROOT"));

                // Обновляем существующие документы выбранных университетов.
                // $replaceWith заменяет каждый документ выбранной иерархией.
                return Optional.of(new UpdateManyModel<>(
                        Filters.in("_id", ids),
                        List.of(new BsonDocument("$replaceWith",
                                new BsonDocument("$switch", choose)))));
            }
        } catch (SQLException ex) {
            // Передаём ошибку чтения PostgreSQL в Kafka Connect.
            throw new ConnectException(
                    "Cannot read university hierarchy", ex);
        }
    }
}