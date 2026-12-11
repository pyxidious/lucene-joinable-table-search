package it.uniroma3.id.hw5;

import org.apache.lucene.document.Document;
import org.apache.lucene.document.Field;
import org.apache.lucene.document.NumericDocValuesField;
import org.apache.lucene.document.SortedDocValuesField;
import org.apache.lucene.document.StoredField;
import org.apache.lucene.document.StringField;
import org.apache.lucene.index.IndexWriter;
import org.apache.lucene.index.IndexWriterConfig;
import org.apache.lucene.store.FSDirectory;
import org.apache.lucene.util.BytesRef;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

final class LuceneIndex {
    static final String VALUE = "value";
    static final String TABLE = "table_id";
    static final String POSITION = "column_position";
    static final String TABLE_SORT = "table_id_sort";
    static final String POSITION_SORT = "column_position_sort";
    static final String PAGE = "page";
    static final String HEADER = "header";
    static final String CORPUS_HASH = "corpus_sha256";

    private LuceneIndex() {}

    static MentorReader.Stats build(Path source, Path index, long tableLimit) throws IOException {
        if (tableLimit < 1) {
            throw new IllegalArgumentException("Il limite deve essere almeno 1.");
        }
        Path target = index.toAbsolutePath();
        Files.createDirectories(target.getParent());
        Files.createDirectory(target);
        var config = new IndexWriterConfig()
                .setOpenMode(IndexWriterConfig.OpenMode.CREATE)
                .setCommitOnClose(false)
                .setRAMBufferSizeMB(64);
        try (var directory = FSDirectory.open(target);
             var writer = new IndexWriter(directory, config)) {
            var stats = new MentorReader().read(source, tableLimit, column -> writer.addDocument(document(column)));
            writer.setLiveCommitData(Map.of(CORPUS_HASH, stats.corpusHash()).entrySet());
            writer.commit();
            return stats;
        } catch (IOException | RuntimeException e) {
            try {
                Files.deleteIfExists(target.resolve(IndexWriter.WRITE_LOCK_NAME));
                Files.delete(target);
            } catch (IOException cleanup) {
                e.addSuppressed(cleanup);
            }
            throw e;
        }
    }

    static FSDirectory openExisting(Path index) throws IOException {
        if (!Files.isDirectory(index)) {
            throw new IOException("Directory dell'indice inesistente: " + index);
        }
        return FSDirectory.open(index);
    }

    static Document document(Column column) {
        var document = new Document();
        document.add(new StoredField(TABLE, column.id().table()));
        document.add(new StoredField(POSITION, column.id().position()));
        // UTF-16BE byte order agrees with String.compareTo, also for non-ASCII table IDs.
        document.add(new SortedDocValuesField(TABLE_SORT,
                new BytesRef(column.id().table().getBytes(StandardCharsets.UTF_16BE))));
        document.add(new NumericDocValuesField(POSITION_SORT, column.id().position()));
        document.add(new StoredField(PAGE, column.page()));
        document.add(new StoredField(HEADER, column.header()));
        for (String value : column.values()) {
            document.add(new StringField(VALUE, value, Field.Store.NO));
        }
        return document;
    }
}
