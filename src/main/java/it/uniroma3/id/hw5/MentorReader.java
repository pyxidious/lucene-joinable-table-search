package it.uniroma3.id.hw5;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Set;
import java.util.TreeMap;
import java.util.zip.GZIPInputStream;

final class MentorReader {
    private static final ObjectMapper JSON = new ObjectMapper()
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);

    @FunctionalInterface
    interface ColumnSink {
        void accept(Column column) throws IOException;
    }

    record Stats(long tables, long columns, long invalidCoordinates,
                 long duplicateCoordinates, long oversizedValues, String corpusHash) {}

    private record Label(int row, int column, String value) {}

    // The UTF-8 NDJSON form is also useful for exact fixtures and controlled corpus subsets.
    Stats read(Path source, long tableLimit, ColumnSink sink) throws IOException {
        return read(source, tableLimit, sink, null);
    }

    Stats read(Path source, long tableLimit, ColumnSink sink, MentorProfile profile) throws IOException {
        if (tableLimit < 1) {
            throw new IllegalArgumentException("Il limite deve essere almeno 1.");
        }
        var counts = new Counters();
        var tableIds = new HashSet<String>();
        var corpus = new CorpusHash();
        try (var records = new BufferedReader(new InputStreamReader(open(source), StandardCharsets.UTF_8),
                128 * 1024)) {
            String line;
            long lineNumber = 0;
            while (counts.tables < tableLimit && (line = records.readLine()) != null) {
                lineNumber++;
                if (line.isBlank()) {
                    continue;
                }
                try {
                    readTable(JSON.readTree(line), tableIds, counts, profile, column -> {
                        corpus.add(column);
                        sink.accept(column);
                    });
                } catch (IllegalArgumentException e) {
                    throw new IOException("Riga NDJSON " + lineNumber + ": " + e.getMessage(), e);
                } catch (com.fasterxml.jackson.core.JsonProcessingException e) {
                    throw new IOException("JSON non valido alla riga " + lineNumber, e);
                }
                counts.tables++;
            }
        }
        return new Stats(counts.tables, counts.columns, counts.invalidCoordinates,
                counts.duplicateCoordinates, counts.oversizedValues, corpus.finish());
    }

    static Set<String> readQuery(Path query) throws IOException {
        JsonNode node = JSON.readTree(Files.readString(query, StandardCharsets.UTF_8));
        if (node == null || !node.isArray()) {
            throw new IllegalArgumentException("La query deve essere un array JSON di stringhe.");
        }
        var values = new ArrayList<String>();
        for (JsonNode value : node) {
            if (!value.isNull() && !value.isTextual()) {
                throw new IllegalArgumentException("Sono ammessi solo stringhe e null nell'array della query.");
            }
            values.add(value.textValue());
        }
        return Values.distinct(values);
    }

    private static InputStream open(Path source) throws IOException {
        InputStream input = Files.newInputStream(source);
        if (!source.getFileName().toString().endsWith(".tar.gz")) {
            return input;
        }
        TarArchiveInputStream archive = null;
        try {
            archive = new TarArchiveInputStream(new GZIPInputStream(input, 128 * 1024));
            for (var entry = archive.getNextEntry(); entry != null; entry = archive.getNextEntry()) {
                if (entry.isFile() && Path.of(entry.getName()).getFileName().toString().equals("tables.json")) {
                    return archive;
                }
            }
            throw new IOException("L'archivio non contiene tables.json.");
        } catch (IOException | RuntimeException e) {
            try {
                if (archive == null) {
                    input.close();
                } else {
                    archive.close();
                }
            } catch (IOException closing) {
                e.addSuppressed(closing);
            }
            throw e;
        }
    }

    private static void readTable(JsonNode table, Set<String> tableIds, Counters counts,
                                  MentorProfile profile, ColumnSink sink) throws IOException {
        String tableId = table.path("_id").path("$oid").asText("");
        JsonNode rawCells = table.path("cells");
        if (tableId.isEmpty() || !rawCells.isArray()) {
            throw new IllegalArgumentException("Sono richiesti _id.$oid e l'array cells.");
        }
        if (!tableIds.add(tableId)) {
            throw new IllegalArgumentException("ID tabella duplicato: " + tableId);
        }

        var values = new TreeMap<Integer, Set<String>>();
        var dataRows = new HashSet<Integer>();
        var headers = new ArrayList<Label>();
        var usedCoordinates = new HashSet<Long>();
        JsonNode dimensions = table.path("maxDimensions");
        int maxRow = dimensions.path("row").asInt(Integer.MAX_VALUE);
        int maxColumn = dimensions.path("column").asInt(Integer.MAX_VALUE);
        int dataWidth = 0;
        int rowsObserved = 0;
        int columnsObserved = 0;
        for (JsonNode rawCell : rawCells) {
            JsonNode coordinates = rawCell.path("Coordinates");
            int row = coordinate(coordinates.path("row"), maxRow);
            int column = coordinate(coordinates.path("column"), maxColumn);
            if (row < 0 || column < 0) {
                counts.invalidCoordinates++;
                continue;
            }
            long position = ((long) row << 32) | column;
            if (!usedCoordinates.add(position)) {
                counts.duplicateCoordinates++;
                continue;
            }

            JsonNode text = rawCell.path("cleanedText");
            boolean header = rawCell.path("isHeader").asBoolean(false);
            rowsObserved = Math.max(rowsObserved, row + 1);
            columnsObserved = Math.max(columnsObserved, column + 1);
            if (!header) {
                dataRows.add(row);
                dataWidth = Math.max(dataWidth, column + 1);
            }
            if (!text.isTextual()) {
                if (profile != null && !header) {
                    profile.nonText(text);
                }
                continue;
            }
            String value = Values.normalize(text.textValue());
            if (value.isEmpty()) {
                if (profile != null && !header) {
                    profile.blank();
                }
                continue;
            }
            if (header) {
                headers.add(new Label(row, column, value));
            } else if (Values.fitsInTerm(value)) {
                values.computeIfAbsent(column, unused -> new HashSet<>()).add(value);
            } else {
                counts.oversizedValues++;
            }
        }

        if (profile != null) {
            int height = maxRow == Integer.MAX_VALUE ? rowsObserved : Math.max(0, maxRow + 1);
            int width = maxColumn == Integer.MAX_VALUE ? columnsObserved : Math.max(0, maxColumn + 1);
            profile.table(height, width, dataRows, dataWidth, usedCoordinates, values);
        }

        var headerByColumn = new HashMap<Integer, TreeMap<Integer, String>>();
        for (Label header : headers) {
            if (values.containsKey(header.column()) && !dataRows.contains(header.row())) {
                headerByColumn.computeIfAbsent(header.column(), unused -> new TreeMap<>())
                        .put(header.row(), header.value());
            }
        }
        String page = table.path("referenceContext").asText("");
        for (var entry : values.entrySet()) {
            int column = entry.getKey();
            var labels = headerByColumn.get(column);
            String header = labels == null ? "" : String.join(" / ", labels.values().stream().distinct().toList());
            sink.accept(new Column(new Column.Id(tableId, column), page, header, entry.getValue()));
            counts.columns++;
        }
    }

    private static int coordinate(JsonNode value, int maximum) {
        if (!value.isIntegralNumber() || !value.canConvertToInt()) {
            return -1;
        }
        int index = value.intValue();
        return index >= 0 && index < Integer.MAX_VALUE && index <= maximum ? index : -1;
    }

    private static final class Counters {
        private long tables;
        private long columns;
        private long invalidCoordinates;
        private long duplicateCoordinates;
        private long oversizedValues;
    }
}
