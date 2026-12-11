package practice.graph;

import org.apache.kafka.common.config.ConfigDef;
import org.apache.kafka.connect.data.Schema;
import org.apache.kafka.connect.data.Struct;
import org.apache.kafka.connect.sink.SinkRecord;
import org.apache.kafka.connect.transforms.Transformation;
import java.util.Map;

// ключ сообщения Kafka в строковый ID документа Elasticsearch
public final class DocumentKey implements Transformation<SinkRecord> { // контракт преобразования сообщений SinkRecord.

    //На вход приходит исходное сообщение record. 
    // На выходе возвращается сообщение с преобразованным ключом.
    @Override public SinkRecord apply(SinkRecord record) {
        Struct key = (Struct) record.key();
        String id = key.getString("id");
        if (key.schema().field("week_start_date") != null) id += "/" + key.get("week_start_date");
        return record.newRecord(record.topic(), record.kafkaPartition(), Schema.STRING_SCHEMA, id,
                record.valueSchema(), record.value(), record.timestamp());
    }
    @Override public void configure(Map<String,?> config) {}
    @Override public ConfigDef config() { return new ConfigDef(); }//Возвращаем пустое описание настроек
    @Override public void close() {}
}
