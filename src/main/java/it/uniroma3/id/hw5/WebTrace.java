package it.uniroma3.id.hw5;

import org.apache.lucene.index.StoredFields;

import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

final class WebTrace implements MergeList.Trace {
    private static final int LOOKUP_LIMIT = 48;
    private static final int UPDATES_PER_LOOKUP = 8;

    record Update(int docId, int count) {}
    record Lookup(int segment, String value, int postingCount, long visited,
                  long liveUpdates, List<Update> updates) {}
    record Ranked(int rank, int docId, int overlap) {}
    record Term(long postings, int lookups) {}
    record Report(List<Lookup> lookups, Map<String, Term> terms, List<Ranked> ranked,
                  Map<Integer, Column.Id> columns, int totalLookups, long totalUpdates) {}

    private final List<Lookup> lookups = new ArrayList<>();
    private final Map<String, Term> terms = new LinkedHashMap<>();
    private final List<Ranked> ranked = new ArrayList<>();
    private Lookup current;
    private String value;
    private int totalLookups;
    private long totalUpdates;
    private long updatesBeforeLookup;

    @Override
    public void lookup(int segment, String value, int postingCount) {
        this.value = value;
        totalLookups++;
        updatesBeforeLookup = totalUpdates;
        current = lookups.size() < LOOKUP_LIMIT
                ? new Lookup(segment, value, postingCount, 0, 0, new ArrayList<>()) : null;
    }

    @Override
    public void increment(int docId, int count) {
        totalUpdates++;
        if (current != null && current.updates().size() < UPDATES_PER_LOOKUP) {
            current.updates().add(new Update(docId, count));
        }
    }

    @Override
    public void termComplete(long visited) {
        terms.merge(value, new Term(visited, 1),
                (a, b) -> new Term(a.postings() + b.postings(), a.lookups() + b.lookups()));
        if (current != null) {
            lookups.add(new Lookup(current.segment(), current.value(), current.postingCount(), visited,
                    totalUpdates - updatesBeforeLookup, current.updates()));
        }
    }

    @Override
    public void ranked(int rank, int docId, int overlap) {
        ranked.add(new Ranked(rank, docId, overlap));
    }

    Report report(StoredFields fields) throws IOException {
        var ids = new HashMap<Integer, Column.Id>();
        for (Lookup lookup : lookups) {
            for (Update update : lookup.updates()) {
                resolve(fields, ids, update.docId());
            }
        }
        for (Ranked row : ranked) {
            resolve(fields, ids, row.docId());
        }
        return new Report(lookups, terms, ranked, ids, totalLookups, totalUpdates);
    }

    private static void resolve(StoredFields fields, Map<Integer, Column.Id> ids, int docId)
            throws IOException {
        if (!ids.containsKey(docId)) {
            var doc = fields.document(docId);
            ids.put(docId, new Column.Id(doc.get(LuceneIndex.TABLE),
                    doc.getField(LuceneIndex.POSITION).numericValue().intValue()));
        }
    }
}
