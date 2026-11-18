param([Parameter(Mandatory=$true)][string]$Manifest)
$ErrorActionPreference='Stop'
function Get-NativeHash([string]$Path) {
    $stream=[IO.File]::OpenRead($Path)
    $algorithm=[Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-','') }
    finally { $stream.Dispose();$algorithm.Dispose() }
}
$word=New-Object -ComObject Word.Application
$word.Visible=$false
$word.DisplayAlerts=0
$word.AutomationSecurity=3
try {
    $paths=Get-Content -LiteralPath $Manifest -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach($sourceFile in $paths) {
        $before=Get-NativeHash $sourceFile
        $dest=[IO.Path]::ChangeExtension($sourceFile,'.analysis.docx')
        if(Test-Path -LiteralPath $dest) { throw 'Analysis destination already exists' }
        $fileName=[string]$sourceFile;$confirm=$false;$readOnly=$true;$recent=$false;$format=16;$save=0
        $doc=$word.Documents.Open([ref]$fileName,[ref]$confirm,[ref]$readOnly,[ref]$recent)
        try { $doc.SaveAs2([ref]$dest,[ref]$format) } finally { $doc.Close([ref]$save) }
        if((Get-NativeHash $sourceFile) -ne $before) { throw 'Original DOC changed' }
    }
} finally { $save=0;$word.Quit([ref]$save);[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($word) }
