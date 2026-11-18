# SoftIP 2.1.31 one-dir — hoàn thiện bản thử ngày 18/11/2026

**CHỜ DUYỆT. CHƯA NGHIỆM THU, KHÔNG PHÁT HÀNH.**

Đã thực hiện hai quyết định bổ sung, build lại app/bridge/updater và công cụ
chuẩn bị, rồi kiểm tra trên bản sao. Không dùng lại gói prototype làm bản cuối.
Hai điểm cần được đọc đúng khi nghiệm thu: đối chiếu Word còn các khác biệt mã
nội bộ được liệt kê bên dưới; tình huống ngắt ở khoảng đổi tên `_internal` đã
kiểm chứng phục hồi bằng công cụ bên ngoài, chưa cam kết tự phục hồi hoàn toàn.

## Kết quả tổng hợp

| Hạng mục | Kết quả đã kiểm chứng |
|---|---|
| Chuẩn bị backup/lock trùng tên | Công cụ độc lập xác minh manifest/gói đã ký, từ chối app đang mở và giao dịch dở dang; dời file cũ nguyên hash, không xóa |
| Dọn sau chuyển đổi | Backup protocol 1 mới vào cùng kho lưu trữ; lock mới không còn; 76 file có sẵn khác giữ nguyên hash |
| Nâng cấp và rollback | EXE/updater gốc 2.1.30 → bridge → 2.1.31 one-dir → rollback đúng EXE gốc 2.1.30, license hợp lệ |
| Toàn bộ unittest discover cuối | **124 bài / 124 đạt / 0 lỗi / 0 thất bại / 0 bỏ qua**, 117,045 giây |
| Đối chiếu tài liệu | Hai bản thực tế cùng PDF và cùng dữ liệu biểu mẫu, 2 đầu ra × 5 module; chữ và hash ảnh khớp ở cả 10 đầu ra; xem giới hạn XML bên dưới |
| Đường dẫn dài | Updater EXE cuối từ chối đích thành viên dài 302 ký tự, không đổi EXE cũ, không tạo `_internal` |
| Ngắt giữa hai lần đổi tên | Giết tiến trình thực tại đúng checkpoint; phục hồi thủ công bằng EXE ngoài, 2.268 file về đúng hash cũ |
| Khởi động app cuối | 1,095 / 1,064 / 1,159 giây; trung vị **1,095 giây**, không sinh `_MEI` |
| Bản đang dùng/share thật | Vẫn **2.1.30**, SHA-256 giữ nguyên; không chép bộ thử vào đó |

Đính chính báo cáo prototype: log cũ ghi `Ran 77`, `errors=8`, phép tính đúng là
**69 bài đạt**, không phải 71. Báo cáo cũ đã được bổ sung đính chính; số 124 bên
trên lấy trực tiếp từ log chạy lại cuối cùng, không cộng các lượt chạy trung gian.

## Quyết định 1 — bảo toàn file giao dịch protocol 1

Công cụ mới là `Tools/Prepare-OnedirTransition.exe`, chạy độc lập; có hộp chọn
EXE và manifest, đồng thời hỗ trợ dòng lệnh. Công cụ kiểm tra chữ ký Ed25519,
SHA-256 và phiên bản trước khi di chuyển. Kiểm tra tiến trình Windows, giữ handle
chống app/file bị sử dụng đồng thời, từ chối journal protocol 1 hoặc protocol 2
chưa hoàn tất. Tệp kết quả tùy chọn cũng chỉ được tạo mới, không ghi đè file cũ.
Khi không có tên trùng, log ghi **“không trùng tên”**.

**Điểm khác với cách mô tả mã trong yêu cầu:** manifest protocol 1 hiện tại không
có mã tên backup/lock. `update_install.transaction_paths()` băm đường dẫn EXE
chuẩn hóa bằng SHA-256, lấy 16 ký tự đầu. Để tương thích đúng updater 2.1.30 thật,
công cụ dùng lại thuật toán này, không hardcode mã. Manifest đã ký xác thực bản
2.1.31 và hash manifest/bridge được ghi vào biên bản chuẩn bị; không thêm trường
lạ khiến updater cũ từ chối manifest.

Thử đầu cuối cuối cùng dùng bản sao tại
`%TEMP%\sp31f-36vvkxey\SoftIP`, gieo sẵn hai file đúng tên mà updater cũ sẽ dùng:

