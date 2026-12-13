package it.uniroma3.id.hw5;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import org.apache.lucene.util.IOUtils;

import java.awt.Desktop;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

final class WebServer implements AutoCloseable {
    private static final ObjectMapper JSON = new ObjectMapper()
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    private static final int MAX_REQUEST_BYTES = 131_072;
    private static final int MAX_VALUES = 256;
    private static final int WITNESS_LIMIT = 12;
    private static final String FULL_HELP = "Place a verified full Mentor index in indices/mentor-full, "
            + "or pass its path as the third argument to the web command. Restart the server to open it. "
            + "See the README for the separate index command.";
    private static final Column.Id MUSEUM_CITY = new Column.Id("5a708d01c868a712fd72ce6e", 3);
    private static final Map<String, String> STATIC = Map.of(
            "/", "index.html", "/app.js", "app.js", "/history.js", "history.js", "/style.css", "style.css");
    private static final Map<String, String> HISTORY = Map.of(
            "efficiency", "results/figures/summary.json",
            "profile", "results/results-full/profile.json",
            "query-medians", "results/figures/query_medians.csv",
            "value", "outputs/value-based/summary.json",
            "semantic", "outputs/semantic-full-final/metrics.json",
            "agreement", "outputs/semantic-full-final/agreement.json");
    private static final List<Preset> PRESETS = List.of(
            new Preset("correctness", "Synthetic correctness", "synthetic", "data/synthetic/query.json", 3),
            new Preset("years", "Unemployment years", "extract", "demo/anni.json", 5),
            new Preset("cities-literal", "Cities with state abbreviations", "extract", "demo/citta-letterali.json", 5),
            new Preset("cities-equivalent", "Equivalent city names", "extract", "demo/citta-equivalenti.json", 5),
            new Preset("mentor-cities", "Mentor cities", "full", "data/queries/mentor-cities.json", 5),
            new Preset("mentor-frequent", "Frequent Mentor values", "full", "data/queries/mentor-frequent.json", 5));

    record Preset(String id, String label, String corpus, String file, int k) {}
    record Mode(String id, String label, Path path, WebCorpus corpus, String error) {
        Map<String, Object> status() {
            var status = new LinkedHashMap<String, Object>();
            status.put("id", id);
            status.put("label", label);
            status.put("ready", corpus != null);
            status.put("indexPath", path.toString());
            status.put("bruteForce", corpus != null && !id.equals("full"));
            if (corpus == null) {
                status.put("message", error);
            } else {
                status.put("tables", corpus.tables);
                status.put("columns", corpus.reader.numDocs());
                status.put("segments", corpus.reader.leaves().size());
                status.put("fingerprint", corpus.hash);
            }
            return status;
        }
    }

    record Search(String corpus, List<String> values, int k, boolean trace, boolean compare) {}
    record Row(int rank, String tableId, int column, String table, String header, int overlap,
               double containment, List<String> witnesses, boolean witnessesTruncated,
               WebCorpus.Preview preview) {}
    record Comparison(boolean identities, boolean scores, boolean order, boolean exact,
                      double millis, List<Hit> hits) {}
    record Response(String corpus, List<String> input, List<String> normalized, int k,
                    long postings, int candidates, int returned, int expected, boolean complete,
                    double retrievalMillis, boolean traced, double serverMillis,
                    List<Row> results, Comparison comparison, WebTrace.Report trace) {}

    private final Path root;
    private final Path temporary;
    private final Map<String, Mode> modes = new LinkedHashMap<>();
    private final HttpServer server;
    private final ExecutorService executor;

