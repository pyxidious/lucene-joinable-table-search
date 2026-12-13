package it.uniroma3.id.hw5;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.stream.StreamSupport;

import static org.junit.jupiter.api.Assertions.*;

class WebServerTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final HttpClient CLIENT = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
    private static final String MUSEUM = "5a708d01c868a712fd72ce6e";
    private static WebServer app;

    @TempDir
    static Path temporary;

    @BeforeAll
    static void start() throws Exception {
        app = new WebServer(Path.of("."), 0, temporary.resolve("missing-full-index"));
    }

    @AfterAll
    static void stop() throws Exception {
        if (app != null) {
            app.close();
        }
    }

    @Test
    void servesStaticAssetsAndHistoricalArtifactsAlongsideLiveCorpusStatus() throws Exception {
        String html = get("", 200);
        assertTrue(html.contains("<title>lucene-joinable-table-search</title>"));
        assertTrue(html.contains("href=\"#search\""));
        assertTrue(html.contains("href=\"#explorer\""));
        assertFalse(html.contains("href=\"#guided\""));
        assertFalse(html.contains("href=\"#history\""));
        assertTrue(html.contains("id=\"language\""));
        for (String file : List.of("app.js", "i18n.js", "style.css")) {
            assertFalse(get(file, 200).isBlank());
        }
        get("history.js", 404);
        JsonNode modes = JSON.readTree(get("api/corpora", 200));
        assertEquals(4, modes.get(0).path("tables").asInt());
        assertEquals(15, modes.get(1).path("tables").asInt());
        assertEquals(63, modes.get(1).path("columns").asInt());
        assertFalse(modes.get(2).path("ready").asBoolean());
        assertTrue(modes.get(2).path("message").asText().contains("Restart"));
        assertEquals(6, JSON.readTree(get("api/presets", 200)).size());
        assertEquals(550_271, JSON.readTree(get("api/history/efficiency", 200)).path("profile").path("tables").asInt());
        var histogram = JSON.readTree(get("api/history/profile", 200)).path("declared_rows_histogram");
        assertTrue(histogram.has("4"));
        assertFalse(histogram.has("median"));
        for (String key : List.of("query-medians", "value", "semantic", "agreement")) {
            assertFalse(get("api/history/" + key, 200).isBlank());
        }
        get("api/history/unlisted", 404);
    }

    @Test
    void matchesCliForAllGuidedQueryFiles() throws Exception {
        JsonNode synthetics = post("api/guided/correctness", "{}", 200).path("runs").get(0);
        assertEquals(List.of(3, 2, 2), overlaps(synthetics));
        assertEquals(7, synthetics.path("postings").asInt());
        assertTrue(synthetics.path("comparison").path("exact").asBoolean());
        assertTrue(synthetics.path("results").get(0).path("preview").path("rows").isArray());
        assertCli(synthetics, 0, "data/synthetic/query.json");

        JsonNode years = post("api/guided/years", "{}", 200).path("runs").get(0);
        assertEquals(List.of(8, 8, 8, 8, 8), overlaps(years));
        assertTrue(StreamSupport.stream(years.path("results").spliterator(), false)
                .allMatch(row -> row.path("containment").asDouble() == 1
                        && row.path("table").asText().matches(".*(League|Baseball).*")));
        assertCli(years, 1, "demo/anni.json");

        JsonNode cities = post("api/guided/representation", "{}", 200);
        var literal = cities.path("runs").get(0);
        var equivalent = cities.path("runs").get(1);
        assertEquals(0, cities.path("museumLiteralOverlap").asInt(-1));
        var museum = cities.path("museumEquivalent");
        assertEquals(MUSEUM, museum.path("tableId").asText());
        assertEquals("City", museum.path("header").asText());
        assertEquals(5, museum.path("overlap").asInt());
        assertEquals(2, museum.path("rank").asInt());
        assertCli(literal, 1, "demo/citta-letterali.json");
        assertCli(equivalent, 1, "demo/citta-equivalenti.json");
    }

    @Test
    void supportsArbitraryUnicodeDuplicatesEmptyQueriesAndTieOrder() throws Exception {
        JsonNode result = search("synthetic", List.of(" Roma ", "Roma", "Milano", "Cafe\u0301", "Café", "東京"), 100, true, true);
        assertEquals(List.of("Café", "Milano", "Roma", "東京"), texts(result.path("normalized")));
        assertEquals(List.of(2, 2, 1, 1), overlaps(result));
        assertEquals(List.of("t01-cities", "t03-places", "t02-airports", "t04-terms"), resultIds(result));
        assertTrue(result.path("complete").asBoolean());
        assertEquals(4, result.path("expected").asInt());
        assertTrue(result.path("comparison").path("exact").asBoolean());
        assertEquals(result.path("results"), search("synthetic", List.of("Roma", "Milano", "Café", "東京"), 100, false, false).path("results"));

        JsonNode empty = post("api/search", """
                {"corpus":"synthetic","values":[null," ",""],"k":5,"trace":true,"compare":true}
                """, 200);
        assertEquals(0, empty.path("returned").asInt());
        assertEquals(0, empty.path("normalized").size());
        assertTrue(empty.path("complete").asBoolean());
        assertEquals(0, empty.path("trace").path("totalLookups").asInt());
        assertEquals(0, search("synthetic", List.of("a".repeat(33_000)), 1, false, false).path("returned").asInt());
    }

    @Test
    void reportsRecordedUpdatesAndBoundsPreviewsWithoutChangingResults() throws Exception {
        JsonNode traced = post("api/guided/correctness", "{}", 200).path("runs").get(0);
        JsonNode trace = traced.path("trace");
        assertEquals(4, trace.path("totalLookups").asInt());
        assertEquals(7, trace.path("totalUpdates").asInt());
        assertEquals(0, trace.path("terms").path("Vienna").path("postings").asInt(-1));
        var counters = new java.util.HashMap<Integer, Integer>();
        for (JsonNode lookup : trace.path("lookups")) {
            assertEquals(lookup.path("postingCount").asInt(), lookup.path("updates").size());
            assertEquals(lookup.path("postingCount").asLong(), lookup.path("visited").asLong());
            assertEquals(lookup.path("updates").size(), lookup.path("liveUpdates").asLong());
            for (JsonNode update : lookup.path("updates")) {
                assertEquals(counters.merge(update.path("docId").asInt(), 1, Integer::sum),
                        update.path("count").asInt());
            }
        }
        for (JsonNode rank : trace.path("ranked")) {
            assertEquals(counters.get(rank.path("docId").asInt()), rank.path("overlap").asInt());
        }
        List<String> queries = java.util.stream.IntStream.range(1920, 2020).mapToObj(String::valueOf).toList();
        JsonNode bounded = search("extract", queries, 10, true, true);
        JsonNode preview = bounded.path("trace");
        assertEquals(100, preview.path("totalLookups").asInt());
        assertEquals(48, preview.path("lookups").size());
        assertEquals(100, preview.path("terms").size());
        assertEquals(bounded.path("postings").asLong(),
                StreamSupport.stream(preview.path("terms").spliterator(), false)
                        .mapToLong(term -> term.path("postings").asLong()).sum());
        for (JsonNode lookup : preview.path("lookups")) {
            long live = lookup.path("liveUpdates").asLong();
            assertTrue(live <= lookup.path("visited").asLong());
            assertEquals(Math.min(8, live), lookup.path("updates").size());
        }
        assertTrue(preview.path("ranked").size() <= 24);
        JsonNode first = bounded.path("results").get(0);
        assertTrue(first.path("witnessesTruncated").asBoolean());
        assertEquals(12, first.path("witnesses").size());
        assertTrue(first.path("overlap").asInt() > 12);
    }

    @Test
    void rejectsMalformedRequestsAndNeverSubstitutesForFullMentor() throws Exception {
        get("api/search", 405);
        post("api/search", "{", 400);
        post("api/search", """
                {"corpus":"synthetic","values":[17],"k":2}
                """, 400);
        post("api/search", """
                {"corpus":"synthetic","values":[],"k":2.5}
                """, 400);
        post("api/search", """
                {"corpus":"unknown","values":[],"k":2}
                """, 400);
        post("api/search", "{\"corpus\":\"synthetic\",\"values\":[\"" + "a".repeat(131_072) + "\"],\"k\":1}", 413);
        var unavailable = post("api/search", """
                {"corpus":"full","values":["Boston"],"k":5}
                """, 503);
        assertTrue(unavailable.path("error").asText().contains("mentor-full"));
        post("api/guided/unlisted", "{}", 404);
    }

    @Test
    void opensVerifiedPrebuiltIndexAndRejectsMismatchedFingerprint() throws Exception {
        Path index = temporary.resolve("prebuilt");
        var stats = LuceneIndex.build(Path.of("data/synthetic/tables.ndjson"), index, Long.MAX_VALUE);
        var profile = JSON.createObjectNode().put("tables", stats.tables()).put("indexable_columns", stats.columns())
                .put("corpus_sha256", stats.corpusHash());
        try (var verified = WebCorpus.full(index, profile, JSON.createObjectNode())) {
            assertEquals(4, verified.tables);
            assertEquals(3, verified.merge.search(MentorReader.readQuery(Path.of("data/synthetic/query.json")),
                    3, 5).hits().get(0).overlap());
            assertNull(verified.preview(new Column.Id("t01-cities", 0)));
        }
        profile.put("corpus_sha256", "incorrect");
        assertThrows(java.io.IOException.class, () -> WebCorpus.full(index, profile, JSON.createObjectNode()));
    }

    private static void assertCli(JsonNode web, int corpus, String query) throws Exception {
        String path = JSON.readTree(get("api/corpora", 200)).get(corpus).path("indexPath").asText();
        var output = new ByteArrayOutputStream();
        PrintStream original = System.out;
        try (var capture = new PrintStream(output, true, StandardCharsets.UTF_8)) {
            System.setOut(capture);
            Main.main(new String[] { "search-json", path, query, web.path("k").asText() });
        } finally {
            System.setOut(original);
        }
        JsonNode cli = JSON.readTree(output.toByteArray());
        assertEquals(cli.path("postings"), web.path("postings"));
        assertEquals(cli.path("candidates"), web.path("candidates"));
        assertEquals(cli.path("hits").size(), web.path("results").size());
        for (int i = 0; i < cli.path("hits").size(); i++) {
            var actual = web.path("results").get(i);
            var expected = cli.path("hits").get(i);
            for (String field : List.of("rank", "column", "overlap")) {
                assertEquals(expected.path(field), actual.path(field));
            }
            assertEquals(expected.path("table_id"), actual.path("tableId"));
            assertEquals(expected.path("page"), actual.path("table"));
            assertEquals(expected.path("engine_header"), actual.path("header"));
            assertEquals(texts(expected.path("witnesses")), texts(actual.path("witnesses")).stream().limit(5).toList());
        }
    }

    private static JsonNode search(String corpus, List<String> values, int k, boolean trace, boolean compare) throws Exception {
        return post("api/search", JSON.writeValueAsString(Map.of("corpus", corpus, "values", values,
                "k", k, "trace", trace, "compare", compare)), 200);
    }

    private static List<Integer> overlaps(JsonNode response) {
        var values = new ArrayList<Integer>();
        response.path("results").forEach(row -> values.add(row.path("overlap").asInt()));
        return values;
    }

    private static List<String> resultIds(JsonNode response) {
        return StreamSupport.stream(response.path("results").spliterator(), false)
                .map(row -> row.path("tableId").asText()).toList();
    }

    private static List<String> texts(JsonNode array) {
        return StreamSupport.stream(array.spliterator(), false).map(JsonNode::asText).toList();
    }

    private static String get(String path, int status) throws Exception {
        return send(HttpRequest.newBuilder(app.uri().resolve(path)).GET(), status);
    }

    private static JsonNode post(String path, String json, int status) throws Exception {
        return JSON.readTree(send(HttpRequest.newBuilder(app.uri().resolve(path)).header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(json)), status));
    }

    private static String send(HttpRequest.Builder request, int status) throws Exception {
        var response = CLIENT.send(request.timeout(Duration.ofSeconds(10)).build(), HttpResponse.BodyHandlers.ofString());
        assertEquals(status, response.statusCode(), response.body());
        return response.body();
    }
}