| File gieo sẵn | SHA-256 trước chuẩn bị, sau nâng cấp và sau rollback |
|---|---|
| `.softip-update-57f0acdf0adb46c1.backup.exe` | `01dcb88b1fd3a09a4ce3a76a16927d1264accaf7566db0176d494c5c53529f4b` |
| `.softip-update-57f0acdf0adb46c1.lock` | `a726c3dcdbebd1a5fba55ad8fec9cc48047062d6a068de44332d3355bdcd3caf` |

Cả ba mốc đều khớp đúng hash trên. Hai file được giữ tại:

```text
%TEMP%\sp31f-36vvkxey\profile\SoftIP\UpdateReleaseBackups\OnedirTransition_2.1.31_20261118T042044Z_e6e940de\before\
```

Trong thử nghiệm, `profile` là `%LOCALAPPDATA%` riêng của bản sao. Trên máy thật,
kho sẽ nằm trong `%LOCALAPPDATA%\SoftIP\UpdateReleaseBackups` của người sử dụng.
Backup mới do protocol 1 tạo được lưu riêng dưới `protocol1-created` trong cùng
kho, hash đúng EXE gốc 2.1.30:
`d8d4339d127e4edf3b6e0bb2c6f4d83c5c468fb08a26cb11091146d56ec279d2`.

Lúc gieo file, bản sao có 78 file ngoài EXE; chuẩn bị dời đúng hai file gieo sẵn,
còn 76 file. Sau chuyển đổi vẫn đủ 76 file này, không file nào bị sửa hash. Thư
mục cài chỉ thêm `_internal`, thay SoftIP.exe; backup/lock protocol 1 mới không
còn ở đó. Journal/backup protocol 2 nằm ở vùng sở hữu riêng cạnh thư mục cài.
Rollback bỏ `_internal` khỏi thư mục cài, mở lại đúng 2.1.30, bảo toàn 76 file và
hai file gieo sẵn trong kho. Hai bản đều mở đủ 7 dịch vụ, cửa sổ và license hợp lệ.

Quy trình cho admin: **lưu/đóng app → chạy công cụ chuẩn bị trên từng máy con →
nhận thông báo thành công → mở lại 2.1.30 và bấm cập nhật → kiểm tra 2.1.31**.
Admin phải thao tác trong đúng tài khoản Windows đang dùng SoftIP; biên bản theo
tài khoản và đường dẫn, không dùng chung giữa hai máy. Hướng dẫn chi tiết và lệnh
phục hồi nằm trong `HUONG_DAN_ADMIN.md` của bộ chờ duyệt, nguồn tại
`docs/onedir-2131-admin.md`.

## Quyết định 2 — fixture tự chứa và regression

Đã tìm theo thứ tự Drive, GitHub rồi vùng làm việc cũ trên máy:

- Trên thư mục Drive Softip, tìm theo hai tên fixture không có kết quả. Gói RAR
  nguồn cũ 553.849.276 byte không tải được qua connector: HTTP 413, giới hạn
  268.435.456 byte. **Chưa kiểm tra được nội dung gói RAR**, không kết luận hai
  fixture không có trong đó. Đã khôi phục được PDF 62175, tám tệp annex và
  `user-title.txt` từ các thư mục nguồn/QA 2.1.9 truy cập được trên Drive.
- GitHub API công khai trả 0 repo tên `softip-chatgpt`; không có remote hoặc
  đường dẫn/quyền repo riêng trong checkout. Không kết luận repo riêng không tồn tại.
- Hai fixture bị mất được **dựng lại**, không gọi là phục hồi nguyên bản:
  `softip_filing_exe_20261023/inputs.json` từ chín PDF gốc ở
  `C:\Users\ADMIN\Desktop\template\Filing`, gồm 00536; đường dẫn trong JSON là
  tương đối. `softip_design_filing_20261024/test_design_filing.py` lấy số đơn,
  ngày nộp, tên, Locarno và chủ đơn từ trang 1 của PDF 00428, 02879, 02882; tác
  giả 00428 lấy thêm trang bổ sung số 4. Không gọi parser app để tạo oracle.
- Các fixture cần kèm theo được đưa vào repo: bảy PDF thông báo gốc, PDF công bố
  và cấp bằng trên Desktop/template, scan 61864/05840 và các bản scan đã lưu ở
  QA, PDF kiểu dáng 42392/45341 cùng JSON đã đối chiếu từ QA cũ. Các trường kỳ
  vọng thông báo được ghi độc lập theo nhãn in trên PDF; đã sửa ranh giới hai
  tên kiểu dáng để không lẫn dòng ngày ưu tiên. Không sửa logic đọc tài liệu.

