package it.uniroma3.id.hw5;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

final class BruteForce {
    private final Set<String> query;
    private final List<Hit> matches = new ArrayList<>();

    BruteForce(Set<String> query) {
        this.query = Set.copyOf(query);
    }

    void accept(Column column) {
        Set<String> values = column.values();
        boolean queryIsSmaller = query.size() <= values.size();
        Set<String> smaller = queryIsSmaller ? query : values;
        Set<String> larger = queryIsSmaller ? values : query;

        int overlap = 0;
        for (String value : smaller) {
            if (larger.contains(value)) {
                overlap++;
            }
        }
        if (overlap > 0) {
            matches.add(new Hit(column.id(), overlap));
        }
    }

    List<Hit> topK(int k) {
        if (k < 0) {
            throw new IllegalArgumentException("k deve essere non negativo.");
        }
        matches.sort(Hit.ORDER);
        return List.copyOf(matches.subList(0, Math.min(k, matches.size())));
    }
}
