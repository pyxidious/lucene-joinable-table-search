package it.uniroma3.id.hw5;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.lucene.index.DirectoryReader;
import org.apache.lucene.index.MultiTerms;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import java.util.TreeMap;

final class Benchmark {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final int WARMUP_ROUNDS = 2;
    private static final int MEASURED_ROUNDS = 5;
    private static final long QUERY_SEED = 5102026L;

    record Query(String id, String group, int k, List<String> values) {}
    private record PreparedQuery(Query definition, Set<String> values) {}
    private record Trial(List<Hit> hits, long nanoseconds, long postings, int candidates) {}

    private Benchmark() {}

    static void generateWorkload(Path index, Path output) throws IOException {
        var pools = List.of(new Pool("rare", 3, 10, 24), new Pool("medium", 30, 100, 48),
                new Pool("frequent", 150, 500, 24));
        var random = new Random(QUERY_SEED);
        try (var directory = LuceneIndex.openExisting(index);
             var reader = DirectoryReader.open(directory)) {
            var field = MultiTerms.getTerms(reader, LuceneIndex.VALUE);
            if (field == null) {
                throw new IOException("L'indice pilota non contiene valori indicizzati.");
            }
            var terms = field.iterator();
            for (var term = terms.next(); term != null; term = terms.next()) {
                int df = terms.docFreq();
                for (Pool pool : pools) {
                    if (df >= pool.minDf && df <= pool.maxDf) {
                        String value = term.utf8ToString();
                        if (value.length() >= 2 && value.length() <= 80
                                && value.codePoints().anyMatch(Character::isLetterOrDigit)) {
                            pool.offer(value, random);
                        }
                        break;
                    }
                }
            }
        }

        var queries = new ArrayList<Query>();
        for (Pool pool : pools) {
            if (pool.items.size() < pool.capacity) {
                throw new IOException("Valori insufficienti per la fascia " + pool.name);
            }
            Collections.shuffle(pool.items, random);
            for (int i = 0; i < 4; i++) {
                queries.add(new Query(pool.name + "-" + (i + 1), pool.name, 10,
                        List.copyOf(pool.items.subList(i * 6, i * 6 + 6))));
            }
        }
        var medium = pools.get(1).items;
        for (int i = 0; i < 2; i++) {
            for (int size : List.of(3, 6, 12)) {
                int start = 24 + i * 12;
                queries.add(new Query("size-" + (i + 1) + "-" + size, "query-size", 10,
                        List.copyOf(medium.subList(start, start + size))));
            }
        }
        var cities = List.of("New York", "Boston", "Washington", "Chicago", "Los Angeles",
                "Rome", "San Francisco");
        queries.add(new Query("cities", "diagnostic", 10, cities));
        queries.add(new Query("placeholders", "diagnostic", 10, List.of("—", "N/A", "0", "–", "-", "New York")));
        for (int k : List.of(1, 5, 20)) {
            queries.add(new Query("k-" + k, "k", k, cities));
        }
        JSON.writerWithDefaultPrettyPrinter().writeValue(output.toFile(), queries);
    }