Tất cả đặt tại `tests/fixtures`; `PROVENANCE.json` ghi nguồn, dung lượng và
SHA-256 từng tệp gốc. `EXPECTED_PROVENANCE.json` ghi theo từng trường dữ liệu
thông báo và trang nguồn. Chú thích trong fixture kiểu dáng nêu trang của từng
nhóm dữ kiện. Các test đổi đường dẫn dùng `fixture_support.py`, không phụ thuộc
thư mục mẫu ngoài repo, NAS hay Drive. `.gitattributes` giữ nguyên byte PDF và
tệp nhị phân khi checkout trên Windows. Bộ test kiểm tra lại hash theo provenance.

Log cuối: `Evidence/regression_final.log`, chạy bằng
`python -m unittest discover -p 'test_*.py' -v`, kết thúc `Ran 124 tests in
117.045s` và `OK`. Trong đó có 9 test chuẩn bị chuyển đổi, 9 test giao dịch thư
mục và 4 test protocol/bundle; không bỏ qua test vì thiếu fixture. Các test cũ
về OCR, POA, trung thành nguồn, template và trích xuất được giữ và chạy lại.
Một cảnh báo deprecation của Pillow trong test ảnh không làm test thất bại;
không đổi phiên bản thư viện để che cảnh báo.

## Đối chiếu Word bằng EXE 2.1.30 và EXE 2.1.31 cuối

Dùng cùng năm PDF giữ nguyên hash, dữ liệu biểu mẫu lấy một lần rồi dùng lại cho
hai bản, cùng ngày báo cáo và người nhận. Hai EXE thực tế đều xuất được hai file
mỗi module; đã tải lại từ API và đối chiếu với file lưu trên đĩa. Một số trường
dịch để trống được điền chuỗi QA rõ ràng, giống nhau ở cả hai bản; đây là kiểm
tra hồi quy đầu ra khi đóng gói, không chứng nhận chất lượng dịch pháp lý.

So sánh XML chính theo canonical XML (chỉ chuẩn hóa cách tuần tự hóa), toàn bộ
`.rels` và hash ảnh nhúng theo tên. Không loại bỏ ID ngẫu nhiên, rsid hoặc thuộc
tính bố cục để ép kết quả khớp. Core properties không tham gia so sánh; không
phát hiện chuỗi version cần loại khỏi ba nhóm nội dung đã so.

| Module / hồ sơ | XML chính | Quan hệ | Hash ảnh | Kết luận theo file |
|---|---|---|---|---|
| Filing / 2-2026-00536 | Tờ khai DOCX khớp; bản phân tích report DOC có lệch | Khớp cả hai | Khớp cả hai | Tờ khai khớp đủ ba nhóm; report xem lưu ý DOC bên dưới |
| Filing kiểu dáng / 3-2026-00428 | Khớp cả hai | Khớp cả hai | Khớp cả hai | Khớp hoàn toàn trong phạm vi so sánh yêu cầu |
| Publication / 1-2026-03055 | Khớp cả hai | Khớp cả hai | Khớp cả hai | Khớp hoàn toàn trong phạm vi so sánh yêu cầu |
| Invitation / 1-2023-09060 | Report khớp; thông báo tiếng Anh lệch một mã | Report khớp; thông báo lệch Id của QR | Khớp cả hai | Không đánh dấu thông báo tiếng Anh là XML khớp hoàn toàn |
| Granting / 58774 | Khớp cả hai | Khớp cả hai | Khớp cả hai | Khớp hoàn toàn trong phạm vi so sánh yêu cầu |

**Chi tiết khác biệt, không được bỏ qua trong kết luận nghiêm ngặt:**

- Filing report vốn xuất `.doc` bằng Microsoft Word, không phải DOCX. Giữ
  nguyên hai file DOC gốc, mở chỉ đọc và tạo hai bản `.analysis.docx` riêng để
  kiểm tra. Văn bản, cấu trúc phần tử, quan hệ và hash ảnh khớp; khác 52
  `w14:paraId`, 2 `w14:anchorId`, 12 `w:rsidRDefault`, 6 `w:rsidR` do các lần
  Word lưu/chuyển tạo mã nội bộ. Hai DOC nhị phân không giống hash. Không kết
  luận bản DOC khớp từng byte hoặc bản phân tích DOCX khớp XML hoàn toàn.
