# MergeList su Mentor · risultati sperimentali

Misure del 10 dicembre 2026 su Linux x86-64, Temurin 17.0.21.1, AMD EPYC
9V45 con 9 CPU visibili e circa 9,7 GiB di RAM. Heap massimo di 2 GiB
per l’indicizzazione e 5 GiB per il confronto in memoria. L’archivio
originale Mentor tables.tar.gz ha SHA-256
50f467d250a303df9e331828ffc10ddd97807277a5b6db99b5f6c20eaf5f0fd0.

## Corpus e costo di costruzione

Il corpus contiene **550.271 tabelle**, **2.355.380 colonne indicizzabili**,
**9.357.154 valori distinti** e **25.174.434 coppie valore–colonna**. Il
conteggio delle coppie calcolato direttamente dal corpus coincide con il
numero di posting Lucene.

| Distribuzione | Media | Mediana | P95 | Massimo |
|---|---:|---:|---:|---:|
| Righe dichiarate per tabella | 18,20 | 10 | 57 | 6.102 |
| Colonne dichiarate per tabella | 4,49 | 4 | 7 | 28.999 |
| Larghezza osservata delle righe dati | 4,32 | 4 | 7 | 1.000 |
| Valori distinti per colonna dichiarata | 10,19 | 6 | 32 | 5.992 |
| Colonne contenenti un valore | 2,69 | 1 | 5 | 341.216 |

Ho contato **0 null JSON**, **3.934.128 celle dati vuote dopo il trim**
(7,15 per tabella) e **483.993 posizioni prive di cella nella griglia
dati** (0,88 per tabella). La larghezza osservata segue le coordinate
delle celle non di intestazione. Per esempio, una tabella di Vinnie Jones
dichiara 28.999 colonne, mentre le prime righe dati osservate occupano 13
posizioni ciascuna. Le colonne dichiarate senza valori utili concorrono
con cardinalità zero alla distribuzione delle colonne.

| Tabelle | Colonne indicizzate | Tempo [s] | Indice [MiB] | Segmenti |
|---:|---:|---:|---:|---:|
| 25.000 | 105.401 | 7,70 | 24,20 | 1 |
| 100.000 | 422.323 | 21,20 | 70,57 | 3 |
| 550.271 | 2.355.380 | 106,03 | 312,72 | 6 |

I tempi vengono da una costruzione su ciascuna scala e includono
lettura, parsing e commit. La dimensione riguarda i file del commit
Lucene. La costruzione completa fu eseguita con la v0.1. La v0.2
ha verificato l’impronta delle colonne di quell’indice prima del benchmark.

## Latenza e scalabilità

La prova principale usa 12 query, ciascuna con sei valori e k=10, su tre
prefissi annidati nell’ordine originale di Mentor. In ogni JVM il lettore
Lucene e il corpus del brute force vengono caricati prima del timer.
Ogni condizione ha due passaggi di riscaldamento e cinque misurati.
Le query cambiano ordine a ogni passaggio e si alterna l’algoritmo che
parte per primo. La misura include il calcolo e la restituzione del
top-k. Il confronto dei risultati viene eseguito fuori dal timer.

| Tabelle | MergeList [ms] | Brute force [ms] | Speedup appaiato |
|---:|---:|---:|---:|
| 25.000 | 0,270 | 27,48 | 100,4× |
| 100.000 | 0,472 | 112,28 | 238,2× |
| 550.271 | 1,057 | 615,00 | 577,4× |

Le latenze riportano la mediana delle mediane per query. Lo speedup
appaiato è la mediana, sulle query, della mediana dei cinque rapporti
brute force / MergeList. Sul completo, il Q1–Q3 fra query va da
0,533 a 3,248 ms per MergeList e da 605,68 a 621,35 ms per brute force.

Le **345 coppie di esecuzioni misurate** hanno restituito gli stessi
ID, punteggi e ordine. Il conteggio comprende 23 query o configurazioni,
tre scale e cinque ripetizioni. I prefissi possono raggruppare tabelle
correlate. Il confronto tra scale misura l’effetto congiunto della
dimensione, della composizione del corpus e dei segmenti dell’indice.
Le latenze descrivono questa macchina, un lettore già aperto e questo carico.

## Frequenza e numero di posting

Le fasce si determinano sul primo indice secondo il numero di colonne
contenenti il valore, pari a 3–10, 30–100 e 150–500. Ogni fascia contiene
quattro query. Le posting della tabella seguente sono misurate sul
corpus completo.

| Fascia nel pilota | Posting visitate, mediana | Candidati, mediana | MergeList [ms] | Speedup appaiato |
|---|---:|---:|---:|---:|
| Rari | 171 | 171 | 0,435 | 1.400,8× |
| Intermedi | 3.707,5 | 3.586,5 | 1,057 | 577,4× |
| Frequenti | 21.065,5 | 19.967 | 3,812 | 164,3× |

A parità di numero di valori e k, la mediana delle posting nelle query
frequenti è **123,2 volte** quella delle query rare e la latenza
mediana è **8,8 volte** maggiore. Cresce anche il numero di candidati.
Il confronto include quindi sia l’accumulo sia l’ordinamento.
La query diagnostica con marcatori e valori generici arriva a
**196.711 posting** e richiede **24,36 ms** in mediana con MergeList,
con uno speedup appaiato di **25,0×**.

## Controlli su dimensione della query e k

| Query annidata | Valori distinti | Posting visitate | MergeList [ms] |
|---|---:|---:|---:|
| Serie 1 | 3 | 2.427 | 0,706 |
| Serie 1 | 6 | 3.299 | 1,013 |
| Serie 1 | 12 | 6.100 | 1,806 |
| Serie 2 | 3 | 1.883 | 0,756 |
| Serie 2 | 6 | 4.693 | 1,350 |
| Serie 2 | 12 | 26.126 | 4,778 |

Le due serie mostrano che l’aggiunta dello stesso numero di valori può
produrre aumenti molto diversi delle posting visitate. Il costo
aggiuntivo dipende dalle frequenze dei valori introdotti.

Per la query delle città, a k pari a 1, 5, 10 e 20 il motore visita sempre
**12.041 posting** e ordina **8.178 candidati**. Le mediane si collocano
fra 1,904 e 2,262 ms. Il numero di posting e di candidati è indipendente
da k in questa implementazione con ordinamento completo. Le latenze
di questo controllo sono descrittive e riguardano una singola query.

Il confronto con brute force stabilisce l’esattezza rispetto
all’overlap. La qualità dei join rispetto allo scopo dell’utente
richiede un giudizio sulle coppie di colonne.
