# Demo di MergeList

Tempo in presentazione circa 3 minuti e 15 secondi. Il JAR e i dati ridotti sono
nel pacchetto. Serve Java 17 o successivo nel PATH. Il comando usa cartelle
temporanee per gli indici e legge i dati locali.

Su Windows apri demo.cmd con doppio clic dalla cartella demo oppure, dalla
cartella homework5, avvia il comando seguente. Premi un tasto alle pause.

```text
demo\demo.cmd
```

Su Linux o macOS, dalla stessa cartella, avvia il comando seguente.

```sh
sh demo/demo.sh
```

Lo script Windows accetta l'opzione `--auto` per una prova senza pause. Lo
script POSIX stampa tutti i passaggi in sequenza. Per evitare che il terminale
vada a capo in aula, allargalo prima di iniziare. Il file output-verificato.txt
contiene una trascrizione di riserva dell'esecuzione di prova.

## Sequenza

| Tempo | Azione | Risultato da mostrare |
|---|---|---|
| 0:00–0:50 | Avvia il caso sintetico | Overlap 3, 2, 2. Sette posting visitate e Top-3 identico al brute force. |
| 0:50–1:50 | Leggi il top-5 della query sui tassi di disoccupazione USA | Tutti i risultati hanno overlap 8. Le pagine riguardano il baseball. La CLI mostra fino a cinque esempi di valori in comune. |
| 1:50–3:15 | Confronta la query con città e sigla di stato con quella contenente i nomi equivalenti | La colonna City di List of museum ships ha overlap 0 con il primo formato. Con il secondo entra al posto 2 con overlap 5. |

## Provenienza e perimetro

Il primo blocco usa quattro tabelle sintetiche. Gli altri due usano
`mentor-estratto.ndjson`, che contiene 15 tabelle reali scelte come unione delle
tabelle dei top-5 osservati per gli anni e per le due query delle città. Da Mentor
abbiamo mantenuto ID, provenienza, dimensioni, coordinate, flag di intestazione e
valori di cella. Codice di ricerca, normalizzazione e ordine di parità sono i
medesimi del benchmark. Per queste query l'estratto riproduce i primi cinque
risultati del corpus completo. I contatori di lavoro mostrati dal vivo si
riferiscono alle 15 tabelle. I tempi del benchmark usano le scale descritte
nella relazione.

Fonte dati. [Mentor Datasets, tables.tar.gz](https://gitlab.com/Rm3UofA/Mentor/Datasets)
