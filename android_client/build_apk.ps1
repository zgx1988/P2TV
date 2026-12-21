$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SdkDir = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { "D:\Program Files\android\sdk" }
$BuildTools = Join-Path $SdkDir "build-tools\35.0.0"
$AndroidJar = Join-Path $SdkDir "platforms\android-35\android.jar"
$JavaBin = "D:\Program Files\android\jdk\bin"

$Aapt2 = Join-Path $BuildTools "aapt2.exe"
$D8 = Join-Path $BuildTools "d8.bat"
$ZipAlign = Join-Path $BuildTools "zipalign.exe"
$ApkSigner = Join-Path $BuildTools "apksigner.bat"
$Javac = Join-Path $JavaBin "javac.exe"
$KeyTool = Join-Path $JavaBin "keytool.exe"

$StageDir = Join-Path $env:TEMP "camelcast_apk_build"
$BuildDir = Join-Path $StageDir "build"
$GenDir = Join-Path $BuildDir "gen"
$ObjDir = Join-Path $BuildDir "obj"
$ResFlatDir = Join-Path $BuildDir "res_flat"
$DexDir = Join-Path $BuildDir "dex"
$KeyDir = Join-Path $env:USERPROFILE ".camelcast"
if (-not (Test-Path $KeyDir)) { New-Item -ItemType Directory -Force -Path $KeyDir | Out-Null }
$KeyStore = Join-Path $KeyDir "camelcast-signing.jks"
$StageApk = Join-Path $BuildDir "CamelCast.apk"
$OutApk = Join-Path $ProjectDir "CamelCast.apk"

if (Test-Path $StageDir) { Remove-Item -Recurse -Force $StageDir }
New-Item -ItemType Directory -Force -Path $StageDir, $GenDir, $ObjDir, $ResFlatDir, $DexDir | Out-Null

# Copy project files to an ASCII path so Windows aapt2/javac handle paths reliably
Copy-Item -Recurse -Force (Join-Path $ProjectDir "res") (Join-Path $StageDir "res")
Copy-Item -Recurse -Force (Join-Path $ProjectDir "src") (Join-Path $StageDir "src")
Copy-Item -Force (Join-Path $ProjectDir "AndroidManifest.xml") (Join-Path $StageDir "AndroidManifest.xml")

# Sync versionCode/versionName from version.json if present
$VersionJsonPath = Join-Path $ProjectDir "version.json"
if (Test-Path $VersionJsonPath) {
    $Ver = Get-Content -Raw -Encoding UTF8 $VersionJsonPath | ConvertFrom-Json
    $ManifestPath = Join-Path $StageDir "AndroidManifest.xml"
    $Xml = Get-Content -Raw -Encoding UTF8 $ManifestPath
    $Xml = $Xml -replace 'android:versionCode="\d+"', ('android:versionCode="' + $Ver.version_code + '"')
    $Xml = $Xml -replace 'android:versionName="[^"]+"', ('android:versionName="' + $Ver.version_name + '"')
    Set-Content -Path $ManifestPath -Value $Xml -Encoding UTF8
    Write-Host "[0/6] Synced APK version from version.json: v$($Ver.version_name) (code $($Ver.version_code))"
}

Write-Host "[1/6] Compiling resources with aapt2..."
& $Aapt2 compile --dir (Join-Path $StageDir "res") -o (Join-Path $ResFlatDir "res.zip")
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

Write-Host "[2/6] Linking resources and generating R.java..."
$UnsignedApk = Join-Path $BuildDir "unsigned.apk"
& $Aapt2 link `
    -I $AndroidJar `
    --manifest (Join-Path $StageDir "AndroidManifest.xml") `
    --java $GenDir `
    -o $UnsignedApk `
    --auto-add-overlay `
    (Join-Path $ResFlatDir "res.zip")
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

Write-Host "[3/6] Compiling Java sources..."
$JavaFiles = @(Get-ChildItem -Recurse -Filter "*.java" (Join-Path $StageDir "src") | Select-Object -ExpandProperty FullName)
$RFiles = @(Get-ChildItem -Recurse -Filter "*.java" $GenDir | Select-Object -ExpandProperty FullName)
$AllSources = $JavaFiles + $RFiles
& $Javac -encoding UTF-8 -source 11 -target 11 -classpath $AndroidJar -d $ObjDir $AllSources
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

Write-Host "[4/6] Converting bytecode to DEX with d8..."
$ClassFiles = @(Get-ChildItem -Recurse -Filter "*.class" $ObjDir | Select-Object -ExpandProperty FullName)
& $D8 --lib $AndroidJar --min-api 24 --output $DexDir $ClassFiles
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

Write-Host "[5/6] Packaging classes.dex into APK and zipaligning..."
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$Zip = [System.IO.Compression.ZipFile]::Open($UnsignedApk, [System.IO.Compression.ZipArchiveMode]::Update)
[System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($Zip, (Join-Path $DexDir "classes.dex"), "classes.dex", [System.IO.Compression.CompressionLevel]::Optimal) | Out-Null
$Zip.Dispose()

$AlignedApk = Join-Path $BuildDir "aligned.apk"
& $ZipAlign -f -p 4 $UnsignedApk $AlignedApk
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

Write-Host "[6/6] Signing APK with apksigner..."
if (-not (Test-Path $KeyStore)) {
    & $KeyTool -genkeypair -v `
        -keystore $KeyStore `
        -storepass android `
        -alias camelcast `
        -keypass android `
        -keyalg RSA -keysize 2048 -validity 10000 `
        -dname "CN=CamelCast, O=CamelCast, C=CN" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "keytool failed" }
}

& $ApkSigner sign `
    --ks $KeyStore `
    --ks-pass pass:android `
    --key-pass pass:android `
    --ks-key-alias camelcast `
    --out $StageApk `
    $AlignedApk
if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }

& $ApkSigner verify $StageApk
if ($LASTEXITCODE -ne 0) { throw "apksigner verify failed" }

Copy-Item -Force $StageApk $OutApk
$SizeKB = [math]::Round((Get-Item $OutApk).Length / 1KB, 1)
Write-Host "SUCCESS: $OutApk ($SizeKB KB)"
