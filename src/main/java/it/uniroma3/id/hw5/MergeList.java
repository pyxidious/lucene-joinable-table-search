package it.uniroma3.id.hw5;

import org.apache.lucene.index.IndexReader;
import org.apache.lucene.index.LeafReaderContext;
import org.apache.lucene.index.MultiDocValues;
import org.apache.lucene.index.PostingsEnum;
import org.apache.lucene.index.ReaderUtil;
import org.apache.lucene.search.DocIdSetIterator;
import org.apache.lucene.util.BytesRef;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Set;

final class MergeList {
    record Match(Hit hit, String page, String header, List<String> commonValues) {}

    record Result(List<Match> matches, long postingsVisited, int candidates) {
        List<Hit> hits() {
            return matches.stream().map(Match::hit).toList();
        }
    }

    interface Trace {
        void lookup(int segment, String value, int postingCount);

        void increment(int docId, int count);

        void termComplete(long visited);

        void ranked(int rank, int docId, int overlap);
    }

    private record Candidate(int docId, int overlap, long sortKey) {}

    private static final Comparator<Candidate> ORDER =
            Comparator.comparingInt(Candidate::overlap).reversed().thenComparingLong(Candidate::sortKey);

    private final IndexReader reader;
    private final long[] sortKeys;

    MergeList(IndexReader reader) throws IOException {
        this.reader = reader;
        sortKeys = loadSortKeys(reader);
    }

    // query contains normalized, distinct values.
    Result search(Set<String> query, int k, int witnessLimit) throws IOException {
        return search(query, k, witnessLimit, null);
    }

    Result search(Set<String> query, int k, int witnessLimit, Trace trace) throws IOException {
        if (k < 0 || witnessLimit < 0) {
            throw new IllegalArgumentException("k e il limite delle corrispondenze devono essere non negativi.");
        }
        if (query.isEmpty() || k == 0 || reader.numDocs() == 0) {
            return new Result(List.of(), 0, 0);
        }

        var counts = new HashMap<Integer, Integer>();
        List<BytesRef> terms = query.stream().map(BytesRef::new).toList();
        long postingsVisited = 0;
        for (LeafReaderContext leaf : reader.leaves()) {
            var field = leaf.reader().terms(LuceneIndex.VALUE);
            if (field == null) {
                continue;
            }

            var dictionary = field.iterator();
            var live = leaf.reader().getLiveDocs();
            PostingsEnum postings = null;
            for (BytesRef term : terms) {
                if (!dictionary.seekExact(term)) {
                    if (trace != null) {
                        trace.lookup(leaf.ord, term.utf8ToString(), 0);
                        trace.termComplete(0);
                    }
                    continue;
                }

                long before = postingsVisited;
                if (trace != null) {
                    trace.lookup(leaf.ord, term.utf8ToString(), dictionary.docFreq());
                }
                postings = dictionary.postings(postings, PostingsEnum.NONE);
                for (int localId = postings.nextDoc(); localId != DocIdSetIterator.NO_MORE_DOCS;
                     localId = postings.nextDoc()) {
                    postingsVisited++;
                    if (live == null || live.get(localId)) {
                        int docId = leaf.docBase + localId;
                        int count = counts.merge(docId, 1, Integer::sum);
                        if (trace != null) {
                            trace.increment(docId, count);
                        }
                    }
                }
                if (trace != null) {
                    trace.termComplete(postingsVisited - before);
                }
            }
        }

        var candidates = new ArrayList<Candidate>(counts.size());
        counts.forEach((docId, overlap) -> candidates.add(new Candidate(docId, overlap, sortKeys[docId])));
        candidates.sort(ORDER);
        if (trace != null) {
            for (int i = 0; i < Math.min(candidates.size(), 24); i++) {
                Candidate candidate = candidates.get(i);
                trace.ranked(i + 1, candidate.docId(), candidate.overlap());
            }
        }

        int limit = Math.min(k, candidates.size());
        var matches = new ArrayList<Match>(limit);
        var stored = reader.storedFields();
        List<String> orderedQuery = witnessLimit == 0 ? List.of() : query.stream().sorted().toList();
        for (Candidate candidate : candidates.subList(0, limit)) {
            var fields = stored.document(candidate.docId());
            var id = new Column.Id(fields.get(LuceneIndex.TABLE),
                    fields.getField(LuceneIndex.POSITION).numericValue().intValue());
            var hit = new Hit(id, candidate.overlap());
            matches.add(new Match(hit, fields.get(LuceneIndex.PAGE), fields.get(LuceneIndex.HEADER),
                    matchedValues(candidate.docId(), orderedQuery, witnessLimit)));
        }
        return new Result(List.copyOf(matches), postingsVisited, candidates.size());
    }

    private List<String> matchedValues(int docId, List<String> query, int limit) throws IOException {
        if (limit == 0) {
            return List.of();
        }
        var leaves = reader.leaves();
        LeafReaderContext leaf = leaves.get(ReaderUtil.subIndex(docId, leaves));
        int localId = docId - leaf.docBase;
        var dictionary = leaf.reader().terms(LuceneIndex.VALUE).iterator();

        var values = new ArrayList<String>();
        PostingsEnum postings = null;
        for (String value : query) {
            if (dictionary.seekExact(new BytesRef(value))) {
                postings = dictionary.postings(postings, PostingsEnum.NONE);
                if (postings.advance(localId) == localId) {
                    values.add(value);
                    if (values.size() == limit) {
                        break;
                    }
                }
            }
        }
        return List.copyOf(values);
    }

    private static long[] loadSortKeys(IndexReader reader) throws IOException {
        if (reader.numDocs() == 0) {
            return new long[0];
        }
        var keys = new long[reader.maxDoc()];
        var tables = MultiDocValues.getSortedValues(reader, LuceneIndex.TABLE_SORT);
        var positions = MultiDocValues.getNumericValues(reader, LuceneIndex.POSITION_SORT);
        if (tables == null || positions == null) {
            throw new IOException("L'indice è privo dei campi di ordinamento dell'Homework 5.");
        }
        for (int docId = tables.nextDoc(); docId != DocIdSetIterator.NO_MORE_DOCS; docId = tables.nextDoc()) {
            if (!positions.advanceExact(docId)) {
                throw new IOException("Posizione di colonna mancante per il documento " + docId);
            }
            keys[docId] = ((long) tables.ordValue() << 32) | positions.longValue();
        }
        return keys;
    }
}
