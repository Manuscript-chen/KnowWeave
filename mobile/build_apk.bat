@echo off
cd /d "%~dp0"
set "JAVA_HOME=C:\Android\jdk-17"
set "ANDROID_HOME=C:\Android\Sdk"
set "PATH=C:\Android\jdk-17\bin;C:\Android\Sdk\platform-tools;%PATH%"
echo [1/3] Sync frontend to mobile/www ...
call npm run sync:web
if errorlevel 1 exit /b 1
echo [2/3] Sync Capacitor Android ...
call npx cap sync android
if errorlevel 1 exit /b 1
echo [3/3] Build Debug APK ...
cd android
call gradlew.bat assembleDebug
if errorlevel 1 exit /b 1
echo [OK] APK: %cd%\app\build\outputs\apk\debug\app-debug.apk
