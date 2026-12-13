@echo off
setlocal
pushd "%~dp0.." || exit /b 1

where java >nul 2>&1
if errorlevel 1 (
    echo Java 17 or newer is required. Install a JDK and add java to PATH.
    goto :failed
)
set "JAVA_VERSION="
for /f "tokens=3" %%V in ('java -version 2^>^&1 ^| findstr /C:" version "') do set "JAVA_VERSION=%%~V"
for /f "tokens=1 delims=.-+" %%V in ("%JAVA_VERSION%") do set "JAVA_MAJOR=%%V"
if not defined JAVA_MAJOR (
    echo Could not determine the Java version. Install Java 17 or newer.
    goto :failed
)
if %JAVA_MAJOR% LSS 17 (
    echo Java 17 or newer is required. Detected %JAVA_VERSION%.
    goto :failed
)

if not exist "target\homework5.jar" (
    where mvn >nul 2>&1
    if errorlevel 1 (
        echo Install Maven 3.9 or newer and run mvn package from the repository root.
        goto :failed
    )
    call mvn package
    if errorlevel 1 goto :failed
)

if "%~1"=="--no-browser" goto :headless
java -Xmx2g -jar "target\homework5.jar" web --open %*
goto :status

:headless
if "%~3"=="" (
    java -Xmx2g -jar "target\homework5.jar" web %2
) else (
    java -Xmx2g -jar "target\homework5.jar" web %2 "%~3"
)

:status
if errorlevel 1 (
    echo.
    echo If the web command is missing, rebuild the application with mvn package.
    goto :failed
)
popd
exit /b 0

:failed
popd
exit /b 1
