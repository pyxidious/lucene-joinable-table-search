package it.uniroma3.id.hw5;

import org.apache.lucene.index.IndexWriter;

import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.util.HashSet;
import java.util.Set;

final class Values {
    private Values() {}

    static String normalize(String value) {
        int start = 0;
        int end = value.length();
        while (start < end && whitespace(value.charAt(start))) {
            start++;
        }
        while (end > start && whitespace(value.charAt(end - 1))) {
            end--;
        }
        String trimmed = value.substring(start, end);
        // Lucene encodes isolated UTF-16 surrogates as U+FFFD; use the same value in the oracle.
        if (trimmed.codePoints().anyMatch(Values::isolatedSurrogate)) {
            var repaired = new StringBuilder(trimmed.length());
            trimmed.codePoints().forEach(cp -> repaired.appendCodePoint(isolatedSurrogate(cp) ? 0xFFFD : cp));
            trimmed = repaired.toString();
        }
        return Normalizer.normalize(trimmed, Normalizer.Form.NFC);
    }

    private static boolean whitespace(char ch) {
        return ch >= '\t' && ch <= '\r' || ch == 0x85 || Character.isSpaceChar(ch);
    }

    private static boolean isolatedSurrogate(int codePoint) {
        return codePoint >= Character.MIN_SURROGATE && codePoint <= Character.MAX_SURROGATE;
    }

    static boolean fitsInTerm(String value) {
        return value.length() <= IndexWriter.MAX_TERM_LENGTH / 3
                || value.getBytes(StandardCharsets.UTF_8).length <= IndexWriter.MAX_TERM_LENGTH;
    }

    static Set<String> distinct(Iterable<String> rawValues) {
        var values = new HashSet<String>();
        for (String raw : rawValues) {
            if (raw != null) {
                String value = normalize(raw);
                if (!value.isEmpty() && fitsInTerm(value)) {
                    values.add(value);
                }
            }
        }
        return values;
    }
}