- Invitation thông báo tiếng Anh: đúng một `a:blip/@r:embed` và `Relationship/@Id`
  trỏ QR khác nhau: `rIdSoftIPNoticeQR3ce31e5cbc` so với
  `rIdSoftIPNoticeQR5f59dcaba9`. Cùng trỏ `media/softip-notice-qr.png`; hash ảnh,
  chữ, cấu trúc và mọi thuộc tính còn lại khớp. `invitation_qr.py` vốn dùng
  `uuid.uuid4()`; module này không đổi. Không sửa thuật toán đang hoạt động để
  làm checksum bằng nhau và không tự coi khác biệt này là đã được anh nghiệm thu.

Tổng cộng **8/9 DOCX do app xuất khớp đủ ba nhóm**; một DOCX Invitation lệch mã
QR như trên. Report DOC là đầu ra thứ mười, được phân tích riêng, có lệch mã
Word nội bộ. `Evidence/Word` giữ đủ hai bộ đầu ra và bản phân tích; JSON
`word_comparison_final.json` và `word_difference_details.json` ghi chi tiết.
Không dùng kết quả này để tuyên bố bố cục từng trang của mọi hồ sơ đã được so
bằng mắt. Chưa có PDF công bố GPHI thực tế mới để bổ sung kiểm thử trường hợp đó.

## Đường dẫn dài và phục hồi giữa hai lần đổi tên

Kiểm tra đường dẫn quá dài đã nằm trong **updater EXE build lại**, không chỉ
trong source. Đích EXE thử dài 211 ký tự; một đường dẫn thành viên sau giải nén
dài 302 ký tự. Chạy chính `Tools/SoftIPUpdater.exe`: thoát mã 1 với lỗi rõ ràng,
EXE 2.1.30 giữ nguyên SHA-256 và không có `_internal` mới. Kết quả tại
`Evidence/long_path_final.json`.

Thử giết tiến trình thực ở checkpoint `old_internal_moved`, trước lần đổi tên
đặt thư viện mới. Journal còn `moving_old_internal`; `_internal` không có ở
thư mục cài, bản cũ có trong backup, EXE cũ và file người dùng chưa đổi hash.
Sau đó chạy **EXE Prepare-OnedirTransition cuối** với `--recover`, cố ý đổi hoa/
thường đường dẫn Windows: phục hồi đủ 2.268 file đúng hash ban đầu, file người
dùng nguyên hash, journal giao dịch không còn, app mở đủ 7 dịch vụ và license hợp lệ.

Để vào nhánh onedir → onedir, test chỉ sửa PE version của một EXE sao chép thành
2.1.32 và tạo ZIP thử bằng khóa Ed25519 tạm thời riêng cho worker kiểm thử.
**Không chạy EXE 2.1.32 giả, không dùng khóa tạm trong sản phẩm, không đổi khóa
thật hoặc trust của app, không đưa gói này vào bộ phát hành.** Worker dùng đúng
DirectoryInstaller và kiểm tra EXE/bundle thật; EXE phục hồi bên ngoài là bản cuối.

Khi `_internal` vắng mặt, app one-dir có thể không tự khởi động để đọc journal.
Vì vậy kết quả là **phục hồi thủ công đã thử**, chưa phải tự phục hồi đã chứng
minh. Chưa ngắt điện vật lý hoặc kiểm chứng độ bền ghi của filesystem dưới mất
điện. Hướng dẫn admin có lệnh `--recover`; nếu backup/journal sai hash thì dừng,
không ép ghi đè. Bằng chứng tại `Evidence/gap_recovery_final.json`.

## Khởi động, dung lượng và những phần giữ nguyên

Đo lại đúng phương pháp cũ: từ lúc tạo tiến trình EXE tới khi cửa sổ native hiện,
7 HTTP server trả 200 và license hợp lệ; polling 40 ms. Mỗi lượt đóng hẳn cây
tiến trình rồi mới mở tiếp. Không xóa cache RAM/SSD, không khởi động lại Windows.

| Phép đo | One-file 2.1.30 baseline | One-dir 2.1.31 build cuối |
|---|---:|---:|
| Lượt đầu với profile thử mới | 8,105 giây | 2,126 giây |
| Mở lạnh theo phương pháp cũ — lần 1 | 5,241 giây | 1,095 giây |
| Lần 2 | 6,201 giây | 1,064 giây |
| Lần 3 | 5,927 giây | 1,159 giây |
| Trung vị 3 lần | **5,927 giây** | **1,095 giây** |

