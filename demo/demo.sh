#!/bin/sh
set -eu

project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project"

if ! command -v java >/dev/null 2>&1; then
    printf '%s\n' 'Serve Java 17 o successivo nel PATH.' >&2
    exit 1
fi

run_dir=$(mktemp -d)
trap 'rm -rf -- "$run_dir"' EXIT
jar=target/homework5.jar

printf '\n%s\n' '1. Tabelle sintetiche: risultato atteso 3, 2, 2.'
java -jar "$jar" index data/synthetic/tables.ndjson "$run_dir/synthetic"
java -jar "$jar" search "$run_dir/synthetic" data/synthetic/query.json 3
java -jar "$jar" compare "$run_dir/synthetic" data/synthetic/tables.ndjson data/synthetic/query.json 3

printf '\n%s\n' '2. Estratto Mentor: 15 tabelle selezionate per la demo.'
java -jar "$jar" index demo/mentor-estratto.ndjson "$run_dir/mentor"
printf '\n%s\n' 'Query sulla disoccupazione USA: controlliamo le pagine del top-5.'
java -jar "$jar" search "$run_dir/mentor" demo/anni.json 5

printf '\n%s\n' '3. Query per musei navali: citta in formato Comune, Stato.'
java -jar "$jar" search "$run_dir/mentor" demo/citta-letterali.json 5
printf '\n%s\n' 'Stesse citta, con i nomi equivalenti esplicitati.'
java -jar "$jar" search "$run_dir/mentor" demo/citta-equivalenti.json 5
