@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0.." || exit /b 1
where java >nul 2>nul || goto nojava
set "DEMO_RUN=%TEMP%\hw5-demo-%RANDOM%-%RANDOM%"
mkdir "%DEMO_RUN%" || goto failed
set "DEMO_OWNED=1"
set "DEMO_JAR=target\homework5.jar"

echo.
echo 1. Tabelle sintetiche. Risultato atteso 3, 2, 2.
java -Dfile.encoding=UTF-8 -jar "%DEMO_JAR%" index data\synthetic\tables.ndjson "%DEMO_RUN%\synthetic" || goto failed
java -Dfile.encoding=UTF-8 -jar "%DEMO_JAR%" search "%DEMO_RUN%\synthetic" data\synthetic\query.json 3 || goto failed
java -Dfile.encoding=UTF-8 -jar "%DEMO_JAR%" compare "%DEMO_RUN%\synthetic" data\synthetic\tables.ndjson data\synthetic\query.json 3 || goto failed
if /I not "%~1"=="--auto" pause

echo.
echo 2. Estratto Mentor. 15 tabelle selezionate per la demo.
java -Dfile.encoding=UTF-8 -jar "%DEMO_JAR%" index demo\mentor-estratto.ndjson "%DEMO_RUN%\mentor" || goto failed
echo Query sulla disoccupazione USA. Controlliamo le pagine del top-5.
java -Dfile.encoding=UTF-8 -jar "%DEMO_JAR%" search "%DEMO_RUN%\mentor" demo\anni.json 5 || goto failed
if /I not "%~1"=="--auto" pause

echo.
echo 3. Query per musei navali. Citta in formato Comune, Stato.
java -Dfile.encoding=UTF-8 -jar "%DEMO_JAR%" search "%DEMO_RUN%\mentor" demo\citta-letterali.json 5 || goto failed
if /I not "%~1"=="--auto" pause
echo.
echo Stesse citta, con i nomi equivalenti esplicitati.
java -Dfile.encoding=UTF-8 -jar "%DEMO_JAR%" search "%DEMO_RUN%\mentor" demo\citta-equivalenti.json 5 || goto failed
if /I not "%~1"=="--auto" pause
rmdir /s /q "%DEMO_RUN%"
popd
exit /b 0

:nojava
echo Serve Java 17 o successivo nel PATH.
goto failed

:failed
echo Demo interrotta. Verifica Java, i percorsi e l'errore precedente.
if defined DEMO_OWNED rmdir /s /q "%DEMO_RUN%"
if /I not "%~1"=="--auto" pause
popd
exit /b 1
