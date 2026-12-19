param([switch]$CompileOnly,[string]$QaName="QA.exe",[string]$DependenciesRoot)
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot\..\..").Path
if (!$DependenciesRoot) { $DependenciesRoot=$root }
$DependenciesRoot=(Resolve-Path -LiteralPath $DependenciesRoot).Path
$work="$root\StudioChecks\setup61"
$output="$root\Studio Releases\v1.61.1"
$env:DOTNET_CLI_HOME="$root\StudioChecks\dotnet"
$env:DOTNET_CLI_TELEMETRY_OPTOUT='1'
New-Item $work,$output -ItemType Directory -Force|Out-Null
if(!$CompileOnly){
    dotnet publish "$root\DirectorDesktop\Director.csproj" -c Release --no-restore -o "$work\Desktop" --nologo
    if($LASTEXITCODE){throw 'Desktop publish failed'}
    python.exe "$PSScriptRoot\payload.py" $work $DependenciesRoot
    if($LASTEXITCODE){throw 'Packaging failed'}
}
$fx="$env:SystemRoot\Microsoft.NET\Framework64\v4.0.30319"
$compiler=Join-Path "$env:ProgramFiles\dotnet\sdk" "$(dotnet --version)\Roslyn\bincore\csc.dll"
$refs=@('mscorlib','System','System.Core','System.Windows.Forms','System.Drawing','System.Net.Http','System.IO.Compression','Microsoft.CSharp')|ForEach-Object {"/r:$fx\$_.dll"}
$release="$output\AI-Director-Studio-Setup-x64.exe"
foreach($qa in @($true,$false)){
    $file=if($qa){"$work\$QaName"}else{$release}
    [string[]]$opts=if($qa){@('/define:QA','/target:exe')}else{@('/target:winexe')}
    dotnet $compiler /nologo /noconfig /nostdlib /platform:x64 /optimize+ /deterministic+ @opts @refs "/win32icon:$PSScriptRoot\..\Director.ico" "/win32manifest:$PSScriptRoot\Setup.manifest" "/resource:$work\payload.zip,payload.zip" "/resource:$work\payload.sha256,payload.sha256" "/resource:$PSScriptRoot\packages.lock,packages.lock" "/out:$file" "$PSScriptRoot\Setup.cs"
    if($LASTEXITCODE){throw 'Setup build failed'}
}
$sum=(Get-FileHash $release).Hash.ToLowerInvariant()
"$sum  $(Split-Path $release -Leaf)"|Set-Content "$release.sha256" -Encoding ASCII
Copy-Item "$PSScriptRoot\Getting started.txt" $output -Force
$bundle=Join-Path $output "AI-Director-Studio-1.61.1-Windows-x64.zip"
Compress-Archive -LiteralPath @($release,"$release.sha256","$output\Getting started.txt") -DestinationPath $bundle -CompressionLevel Fastest -Force
Get-Item $release|Select-Object FullName,Length
$sum
