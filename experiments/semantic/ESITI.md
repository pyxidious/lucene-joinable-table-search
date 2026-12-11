# Valutazione semantica dei join su Mentor

## Metodo

L’esperimento usa l’indice completo di **550.271 tabelle e 2.355.380
colonne**. Prima della ricerca sono stati fissati otto obiettivi e relativi
insiemi di valori in protocol.json. Le query sono state costruite a mano.
Per ogni query ho preso le prime cinque colonne e ne ho recuperato la
tabella originale da Mentor. Ho ricalcolato l’overlap sulle celle originali
normalizzate, ottenendo lo stesso punteggio di Lucene per tutte le 40 coppie.

L’unità valutata è la coppia query–colonna. Un risultato è utile se la
colonna identifica l’entità cercata e la tabella può fornire almeno un
attributo richiesto per una corrispondenza verificata. Un risultato è
incerto se il ruolo, la granularità o l’utilità richiedono un’ulteriore
decisione. L’assistente AI ha formulato i giudizi come singolo valutatore,
usando schemi ed esempi di righe in ordine mescolato, con posizione e
score omessi dalla scheda di annotazione. Il campione è mirato e
descrittivo, senza una seconda annotazione indipendente.

Per obiettivi che ammettono una proiezione a partire da tabelle di eventi
o istituzioni, basta che l’attributo richiesto sia effettivamente
recuperabile. Per esempio, un elenco di teatri può fornire l’associazione
città–stato. Questa definizione valuta l’utilità di un candidato e
lascia aperti la copertura della query e il controllo della molteplicità
delle righe in un eventuale join.

## Risultati

| Scopo della query | Utili | Non utili | Incerti |
|---|---:|---:|---:|
| Attributi dei paesi da codici ISO | 4 | 0 | 1 |
| Attributi geografici delle città USA | 5 | 0 | 0 |
| Dati degli aeroporti da codici IATA | 0 | 5 | 0 |
| Proprietà degli elementi da simboli | 4 | 1 | 0 |
| Proprietà fisiche e orbitali dei pianeti | 4 | 1 | 0 |
| Proprietà dei linguaggi di programmazione | 2 | 3 | 0 |
| Disoccupazione annua USA per anno | 0 | 5 | 0 |
| Attributi degli stati USA da sigle postali | 0 | 5 | 0 |
| **Totale** | **19** | **20** | **1** |

La **Precision@5 media osservata è 47,5%** se il caso incerto non
è contato come utile. Sale al **50,0%** se lo si conta come utile.
Questi estremi dipendono dalla codifica di un singolo giudizio e si
riferiscono alle otto query scelte. Il caso incerto è una tabella di fusi
orari con codice paese. Il valore geografico è recuperabile come insieme
di fusi, mentre l’obiettivo lasciava aperta l’accettazione di un
attributo multivalore.

Fra i **34 risultati con overlap pari all’intera query**, 19 sono
utili, 14 non utili e uno incerto. Dei 20 risultati non utili, quattro
sono omonimie in un dominio diverso, quattro hanno granularità diversa
e dodici associano la chiave giusta ad attributi estranei allo scopo.

### Un overlap alto può restituire la colonna sbagliata

- La query sugli aeroporti restituisce per prima la colonna **ICAO** di
  List of airline codes con **6 codici in comune su 8**. Per esempio,
  nella tabella FCO è il codice di Aerofrisco. La tabella usa codici di
  compagnie, mentre la query usa codici IATA di aeroporti. Gli altri
  quattro risultati contengono JFK come titolo del film.
- Per la disoccupazione annua statunitense, ciascuna delle cinque prime
  colonne condivide **tutti gli otto anni**. Le tabelle riportano
  competizioni e premi del baseball.
- Tutti i primi cinque risultati per i pianeti hanno overlap pieno.
  Planet contiene massa, periodo orbitale e satelliti. Astronomical
  symbols riporta il simbolo Unicode e la sua iconografia. Il valore
  del join cambia con l’attributo da recuperare, a parità di score.

### Un formato diverso può nascondere una colonna utile

In un controllo separato, l’obiettivo è trovare musei navali a partire
da cinque città scritte in formato Comune, Stato. La colonna City
di **List of museum ships**, con identificativo
5a708d01c868a712fd72ce6e e posizione 3 a base zero, contiene i nomi
Boston, Chicago, Los Angeles, New York e San Francisco. Con la query
letterale, che contiene ad esempio “Boston, MA”, l’overlap con questa
colonna è **0 su 5**. Dopo una corrispondenza manuale fra i formati,
l’overlap è **5 su 5** e la colonna entra **al secondo posto** del
top-5. Il controllo documenta un caso perso per uguaglianza letterale.
Le cinque equivalenze manuali valgono per questo caso diagnostico.

I confronti con brute force verificano l’esattezza dei punteggi per
overlap. I giudizi qui riportati stimano l’utilità rispetto a uno scopo
esplicito. Per misurare il recall semantico servirebbe anche un insieme
annotato di candidati rilevanti esterni al top-5.

## Evidenze e riproduzione

Protocollo e motivazioni sono in protocol.json e judgments.csv. In
results/semantic si trovano ranking, schede di contesto da Mentor,
CSV con posizioni e giudizi, riepilogo, figura e controllo sul formato.
