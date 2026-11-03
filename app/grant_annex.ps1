param([Parameter(Mandatory=$true)][string]$PlanPath)
$ErrorActionPreference='Stop'
$taskPlan=Get-Content -LiteralPath $PlanPath -Raw -Encoding UTF8 | ConvertFrom-Json
$taskWord=$null;$taskDoc=$null;$taskResult=@{ok=$false}
try {
 $taskWord=New-Object -ComObject Word.Application
 $taskWord.Visible=$false;$taskWord.DisplayAlerts=0;$taskWord.AutomationSecurity=3
 if($taskPlan.mode -eq 'convert') {
  $taskDoc=$taskWord.Documents.Open([string]$taskPlan.input,$false,$true,$false)
  $taskDoc.SaveAs2([string]$taskPlan.output,16)
  $taskResult=@{ok=$true}
 } else {
 $taskDoc=$taskWord.Documents.Open([string]$taskPlan.output,$false,$false,$false)
 foreach($taskOperation in $taskPlan.operations) {
  $taskRange=$taskDoc.Bookmarks.Item([string]$taskOperation.bookmark).Range
  $taskStart=$taskRange.Start
  $taskRange.InsertFile([string]$taskOperation.file)
  if($taskOperation.bookmark -eq 'SOFTIP_SPECIFICATION') {
   [void]$taskDoc.Bookmarks.Add('SOFTIP_SPEC_START',$taskDoc.Range($taskStart,$taskStart))
  }
  [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($taskRange)
 }
 # Keep the patent number on summary/specification sections, including sections
 # imported from a Word attachment, without inheriting letterhead or page frames.
 for($taskSectionIndex=3;$taskSectionIndex -le $taskDoc.Sections.Count;$taskSectionIndex++) {
  $taskSection=$taskDoc.Sections.Item($taskSectionIndex)
  foreach($taskHeaderType in @(1,2,3)) {
   $taskHeader=$taskSection.Headers.Item($taskHeaderType)
   $taskHeader.LinkToPrevious=$false
   $taskHeader.Range.Text=[string]$taskPlan.patent_no
   $taskHeader.Range.Font.Name='Times New Roman';$taskHeader.Range.Font.Size=13;$taskHeader.Range.Font.Bold=-1
   $taskHeader.Range.ParagraphFormat.Alignment=1
  }
 }
 $taskDoc.Repaginate()
 $taskSummaryPage=$taskDoc.Bookmarks.Item('SOFTIP_SUMMARY_END').Range.Information(3)
 if($taskSummaryPage -ne 3) {throw 'Tom tat va hinh cong bo vuot qua trang 3. Anh rut gon tom tat, giam kich thuoc hinh hoac dung tep tom tat mot trang.'}
 if($taskPlan.has_specification) {
  $taskSpecPage=$taskDoc.Bookmarks.Item('SOFTIP_SPEC_START').Range.Information(3)
  if($taskSpecPage -ne 4) {throw 'Ban mo ta chua bat dau tai trang 4. Anh kiem tra ngat trang dau tep dinh kem.'}
 }
 foreach($taskName in @('SOFTIP_ABSTRACT','SOFTIP_FIGURE','SOFTIP_SUMMARY_END','SOFTIP_SPECIFICATION','SOFTIP_SPEC_START')) {
  if($taskDoc.Bookmarks.Exists($taskName)) {$taskDoc.Bookmarks.Item($taskName).Delete()}
 }
 $taskDoc.Save()
 $taskResult=@{ok=$true;pages=$taskDoc.ComputeStatistics(2);summary_page=$taskSummaryPage;specification_page=$(if($taskPlan.has_specification){4}else{$null})}
 }
} catch {
 $taskMessage=$_.Exception.Message
 if($taskMessage -like 'Tom tat*') {$taskMessage='Nội dung tóm tắt và hình công bố vượt quá trang 3. Anh rút gọn tóm tắt, giảm hình hoặc dùng tệp tóm tắt một trang.'}
 elseif($taskMessage -like 'Ban mo ta*') {$taskMessage='Bản mô tả chưa bắt đầu tại trang 4. Anh kiểm tra ngắt trang ở đầu tệp đính kèm.'}
 else {$taskMessage='Chưa ghép được tệp Word đính kèm: '+$taskMessage}
 $taskResult=@{ok=$false;error=$taskMessage}
} finally {
 if($null-ne $taskDoc){try{$taskDoc.Close($false)}catch{};[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($taskDoc)}
 if($null-ne $taskWord){try{$taskWord.Quit()}catch{};[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($taskWord)}
 [GC]::Collect();[GC]::WaitForPendingFinalizers()
 $taskResult | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath ([string]$taskPlan.result) -Encoding UTF8
}
