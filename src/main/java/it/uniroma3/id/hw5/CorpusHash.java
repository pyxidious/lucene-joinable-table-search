package it.uniroma3.id.hw5;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;

final class CorpusHash {
    private final MessageDigest digest = sha256();

    void add(Column column) {
        addString(column.id().table());
        addInt(column.id().position());
        addInt(column.values().size());
        column.values().stream().sorted().forEach(this::addString);
    }

    String finish() {
        return HexFormat.of().formatHex(digest.digest());
    }

    private void addString(String value) {
        byte[] bytes = value.getBytes(StandardCharsets.UTF_8);
        addInt(bytes.length);
        digest.update(bytes);
    }

    private void addInt(int value) {
        digest.update((byte) (value >>> 24));
        digest.update((byte) (value >>> 16));
        digest.update((byte) (value >>> 8));
        digest.update((byte) value);
    }

    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 non disponibile.", e);
        }
    }
}
