package it.uniroma3.id.hw5;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.lucene.index.DirectoryReader;
import org.apache.lucene.store.FSDirectory;
import org.apache.lucene.util.IOUtils;

import java.io.Closeable;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;

final class WebCorpus implements Closeable {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final int PREVIEW_ROWS = 8;
    private static final int PREVIEW_COLUMNS = 8;

    record Cell(String value, boolean header) {}
    record Preview(List<Integer> columns, List<List<Cell>> rows, boolean truncated) {}

    private final FSDirectory directory;
    final DirectoryReader reader;
    final MergeList merge;
    final long tables;
    final String hash;
    final List<Column> columns;
    private final Map<String, JsonNode> source;

    static WebCorpus small(Path data, Path index) throws IOException {
        var stats = LuceneIndex.build(data, index, Long.MAX_VALUE);
        var columns = new ArrayList<Column>();
        var loaded = new MentorReader().read(data, Long.MAX_VALUE, columns::add);
        if (!stats.corpusHash().equals(loaded.corpusHash())) {
            throw new IOException("The source changed while its demo index was being built.");
        }
        var tables = new HashMap<String, JsonNode>();
        try (var lines = Files.newBufferedReader(data)) {
            for (String line; (line = lines.readLine()) != null;) {
                if (!line.isBlank()) {
                    JsonNode table = JSON.readTree(line);
                    tables.put(table.path("_id").path("$oid").asText(), table);
                }
            }
        }
        return new WebCorpus(index, stats.tables(), Math.toIntExact(stats.columns()),
                Set.of(stats.corpusHash()), columns, tables);
    }

    static WebCorpus full(Path index, JsonNode profile, JsonNode semanticManifest) throws IOException {
        long tables = profile.path("tables").asLong();
        int columns = profile.path("indexable_columns").asInt();
        var hashes = new HashSet<String>();
        hashes.add(profile.path("corpus_sha256").asText());
        if (semanticManifest.path("corpus_counts").path("tables").asLong() == tables
                && semanticManifest.path("corpus_counts").path("columns").asInt() == columns) {
            hashes.add(semanticManifest.path("corpus_sha256").asText());
        }
        return new WebCorpus(index, tables, columns, hashes, List.of(), Map.of());
    }

    private WebCorpus(Path index, long tables, int expectedColumns, Set<String> hashes,
                      List<Column> columns, Map<String, JsonNode> source) throws IOException {
        this.tables = tables;
        this.columns = List.copyOf(columns);
        this.source = Map.copyOf(source);
        var opened = LuceneIndex.openExisting(index);
        DirectoryReader snapshot = null;
        try {
            snapshot = DirectoryReader.open(opened);
            hash = snapshot.getIndexCommit().getUserData().get(LuceneIndex.CORPUS_HASH);
            if (snapshot.numDocs() != expectedColumns || hash == null || !hashes.contains(hash)) {
                throw new IOException("Index column count or corpus fingerprint differs from the expected corpus.");
            }
            merge = new MergeList(snapshot);
            reader = snapshot;
            directory = opened;
        } catch (IOException | RuntimeException e) {
            try {
                IOUtils.close(snapshot, opened);
            } catch (IOException closing) {
                e.addSuppressed(closing);
            }
            throw e;
        }
    }

    Preview preview(Column.Id id) {
        JsonNode table = source.get(id.table());
        if (table == null) {
            return null;
        }
        var rows = new TreeMap<Integer, Map<Integer, Cell>>();
        var positions = new TreeSet<Integer>();
        int maxRow = table.path("maxDimensions").path("row").asInt(Integer.MAX_VALUE);
        int maxColumn = table.path("maxDimensions").path("column").asInt(Integer.MAX_VALUE);
        for (JsonNode raw : table.path("cells")) {
            JsonNode coordinates = raw.path("Coordinates");
            int row = MentorReader.coordinate(coordinates.path("row"), maxRow);
            int column = MentorReader.coordinate(coordinates.path("column"), maxColumn);
            if (row >= 0 && column >= 0) {
                positions.add(column);
                rows.computeIfAbsent(row, unused -> new HashMap<>()).putIfAbsent(column,
                        new Cell(raw.path("cleanedText").asText(""), raw.path("isHeader").asBoolean()));
            }
        }
        var selected = new TreeSet<Integer>(positions.stream().limit(PREVIEW_COLUMNS - 1).toList());
        selected.add(id.position());
        positions.stream().filter(position -> !selected.contains(position)).findFirst()
                .filter(position -> selected.size() < PREVIEW_COLUMNS).ifPresent(selected::add);
        var cells = rows.values().stream().limit(PREVIEW_ROWS).map(row -> selected.stream()
                .map(column -> row.getOrDefault(column, new Cell("", false))).toList()).toList();
        return new Preview(List.copyOf(selected), cells,
                positions.size() > selected.size() || rows.size() > PREVIEW_ROWS);
    }

    @Override
    public void close() throws IOException {
        IOUtils.close(reader, directory);
    }
}