    static int run(String[] args) throws IOException {
        var positional = new ArrayList<String>();
        boolean open = false;
        for (int i = 1; i < args.length; i++) {
            if (args[i].equals("--open")) {
                open = true;
            } else {
                positional.add(args[i]);
            }
        }
        if (positional.size() > 2) {
            throw new IllegalArgumentException("Usage: web [port] [full-index] [--open]");
        }
        int port = positional.isEmpty() ? 8080 : Integer.parseInt(positional.get(0));
        Path index = Path.of(positional.size() < 2 ? "indices/mentor-full" : positional.get(1));
        var app = new WebServer(Path.of("."), port, index);
        var stopped = new CountDownLatch(1);
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            try {
                app.close();
            } catch (IOException e) {
                System.err.println("Web demo cleanup: " + e.getMessage());
            } finally {
                stopped.countDown();
            }
        }, "web-demo-cleanup"));
        System.out.println("Joinable Table Search is ready at " + app.uri());
        if (open) {
            try {
                if (!Desktop.isDesktopSupported() || !Desktop.getDesktop().isSupported(Desktop.Action.BROWSE)) {
                    throw new UnsupportedOperationException("No desktop browser handler");
                }
                Desktop.getDesktop().browse(app.uri());
            } catch (IOException | RuntimeException e) {
                System.out.println("Open " + app.uri() + " in your browser.");
            }
        }
        try {
            stopped.await();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            app.close();
        }
        return 0;
    }

    WebServer(Path root, int port, Path fullIndex) throws IOException {
        this.root = root.toAbsolutePath().normalize();
        if (port < 0 || port > 65_535 || !Files.isRegularFile(this.root.resolve("pom.xml"))) {
            throw new IllegalArgumentException("Run the web demo from the repository root with a port from 0 to 65535.");
        }
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", port), 16);
        executor = Executors.newFixedThreadPool(2);
        try {
            temporary = Files.createTempDirectory("mergelist-web-");
        } catch (IOException e) {
            server.stop(0);
            executor.shutdownNow();
            throw e;
        }
        addSmall("synthetic", "Synthetic", "data/synthetic/tables.ndjson");
        addSmall("extract", "Mentor Extract", "demo/mentor-estratto.ndjson");
        Path full = this.root.resolve(fullIndex).normalize();
        try {
            var profile = readJson("results/results-full/profile.json");
            var manifest = readJson("outputs/semantic-full-final/manifest.json");
            modes.put("full", new Mode("full", "Full Mentor", full, WebCorpus.full(full, profile, manifest), null));
        } catch (IOException | RuntimeException e) {
            modes.put("full", new Mode("full", "Full Mentor", full, null, e.getMessage() + " " + FULL_HELP));
        }
        server.setExecutor(executor);
        server.createContext("/", this::handle);
        server.start();
    }

    URI uri() {
        return URI.create("http://127.0.0.1:" + server.getAddress().getPort() + "/");
    }

    private void addSmall(String id, String label, String file) {
        Path index = temporary.resolve(id);
        try {
            modes.put(id, new Mode(id, label, index, WebCorpus.small(root.resolve(file), index), null));
        } catch (IOException | RuntimeException e) {
            modes.put(id, new Mode(id, label, index, null, e.getMessage()));
        }
    }

    private void handle(HttpExchange exchange) throws IOException {
        long start = System.nanoTime();
        try (exchange) {
            try {
                String host = exchange.getRequestHeaders().getFirst("Host");
                if (host == null || !host.matches("(?i)(localhost|127\\.0\\.0\\.1)(:[0-9]+)?")) {
                    throw new Problem(403, "Use the localhost address printed by the server.");
                }
                String path = exchange.getRequestURI().getPath();
                if (path.equals("/api/search") || path.startsWith("/api/guided/")) {
                    method(exchange, "POST");
                    if (path.equals("/api/search")) {
                        json(exchange, 200, search(parseSearch(exchange), start));
                    } else {
                        json(exchange, 200, guided(path.substring("/api/guided/".length()), start));
                    }
                    return;
                }
                method(exchange, "GET");
                if (path.equals("/api/corpora")) {
                    json(exchange, 200, modes.values().stream().map(Mode::status).toList());
                } else if (path.equals("/api/presets")) {
                    var presets = new ArrayList<>();
                    for (Preset preset : PRESETS) {
                        presets.add(Map.of("id", preset.id(), "label", preset.label(), "corpus", preset.corpus(),
                                "k", preset.k(), "values", readJson(preset.file())));
                    }
                    json(exchange, 200, presets);
                } else if (path.startsWith("/api/history/")) {
                    history(exchange, path.substring("/api/history/".length()));
                } else if (STATIC.containsKey(path)) {
                    String file = STATIC.get(path);
                    try (var stream = WebServer.class.getResourceAsStream("/web/" + file)) {
                        if (stream == null) {
                            throw new Problem(404, "Application asset missing.");
                        }
                        send(exchange, 200, contentType(file), stream.readAllBytes());
                    }
                } else {
                    throw new Problem(404, "Page or API route not found.");
                }
            } catch (Problem e) {
                json(exchange, e.status, Map.of("error", e.getMessage()));
            } catch (IOException | RuntimeException e) {
                System.err.println("Web demo request: " + e);
                if (exchange.getResponseCode() == -1) {
                    json(exchange, 500, Map.of("error", "The local server could not complete this request."));
                }
            }
        }
    }

    private static void method(HttpExchange exchange, String expected) {
        if (!exchange.getRequestMethod().equals(expected)) {
            exchange.getResponseHeaders().set("Allow", expected);
            throw new Problem(405, "Use " + expected + " for this route.");
        }
    }

    private JsonNode readJson(String path) throws IOException {
        return JSON.readTree(Files.readAllBytes(root.resolve(path)));
    }

    private void history(HttpExchange exchange, String key) throws IOException {
        String file = HISTORY.get(key);
        if (file == null || !Files.isRegularFile(root.resolve(file))) {
            throw new Problem(404, "This historical artifact is unavailable.");
        }
        send(exchange, 200, contentType(file), Files.readAllBytes(root.resolve(file)));
    }

    private static Search parseSearch(HttpExchange exchange) throws IOException {
        String type = exchange.getRequestHeaders().getFirst("Content-Type");
        if (type == null || !type.split(";", 2)[0].strip().equalsIgnoreCase("application/json")) {
            throw new Problem(415, "Send the search request as application/json.");
        }
        byte[] body = exchange.getRequestBody().readNBytes(MAX_REQUEST_BYTES + 1);
        if (body.length > MAX_REQUEST_BYTES) {
            throw new Problem(413, "Query payload exceeds 128 KiB.");
        }
        JsonNode node;
        try {
            node = JSON.readTree(body);
        } catch (com.fasterxml.jackson.core.JsonProcessingException e) {
            throw new Problem(400, "The request is not valid JSON.");
        }
        if (node == null || !node.isObject() || !node.path("corpus").isTextual()) {
            throw new Problem(400, "Select a corpus and supply an array of query values.");
        }
        JsonNode k = node.path("k");
        if (!k.isIntegralNumber() || !k.canConvertToInt() || k.intValue() < 1 || k.intValue() > 100) {
            throw new Problem(400, "Top k must be an integer from 1 to 100.");
        }
        return new Search(node.path("corpus").textValue(), values(node.path("values")), k.intValue(),
                flag(node, "trace"), flag(node, "compare"));
    }

    private static List<String> values(JsonNode array) {
        if (!array.isArray() || array.size() > MAX_VALUES) {
            throw new Problem(400, "Provide an array of up to 256 values.");
        }
        var values = new ArrayList<String>();
        for (JsonNode value : array) {
            if (!value.isTextual() && !value.isNull()) {
                throw new Problem(400, "Query values must be strings or null.");
            }
            values.add(value.textValue());
        }
        return values;
    }

    private static boolean flag(JsonNode node, String name) {
        if (node.has(name) && !node.get(name).isBoolean()) {
            throw new Problem(400, name + " must be a boolean.");
        }
        return node.path(name).asBoolean(false);
    }

    private WebCorpus corpus(String id) {
        Mode mode = modes.get(id);
        if (mode == null) {
            throw new Problem(400, "Unknown corpus.");
        }
        if (mode.corpus() == null) {
            throw new Problem(503, mode.error());
        }
        return mode.corpus();
    }

    private Response search(Search request, long start) throws IOException {
        WebCorpus corpus = corpus(request.corpus());
        if (request.compare() && request.corpus().equals("full")) {
            throw new Problem(400, "Live brute force is available for Synthetic and Mentor Extract.");
        }
        Set<String> normalized = Values.distinct(request.values());
        var trace = request.trace() ? new WebTrace() : null;
        long retrievalStart = System.nanoTime();
        var result = corpus.merge.search(normalized, request.k(), WITNESS_LIMIT, trace);
        double retrieval = elapsed(retrievalStart);
        Comparison baseline = request.compare() ? compare(corpus, normalized, request.k(), result.hits()) : null;
        var rows = new ArrayList<Row>();
        for (MergeList.Match match : result.matches()) {
            Hit hit = match.hit();
            rows.add(new Row(rows.size() + 1, hit.id().table(), hit.id().position(), match.page(), match.header(),
                    hit.overlap(), (double) hit.overlap() / normalized.size(), match.commonValues(),
                    match.commonValues().size() < hit.overlap(), corpus.preview(hit.id())));
        }
        var report = trace == null ? null : trace.report(corpus.reader.storedFields());
        int expected = Math.min(request.k(), result.candidates());
        return new Response(request.corpus(), request.values(), normalized.stream().sorted().toList(), request.k(),
                result.postingsVisited(), result.candidates(), rows.size(), expected, rows.size() == expected,
                retrieval, request.trace(), elapsed(start), rows, baseline, report);
    }

    private static Comparison compare(WebCorpus corpus, Set<String> query, int k, List<Hit> hits) {
        long started = System.nanoTime();
        var brute = new BruteForce(query);
        corpus.columns.forEach(brute::accept);
        List<Hit> baseline = brute.topK(k);
        double millis = elapsed(started);
        var indexedIds = hits.stream().map(Hit::id).toList();
        var bruteIds = baseline.stream().map(Hit::id).toList();
        boolean identities = Set.copyOf(indexedIds).equals(Set.copyOf(bruteIds));
        Comparator<Hit> byId = Comparator.comparing(Hit::id);
        boolean scores = hits.stream().sorted(byId).toList().equals(baseline.stream().sorted(byId).toList());
        return new Comparison(identities, scores, indexedIds.equals(bruteIds), hits.equals(baseline), millis, baseline);
    }

    private Map<String, Object> guided(String scenario, long start) throws IOException {
        return switch (scenario) {
            case "correctness" -> Map.of("runs", List.of(presetSearch("correctness", true, true, start)));
            case "years" -> Map.of("runs", List.of(presetSearch("years", false, false, start)));
            case "representation" -> {
                var literal = presetSearch("cities-literal", false, false, start);
                var equivalent = presetSearch("cities-equivalent", false, false, System.nanoTime());
                var extract = corpus("extract");
                var exhaustive = extract.merge.search(Set.copyOf(literal.normalized()), extract.reader.numDocs(), 0);
                int literalOverlap = exhaustive.hits().stream().filter(hit -> MUSEUM_CITY.equals(hit.id()))
                        .mapToInt(Hit::overlap).findFirst().orElse(0);
                var museum = equivalent.results().stream()
                        .filter(row -> row.tableId().equals(MUSEUM_CITY.table()) && row.column() == MUSEUM_CITY.position())
                        .findFirst();
                var response = new LinkedHashMap<String, Object>();
                response.put("runs", List.of(literal, equivalent));
                response.put("museumLiteralOverlap", literalOverlap);
                response.put("museumEquivalent", museum.orElse(null));
                yield response;
            }
            default -> throw new Problem(404, "Unknown demonstration scenario.");
        };
    }

    private Response presetSearch(String id, boolean trace, boolean compare, long start) throws IOException {
        Preset preset = PRESETS.stream().filter(item -> item.id().equals(id)).findFirst().orElseThrow();
        return search(new Search(preset.corpus(), values(readJson(preset.file())), preset.k(), trace, compare), start);
    }

    private static double elapsed(long start) {
        return (System.nanoTime() - start) / 1e6;
    }

    private static String contentType(String name) {
        return switch (name.substring(name.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT)) {
            case "html" -> "text/html; charset=utf-8";
            case "css" -> "text/css; charset=utf-8";
            case "js" -> "text/javascript; charset=utf-8";
            case "csv" -> "text/csv; charset=utf-8";
            default -> "application/json; charset=utf-8";
        };
    }

    private static void json(HttpExchange exchange, int status, Object body) throws IOException {
        send(exchange, status, contentType("body.json"), JSON.writeValueAsBytes(body));
    }

    private static void send(HttpExchange exchange, int status, String type, byte[] body) throws IOException {
        var headers = exchange.getResponseHeaders();
        headers.set("Content-Type", type);
        headers.set("Cache-Control", "no-store");
        headers.set("X-Content-Type-Options", "nosniff");
        headers.set("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'");
        exchange.sendResponseHeaders(status, body.length);
        exchange.getResponseBody().write(body);
    }

    @Override
    public synchronized void close() throws IOException {
        if (executor.isShutdown()) {
            return;
        }
        server.stop(1);
        executor.shutdownNow();
        try {
            if (!executor.awaitTermination(15, TimeUnit.SECONDS)) {
                System.err.println("Web demo stopped waiting for outstanding requests.");
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        var resources = modes.values().stream().map(Mode::corpus).filter(Objects::nonNull).toList();
        try {
            IOUtils.close(resources);
        } finally {
            IOUtils.rm(temporary);
        }
    }

    private static final class Problem extends RuntimeException {
        private final int status;

        private Problem(int status, String message) {
            super(message);
            this.status = status;
        }
    }
}