    static void run(Path index, Path archive, Path workload, Path output, long tableLimit) throws IOException {
        Files.createDirectory(output);
        List<Query> loaded = JSON.readValue(workload.toFile(), new TypeReference<List<Query>>() {});
        var queries = loaded.stream().map(query -> new PreparedQuery(query, Values.distinct(query.values()))).toList();
        if (queries.isEmpty() || queries.stream().anyMatch(query -> query.definition().k() < 1)) {
            throw new IllegalArgumentException("Il benchmark richiede query con k positivo.");
        }

        try (var directory = LuceneIndex.openExisting(index);
             var reader = DirectoryReader.open(directory)) {
            if (reader.hasDeletions()) {
                throw new IOException("Il benchmark richiede un indice immutabile senza documenti cancellati.");
            }
            var profile = new MentorProfile();
            var columns = new ArrayList<Column>(reader.numDocs());
            var stats = new MentorReader().read(archive, tableLimit,
                    column -> columns.add(new Column(column.id(), "", "", column.values())), profile);
            String expectedHash = reader.getIndexCommit().getUserData().get(LuceneIndex.CORPUS_HASH);
            if (!stats.corpusHash().equals(expectedHash) || columns.size() != reader.numDocs()) {
                throw new IOException("Impronta del corpus diversa da quella dell'indice.");
            }
            var summary = profile.result(stats);
            indexStats(directory, reader, summary);
            summary.put("warmup_rounds", WARMUP_ROUNDS);
            summary.put("measured_rounds", MEASURED_ROUNDS);
            summary.put("java", System.getProperty("java.runtime.version"));
            summary.put("os", System.getProperty("os.arch") + " " + System.getProperty("os.name"));
            summary.put("max_heap_bytes", Runtime.getRuntime().maxMemory());
            JSON.writerWithDefaultPrettyPrinter().writeValue(output.resolve("profile.json").toFile(), summary);
            System.out.printf("Corpus verificato: %,d tabelle e %,d colonne.%n", stats.tables(), columns.size());

            var mergeList = new MergeList(reader);
            var order = new ArrayList<>(queries);
            var random = new Random(QUERY_SEED);
            try (var csv = Files.newBufferedWriter(output.resolve("measurements.csv"))) {
                csv.write("tables,columns,group,query,k,distinct_terms,matched_terms,postings,candidates,repeat,first,merge_ns,brute_ns\n");
                var matchedTerms = matchedTerms(reader, queries);
                for (int round = -WARMUP_ROUNDS; round < MEASURED_ROUNDS; round++) {
                    Collections.shuffle(order, random);
                    for (int position = 0; position < order.size(); position++) {
                        var query = order.get(position);
                        boolean mergeFirst = ((position + round) & 1) == 0;
                        Trial merge;
                        Trial brute;
                        if (mergeFirst) {
                            merge = merge(mergeList, query);
                            brute = brute(columns, query);
                        } else {
                            brute = brute(columns, query);
                            merge = merge(mergeList, query);
                        }
                        if (!merge.hits().equals(brute.hits())) {
                            throw new IOException("Top-k divergente per la query " + query.definition().id());
                        }
                        if (round >= 0) {
                            Query q = query.definition();
                            csv.write(String.join(",", Long.toString(stats.tables()), Long.toString(stats.columns()),
                                    q.group(), q.id(), Integer.toString(q.k()), Integer.toString(query.values().size()),
                                    Integer.toString(matchedTerms.get(q.id())), Long.toString(merge.postings()),
                                    Integer.toString(merge.candidates()), Integer.toString(round + 1),
                                    mergeFirst ? "merge" : "brute", Long.toString(merge.nanoseconds()),
                                    Long.toString(brute.nanoseconds())));
                            csv.newLine();
                        }
                    }
                    csv.flush();
                    System.out.printf("Round %s completato.%n", round < 0 ? "warm-up " + (round + WARMUP_ROUNDS + 1)
                            : Integer.toString(round + 1));
                }
            }
        }
    }

    private static Map<String, Integer> matchedTerms(DirectoryReader reader, List<PreparedQuery> queries)
            throws IOException {
        var counts = new LinkedHashMap<String, Integer>();
        for (PreparedQuery query : queries) {
            int matched = 0;
            for (String value : query.values()) {
                if (reader.docFreq(new org.apache.lucene.index.Term(LuceneIndex.VALUE, value)) > 0) {
                    matched++;
                }
            }
            counts.put(query.definition().id(), matched);
        }
        return counts;
    }

    private static void indexStats(org.apache.lucene.store.Directory directory, DirectoryReader reader,
                                   Map<String, Object> output) throws IOException {
        long size = 0;
        for (String file : reader.getIndexCommit().getFileNames()) {
            size += directory.fileLength(file);
        }
        var frequencyHistogram = new TreeMap<Integer, Long>();
        long totalPostings = 0;
        var field = MultiTerms.getTerms(reader, LuceneIndex.VALUE);
        if (field != null) {
            var terms = field.iterator();
            for (var term = terms.next(); term != null; term = terms.next()) {
                int df = terms.docFreq();
                frequencyHistogram.merge(df, 1L, Long::sum);
                totalPostings += df;
            }
        }
        if (!output.get("distinct_value_column_pairs").equals(totalPostings)) {
            throw new IOException("Il numero di posting non coincide con le coppie valore–colonna.");
        }
        output.put("index_bytes", size);
        output.put("index_segments", reader.leaves().size());
        output.put("index_postings", totalPostings);
        output.put("distinct_terms", frequencyHistogram.values().stream().mapToLong(Long::longValue).sum());
        output.put("document_frequency_histogram", frequencyHistogram);
    }

    private static Trial merge(MergeList engine, PreparedQuery query) throws IOException {
        long start = System.nanoTime();
        var result = engine.search(query.values(), query.definition().k(), 0);
        List<Hit> hits = result.hits();
        return new Trial(hits, System.nanoTime() - start, result.postingsVisited(), result.candidates());
    }

    private static Trial brute(List<Column> columns, PreparedQuery query) {
        long start = System.nanoTime();
        var baseline = new BruteForce(query.values());
        for (Column column : columns) {
            baseline.accept(column);
        }
        List<Hit> hits = baseline.topK(query.definition().k());
        return new Trial(hits, System.nanoTime() - start, 0, 0);
    }

    private static final class Pool {
        private final String name;
        private final int minDf;
        private final int maxDf;
        private final int capacity;
        private final List<String> items = new ArrayList<>();
        private long eligible;

        private Pool(String name, int minDf, int maxDf, int capacity) {
            this.name = name;
            this.minDf = minDf;
            this.maxDf = maxDf;
            this.capacity = capacity;
        }

        private void offer(String value, Random random) {
            eligible++;
            if (items.size() < capacity) {
                items.add(value);
                return;
            }
            long position = random.nextLong(eligible);
            if (position < capacity) {
                items.set((int) position, value);
            }
        }
    }
}
