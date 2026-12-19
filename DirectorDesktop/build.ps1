$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
Add-Type -AssemblyName System.Drawing
$img = New-Object System.Drawing.Bitmap 128,128
$g = [Drawing.Graphics]::FromImage($img)
$g.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.Clear([Drawing.Color]::FromArgb(18,21,26))
$pen = [Drawing.Pen]::new([Drawing.Color]::FromArgb(248,200,125),7)
$g.DrawEllipse($pen,14,14,100,100)
$g.TranslateTransform(64,64)
for ($i=0;$i -lt 6;$i++) { $g.DrawLine($pen,-35,-35,16,-19); $g.RotateTransform(60) }
$stream = [IO.File]::Create("$PSScriptRoot\Director.ico")
[Drawing.Icon]::FromHandle($img.GetHicon()).Save($stream)
$stream.Dispose()
$g.Dispose()
$img.Dispose()
dotnet publish Director.csproj -c Release --no-restore -o '../AI Director Studio' --nologo
if ($LASTEXITCODE -ne 0) {throw 'Publish failed'}
