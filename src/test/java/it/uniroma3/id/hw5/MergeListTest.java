package it.uniroma3.id.hw5;

import org.apache.lucene.index.DirectoryReader;
import org.apache.lucene.index.IndexWriter;
import org.apache.lucene.index.IndexWriterConfig;
import org.apache.lucene.index.NoMergePolicy;
import org.apache.lucene.store.FSDirectory;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class MergeListTest {
    private static final Path TABLES = Path.of("data/synthetic/tables.ndjson");
    private static final Path QUERY = Path.of("data/synthetic/query.json");

    @TempDir
    Path temp;
    private Path syntheticIndex;
    private MentorReader.Stats syntheticStats;

    @BeforeEach
    void buildSyntheticIndex() throws IOException {
        syntheticIndex = temp.resolve("synthetic");
        syntheticStats = LuceneIndex.build(TABLES, syntheticIndex, Long.MAX_VALUE);
    }

    @Test
    void matchesHandComputedScoresAndExposesEvidence() throws IOException {
        Set<String> query = MentorReader.readQuery(QUERY);
        var result = search(syntheticIndex, query, 10, 5);
        assertEquals(4, syntheticStats.tables());
        assertEquals(7, syntheticStats.columns());
        assertEquals(Set.of("Roma", "New York", "Milano", "Vienna"), query);
        assertEquals(List.of(hit("t01-cities", 0, 3), hit("t02-airports", 0, 2), hit("t03-places", 0, 2)),
                result.hits());
        assertEquals(7, result.postingsVisited());
        assertEquals(3, result.candidates());
        assertEquals("City", result.matches().get(0).header());
        assertEquals("Città e Paesi", result.matches().get(0).page());
        assertEquals(List.of("Milano", "New York", "Roma"), result.matches().get(0).commonValues());
    }

    @Test
    void cutsTheTopKAtTheTieWithoutReducingPostingScans() throws IOException {
        Set<String> query = MentorReader.readQuery(QUERY);
        var topTwo = search(syntheticIndex, query, 2, 0);
        var topTen = search(syntheticIndex, query, 10, 0);
        assertEquals(topTen.hits().subList(0, 2), topTwo.hits());
        assertEquals(List.of(hit("t01-cities", 0, 3), hit("t02-airports", 0, 2)), topTwo.hits());
        assertEquals(topTen.postingsVisited(), topTwo.postingsVisited());
        assertEquals(topTen.candidates(), topTwo.candidates());
    }

    @Test
    void handlesEmptyQueriesAbsentValuesAndZeroK() throws IOException {
        assertTrue(search(syntheticIndex, Set.of(), 3, 5).hits().isEmpty());
        assertTrue(search(syntheticIndex, Set.of("Vienna"), 3, 5).hits().isEmpty());
        var zero = search(syntheticIndex, Set.of("Roma"), 0, 5);
        assertTrue(zero.hits().isEmpty());
        assertEquals(0, zero.postingsVisited());
        assertThrows(IllegalArgumentException.class, () -> search(syntheticIndex, Set.of("Roma"), -1, 0));
    }

    @Test
    void preservesAtomicTermsCaseAndLeadingZeros() throws IOException {
        assertEquals(List.of(hit("t04-terms", 0, 1)), search(syntheticIndex, Set.of("New"), 10, 0).hits());
        assertEquals(List.of(hit("t04-terms", 0, 1)), search(syntheticIndex, Set.of("roma"), 10, 0).hits());
        assertEquals(List.of(hit("t03-places", 1, 1)), search(syntheticIndex, Set.of("001"), 10, 0).hits());
        assertTrue(search(syntheticIndex, Set.of("1", "HeaderTag", "Country"), 10, 0).hits().isEmpty());
    }

    @Test
    void normalizesUnicodeAndOmitsNullsBlanksAndOverlongTerms() throws IOException {
        var query = Values.distinct(Arrays.asList(null, "\u00A0 ", "Cafe\u0301", "\u00A0Café\u00A0",
                "a".repeat(32_767)));
        assertEquals(Set.of("Café"), query);
        assertEquals(List.of(hit("t04-terms", 0, 1)), search(syntheticIndex, query, 10, 0).hits());
        assertEquals(Set.of("\uFFFD"), Values.distinct(List.of("\uD800", "\uFFFD")));
    }

    @Test
    void comparesWithDirectIntersectionsAcrossSeededQueries() throws IOException {
        var columns = new ArrayList<Column>();
        new MentorReader().read(TABLES, Long.MAX_VALUE, columns::add);
        var pool = List.of("Roma", "Milano", "Boston", "Vienna", "New", "New York", "003", "Italia", "Café");
        var random = new Random(5);
        try (var directory = FSDirectory.open(syntheticIndex);
             var reader = DirectoryReader.open(directory)) {
            var engine = new MergeList(reader);
            for (int i = 0; i < 40; i++) {
                Set<String> query = Values.distinct(pool.stream().filter(value -> random.nextBoolean()).toList());
                var oracle = new BruteForce(query);
                columns.forEach(oracle::accept);
                int k = random.nextInt(10);
                assertEquals(oracle.topK(k), engine.search(query, k, 0).hits());
            }
        }
    }

    @Test
    void matchesAcrossSegmentsWithOverlappingLocalDocIds() throws IOException {
        Path index = temp.resolve("multi");
        try (var directory = FSDirectory.open(index)) {
            var config = new IndexWriterConfig().setMergePolicy(NoMergePolicy.INSTANCE);
            try (var writer = new IndexWriter(directory, config)) {
                writer.addDocument(LuceneIndex.document(column("t-z", 0, "Roma")));
                writer.addDocument(LuceneIndex.document(column("t-a", 10, "Roma")));
                writer.commit();
                writer.addDocument(LuceneIndex.document(column("t-a", 2, "Roma")));
                writer.addDocument(LuceneIndex.document(column("t-b", 0, "Roma", "Milano")));
                writer.commit();
            }
            try (var reader = DirectoryReader.open(directory)) {
                assertEquals(2, reader.leaves().size());
                var result = new MergeList(reader).search(Set.of("Roma", "Milano"), 3, 1);
                assertEquals(List.of(hit("t-b", 0, 2), hit("t-a", 2, 1), hit("t-a", 10, 1)),
                        result.hits());
                assertEquals(5, result.postingsVisited());
                assertEquals(4, result.candidates());
                assertEquals(List.of("Milano"), result.matches().get(0).commonValues());
            }
        }
    }

    @Test
    void indexesAnEmptyCorpus() throws IOException {
        Path source = Files.createFile(temp.resolve("empty.ndjson"));
        Path index = temp.resolve("empty-index");
        assertEquals(0, LuceneIndex.build(source, index, 10).columns());
        assertTrue(search(index, Set.of("Roma"), 10, 0).hits().isEmpty());
    }

    @Test
    void rejectsWorkloadGenerationWhenTheIndexHasNoTerms() throws IOException {
        Path source = Files.createFile(temp.resolve("empty-workload.ndjson"));
        Path index = temp.resolve("empty-workload-index");
        LuceneIndex.build(source, index, 10);
        Path output = temp.resolve("workload.json");
        IOException error = assertThrows(IOException.class, () -> Benchmark.generateWorkload(index, output));
        assertTrue(error.getMessage().contains("non contiene valori indicizzati"));
        assertFalse(Files.exists(output));
    }

    @Test
    void keepsIndexUntouchedWhenTargetAlreadyExists() throws IOException {
        assertThrows(IOException.class, () -> LuceneIndex.build(TABLES, syntheticIndex, 1));
        assertEquals(3, search(syntheticIndex, MentorReader.readQuery(QUERY), 10, 0).hits().size());
    }

    @Test
    void rollsBackAnIndexWhenARecordFailsAndCanRetry() throws IOException {
        Path broken = temp.resolve("broken.ndjson");
        Files.writeString(broken, Files.readAllLines(TABLES).get(0) + "\n{invalid json\n");
        Path index = temp.resolve("retry-index");
        assertThrows(IOException.class, () -> LuceneIndex.build(broken, index, 5));
        assertFalse(Files.exists(index));
        assertEquals(7, LuceneIndex.build(TABLES, index, 10).columns());
    }

    @Test
    void fingerprintsColumnContentAndHonorsCorpusLimit() throws IOException {
        var parser = new MentorReader();
        var prefix = parser.read(TABLES, 1, column -> {});
        assertEquals(1, prefix.tables());
        assertEquals(2, prefix.columns());
        assertNotEquals(syntheticStats.corpusHash(), prefix.corpusHash());
        Path modified = temp.resolve("modified.ndjson");
        Files.writeString(modified, Files.readString(TABLES).replace("Boston", "Chicago"));
        var changed = parser.read(modified, Long.MAX_VALUE, column -> {});
        assertEquals(syntheticStats.columns(), changed.columns());
        assertNotEquals(syntheticStats.corpusHash(), changed.corpusHash());
        try (var directory = FSDirectory.open(syntheticIndex);
             var reader = DirectoryReader.open(directory)) {
            assertEquals(syntheticStats.corpusHash(),
                    reader.getIndexCommit().getUserData().get(LuceneIndex.CORPUS_HASH));
        }
    }

    @Test
    void profilesMissingPositionsInTheDataGridRatherThanTheDeclaredHeaderWidth() throws IOException {
        Path file = temp.resolve("wide-header.ndjson");
        Files.writeString(file, """
                {"_id":{"$oid":"wide"},"maxDimensions":{"row":2,"column":100},"cells":[
                {"Coordinates":{"row":0,"column":100},"isHeader":true,"cleanedText":"Header"},
                {"Coordinates":{"row":1,"column":0},"isHeader":false,"cleanedText":"Roma"},
                {"Coordinates":{"row":2,"column":2},"isHeader":false,"cleanedText":" "}]}
                """.replace("\n", ""));
        var profile = new MentorProfile();
        var stats = new MentorReader().read(file, Long.MAX_VALUE, column -> {}, profile);
        var result = profile.result(stats);
        assertEquals(Map.of(101, 1L), result.get("declared_columns_histogram"));
        assertEquals(Map.of(3, 1L), result.get("data_width_histogram"));
        assertEquals(Map.of(0, 100L, 1, 1L), result.get("distinct_values_per_declared_column_histogram"));
        assertEquals(2L, result.get("present_positions_in_data_grid"));
        assertEquals(4L, result.get("missing_positions_in_data_grid"));
        assertEquals(1L, result.get("blank_cleanedText_in_nonheader_cells"));
    }

    private static MergeList.Result search(Path index, Set<String> query, int k, int witnesses) throws IOException {
        try (var directory = FSDirectory.open(index);
             var reader = DirectoryReader.open(directory)) {
            return new MergeList(reader).search(query, k, witnesses);
        }
    }

    private static Column column(String table, int position, String... values) {
        return new Column(new Column.Id(table, position), table, "", Set.of(values));
    }

    private static Hit hit(String table, int position, int overlap) {
        return new Hit(new Column.Id(table, position), overlap);
    }
}
