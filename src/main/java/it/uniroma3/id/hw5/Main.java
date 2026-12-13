package it.uniroma3.id.hw5;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.lucene.index.DirectoryReader;

import java.io.IOException;
import java.nio.file.Path;
import java.util.Locale;

public final class Main {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String USAGE = """
            Homework 5 – Joinable Table Search
              index   <tables.ndjson|tables.tar.gz> <indice> [max-tabelle]
              search  <indice> <query.json> <k>
              search-json <indice> <query.json> <k>
              compare <indice> <tables.ndjson|tables.tar.gz> <query.json> <k> [max-tabelle]
              workload <indice-pilota> <query-benchmark.json>
              benchmark <indice> <tables.ndjson|tables.tar.gz> <query-benchmark.json> <output> [max-tabelle]
              web [port] [full-index] [--open]
            """;

    private Main() {}

    public static void main(String[] args) {
        try {
            int status = run(args);
            if (status != 0) {
                System.exit(status);
            }
        } catch (IOException | IllegalArgumentException e) {
            System.err.println("Errore: " + e.getMessage());
            System.exit(2);
        }
    }

    private static int run(String[] args) throws IOException {
        if (args.length == 0 || args[0].equals("--help")) {
            System.out.print(USAGE);
            return 0;
        }
        return switch (args[0]) {
            case "index" -> build(args);
            case "search" -> search(args, false);
            case "search-json" -> search(args, true);
            case "compare" -> compare(args);
            case "workload" -> workload(args);
            case "benchmark" -> benchmark(args);
            case "web" -> WebServer.run(args);
            default -> throw new IllegalArgumentException("Comando sconosciuto. Usare --help.");
        };
    }

    private static int build(String[] args) throws IOException {
        requireArgCount(args, 3, 4);
        long limit = args.length == 4 ? Long.parseLong(args[3]) : Long.MAX_VALUE;
        long started = System.nanoTime();
        var stats = LuceneIndex.build(Path.of(args[1]), Path.of(args[2]), limit);
        double seconds = (System.nanoTime() - started) / 1e9;
        System.out.printf(Locale.ROOT,
                "Tabelle lette: %d | Colonne indicizzate: %d | Durata build: %.3f s%n",
                stats.tables(), stats.columns(), seconds);
        System.out.printf("Coordinate scartate: %d | Coordinate duplicate: %d | Valori troppo lunghi: %d%n",
                stats.invalidCoordinates(), stats.duplicateCoordinates(), stats.oversizedValues());
        return 0;
    }

    private static int search(String[] args, boolean machineReadable) throws IOException {
        requireArgCount(args, 4, 4);
        var query = MentorReader.readQuery(Path.of(args[2]));
        int k = Integer.parseInt(args[3]);
        try (var directory = LuceneIndex.openExisting(Path.of(args[1]));
             var reader = DirectoryReader.open(directory)) {
            var result = new MergeList(reader).search(query, k, 5);
            if (machineReadable) {
                writeRanking(reader, query.size(), result);
                return 0;
            }
            System.out.printf("Valori distinti query: %d | Posting visitate: %d | Colonne candidate: %d%n",
                    query.size(), result.postingsVisited(), result.candidates());
            int rank = 0;
            for (var match : result.matches()) {
                var hit = match.hit();
                System.out.printf("%2d. overlap=%d colonna=%s[%d] pagina=%s intestazione=%s valori=%s%n",
                        ++rank, hit.overlap(), hit.id().table(), hit.id().position(),
                        JSON.writeValueAsString(match.page()), JSON.writeValueAsString(match.header()),
                        JSON.writeValueAsString(match.commonValues()));
            }
        }
        return 0;
    }

    private static void writeRanking(DirectoryReader reader, int distinctTerms, MergeList.Result result)
            throws IOException {
        var response = JSON.createObjectNode();
        response.put("index_documents", reader.numDocs());
        response.put("corpus_sha256", reader.getIndexCommit().getUserData().get(LuceneIndex.CORPUS_HASH));
        response.put("distinct_terms", distinctTerms);
        response.put("postings", result.postingsVisited());
        response.put("candidates", result.candidates());
        var hits = response.putArray("hits");
        int rank = 0;
        for (var match : result.matches()) {
            var hit = match.hit();
            var row = hits.addObject();
            row.put("rank", ++rank);
            row.put("overlap", hit.overlap());
            row.put("table_id", hit.id().table());
            row.put("column", hit.id().position());
            row.put("page", match.page());
            row.put("engine_header", match.header());
            var witnesses = row.putArray("witnesses");
            match.commonValues().forEach(witnesses::add);
        }
        // Write encoded bytes directly. Console encoding is independent of file.encoding.
        System.out.write(JSON.writeValueAsBytes(response));
        System.out.write('\n');
        if (System.out.checkError()) {
            throw new IOException("Impossibile scrivere il ranking JSON.");
        }
    }

    private static int compare(String[] args) throws IOException {
        requireArgCount(args, 5, 6);
        long limit = args.length == 6 ? Long.parseLong(args[5]) : Long.MAX_VALUE;
        var query = MentorReader.readQuery(Path.of(args[3]));
        int k = Integer.parseInt(args[4]);

        MergeList.Result indexed;
        String indexHash;
        try (var directory = LuceneIndex.openExisting(Path.of(args[1]));
             var reader = DirectoryReader.open(directory)) {
            indexHash = reader.getIndexCommit().getUserData().get(LuceneIndex.CORPUS_HASH);
            indexed = new MergeList(reader).search(query, k, 0);
        }
        var brute = new BruteForce(query);
        var stats = new MentorReader().read(Path.of(args[2]), limit, brute::accept);
        if (!stats.corpusHash().equals(indexHash)) {
            System.err.println("Il corpus della sorgente non coincide con quello dell’indice. Verificare anche il limite.");
            return 1;
        }
        var baseline = brute.topK(k);
        if (!indexed.hits().equals(baseline)) {
            System.err.println("MergeList:   " + indexed.hits());
            System.err.println("Brute force: " + baseline);
            return 1;
        }
        System.out.printf("Top-%d identico al brute force (%d risultati su %d colonne).%n",
                k, baseline.size(), stats.columns());
        return 0;
    }

    private static int workload(String[] args) throws IOException {
        requireArgCount(args, 3, 3);
        Benchmark.generateWorkload(Path.of(args[1]), Path.of(args[2]));
        return 0;
    }

    private static int benchmark(String[] args) throws IOException {
        requireArgCount(args, 5, 6);
        long limit = args.length == 6 ? Long.parseLong(args[5]) : Long.MAX_VALUE;
        Benchmark.run(Path.of(args[1]), Path.of(args[2]), Path.of(args[3]), Path.of(args[4]), limit);
        return 0;
    }

    private static void requireArgCount(String[] args, int minimum, int maximum) {
        if (args.length < minimum || args.length > maximum) {
            throw new IllegalArgumentException("Numero di argomenti errato. Usare --help.");
        }
    }
}
