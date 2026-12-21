$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path tla2tools.jar)) {
    Write-Host "Downloading tla2tools.jar ..."
    Invoke-WebRequest -Uri "https://github.com/tlaplus/tlaplus/releases/latest/download/tla2tools.jar" -OutFile tla2tools.jar
}
java -XX:+UseParallelGC -cp tla2tools.jar tlc2.TLC -deadlock -workers 4 -config CRDT.cfg CRDT.tla
