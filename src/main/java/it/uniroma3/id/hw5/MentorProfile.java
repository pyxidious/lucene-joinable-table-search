package it.uniroma3.id.hw5;

import com.fasterxml.jackson.databind.JsonNode;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

final class MentorProfile {
    private final Map<Integer, Long> rowHistogram = new TreeMap<>();
    private final Map<Integer, Long> columnHistogram = new TreeMap<>();
    private final Map<Integer, Long> dataWidthHistogram = new TreeMap<>();
    private final Map<Integer, Long> distinctHistogram = new TreeMap<>();
    private long dataRowCount;
    private long presentDataPositions;
    private long missingDataPositions;
    private long valuesPerColumnSum;
    private long nullValues;
    private long missingText;
    private long otherNonTextValues;
    private long blanks;

    void nonText(JsonNode text) {
        if (text.isNull()) {
            nullValues++;
        } else if (text.isMissingNode()) {
            missingText++;
        } else {
            otherNonTextValues++;
        }
    }

    void blank() {
        blanks++;
    }

    void table(int rows, int columns, Set<Integer> dataRows, int dataWidth, Set<Long> coordinates,
               Map<Integer, Set<String>> values) {
        rowHistogram.merge(rows, 1L, Long::sum);
        columnHistogram.merge(columns, 1L, Long::sum);
        dataWidthHistogram.merge(dataWidth, 1L, Long::sum);
        dataRowCount += dataRows.size();

        long present = 0;
        for (long position : coordinates) {
            if (dataRows.contains((int) (position >>> 32)) && (int) position < dataWidth) {
                present++;
            }
        }
        presentDataPositions += present;
        missingDataPositions += (long) dataWidth * dataRows.size() - present;

        for (Set<String> column : values.values()) {
            distinctHistogram.merge(column.size(), 1L, Long::sum);
            valuesPerColumnSum += column.size();
        }
        int empty = columns - values.size();
        if (empty > 0) {
            distinctHistogram.merge(0, (long) empty, Long::sum);
        }
    }

    Map<String, Object> result(MentorReader.Stats stats) {
        var result = new LinkedHashMap<String, Object>();
        result.put("tables", stats.tables());
        result.put("indexable_columns", stats.columns());
        result.put("distinct_value_column_pairs", valuesPerColumnSum);
        result.put("json_nulls_in_nonheader_cells", nullValues);
        result.put("missing_cleanedText_in_nonheader_cells", missingText);
        result.put("nontext_values_in_nonheader_cells", otherNonTextValues);
        result.put("blank_cleanedText_in_nonheader_cells", blanks);
        result.put("rows_with_data_cells", dataRowCount);
        result.put("present_positions_in_data_grid", presentDataPositions);
        result.put("missing_positions_in_data_grid", missingDataPositions);
        result.put("invalid_coordinates", stats.invalidCoordinates());
        result.put("duplicate_coordinates", stats.duplicateCoordinates());
        result.put("oversized_values", stats.oversizedValues());
        result.put("corpus_sha256", stats.corpusHash());
        result.put("declared_rows_histogram", rowHistogram);
        result.put("declared_columns_histogram", columnHistogram);
        result.put("data_width_histogram", dataWidthHistogram);
        result.put("distinct_values_per_declared_column_histogram", distinctHistogram);
        return result;
    }
}