Giảm khoảng **81,5%**, đạt ngưỡng không quá 3,5 giây. Không sinh `_MEI` ở cả bốn
lượt mở app. Công cụ độc lập/bridge vẫn là one-file khi làm giao dịch, có thể
giải nén tạm; số đo không được diễn giải thành mọi công cụ đều không sinh `_MEI`.

App cuối có **2.268 file / 552.189.322 byte**, tăng **26.402 byte** so với
prototype 552.162.920 byte. ZIP cuối **266.577.304 byte**, bridge **265.662.458
byte**. Giữ nguyên **406 file `.pyc`, 6.577.270 byte** trong phần thư viện đã khôi
phục; chưa loại bỏ các tệp phụ vì chưa chứng minh việc bỏ chúng giữ đủ đường
import. Không nhận là đã tinh gọn pyc hoặc giảm số file. Tools và bằng chứng
đặt ngoài cây app, không nằm trong số 2.268 file.

Đối chiếu frozen code xác nhận **37 module nghiệp vụ không đổi**, **332 tài
nguyên** UI/template/OCR/dịch/native host nguyên byte. Module khóa tin cậy và
file license thật nguyên hash. Hai manifest review vẫn dùng chữ ký thật sẵn có,
SHA-256 hợp lệ, `database_contract=softip-file-documents-v1`; không thay khóa
riêng, license, logic xử lý, template hoặc giao diện.

Kiểm tra read-only cuối: EXE đang cài và EXE trên share thật cùng SHA-256
`d8d4339d127e4edf3b6e0bb2c6f4d83c5c468fb08a26cb11091146d56ec279d2`, manifest
share thật vẫn 2.1.30. Cả 12 thư mục trong `own_cleanup_plan.json` còn đủ số
file/dung lượng cũ, tổng **8.030.498.597 byte**, chưa xóa. Vùng QA bổ sung và
các bản sao thử mới cũng được giữ để anh kiểm chứng, không coi là đã được duyệt dọn.

## File sửa thêm và cách kiểm chứng

Danh sách đầy đủ theo từng file nằm ở `Evidence/source_changes.tsv` (so với
commit `26dfa17`, mốc báo cáo prototype). Các nhóm thay đổi chính:

- Mới: `app/transition_prepare.py`, `app/prepare_onedir_main.py`,
  `Prepare-OnedirTransition.spec` — chuẩn bị, kho lưu trữ, log và phục hồi ngoài app.
- Sửa: `app/update_directory_install.py` — ràng buộc chuẩn bị, dọn sau health
  check, checkpoint ngắt thật và so đường dẫn Windows không phân biệt hoa/thường.
  `app/updater_main.py` — kết quả JSON chỉ tạo mới và chế độ không bật hộp thoại
  cho test. `tools/build_onedir.ps1`, `tools/package_onedir_release.py` — build/
  đưa công cụ vào bộ chờ duyệt và ghi hướng dẫn prerequisite.
- Mới/sửa test: `test_transition_prepare.py`, `test_directory_install.py`,
  `test_fixture_portability.py`, `fixture_support.py`; đường dẫn fixture trong
  các test cũ và `qa_poa_variants.py`; các tệp gốc/oracle/provenance tại
  `tests/fixtures`. Không xóa assertion để làm test qua.
- Mới: các harness kiểm thử frozen trong `qa/onedir_2131_finish`, báo cáo này
  và `docs/onedir-2131-admin.md`; sửa phép tính sai trong báo cáo prototype.

App/bridge/updater build cuối từ nhóm sửa ở `109d5cc`; công cụ Prepare build
cuối có thêm các kiểm tra tại `519fbed` và `23fd725`. Các commit tiếp theo chỉ
lưu fixture/test/báo cáo. Metadata từng artifact, hash công cụ và hash các file
evidence nằm trong `package.json`, `SHA256SUMS.txt`, `Evidence/final_audit.json`.

Nhánh vẫn **feature/onedir-2131**, chưa merge, chưa gắn tag phát hành. Bộ chờ duyệt
nằm tại `outputs/SoftIP_2.1.31_Final_Cho_duyet`; bộ prototype trước giữ nguyên.
Chưa kiểm thử trực tiếp trên máy con thứ hai, chưa nghiệm thu bằng mắt toàn bộ
Word, chưa kiểm tra mất điện vật lý. Những khác biệt XML nêu trên cần được xem
trong bước duyệt, không được thay bằng lời khẳng định “khớp tuyệt đối”.

**Dừng tại đây chờ anh duyệt. Không phát hành, không cài vào bản thật và không
chép gì vào SoftIP-Update thật trong phiên này.**
