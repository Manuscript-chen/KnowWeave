@echo off
cd /d "%~dp0"
set "JAVA_HOME=C:\Android\jdk-17"
set "ANDROID_HOME=C:\Android\Sdk"
set "PATH=C:\Android\jdk-17\bin;C:\Android\Sdk\platform-tools;%PATH%"
echo [1/4] Sync frontend to mobile/www ...
call npm run sync:web
if errorlevel 1 exit /b 1
echo [2/4] Sync Capacitor Android ...
call npx cap sync android
if errorlevel 1 exit /b 1
cd android
echo [3/4] Run Android native unit tests ...
call gradlew.bat testDebugUnitTest
if errorlevel 1 exit /b 1
if /I "%~1"=="release" (
    echo [4/4] Build signed Release APK ...
    call gradlew.bat assembleRelease
    if errorlevel 1 exit /b 1
    echo [OK] Release APK: %cd%\app\build\outputs\apk\release\app-release.apk
) else (
    echo [4/4] Build Debug APK ...
    call gradlew.bat assembleDebug
    if errorlevel 1 exit /b 1
    echo [OK] Debug APK: %cd%\app\build\outputs\apk\debug\app-debug.apk
)
