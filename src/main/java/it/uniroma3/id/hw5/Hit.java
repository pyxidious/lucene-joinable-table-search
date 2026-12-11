package it.uniroma3.id.hw5;

import java.util.Comparator;

record Hit(Column.Id id, int overlap) {
    static final Comparator<Hit> ORDER =
            Comparator.comparingInt(Hit::overlap).reversed().thenComparing(Hit::id);
}
