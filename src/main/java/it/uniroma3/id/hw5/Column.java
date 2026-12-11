package it.uniroma3.id.hw5;

import java.util.Set;

record Column(Id id, String page, String header, Set<String> values) {
    Column {
        values = Set.copyOf(values);
    }

    record Id(String table, int position) implements Comparable<Id> {
        @Override
        public int compareTo(Id other) {
            int byTable = table.compareTo(other.table);
            return byTable != 0 ? byTable : Integer.compare(position, other.position);
        }
    }
}
