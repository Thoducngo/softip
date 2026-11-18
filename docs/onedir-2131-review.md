# SoftIP 2.1.31: báo cáo bản thử ngày 18/11/2026

**Chưa nghiệm thu. Không phát hành hoặc chép vào thư mục cập nhật thật.**

Báo cáo này ghi nhận prototype trước hai quyết định bổ sung. Kết quả hoàn thiện
và các giới hạn còn lại được ghi riêng trong `onedir-2131-final-review.md`.

Bản thử one-dir mở nhanh hơn và đã chạy được đường nâng cấp, rollback trên bản
sao máy con. Em dừng vì đường chuyển đổi vẫn vướng giới hạn chỉ được thay hai
đối tượng trong thư mục cài. Bộ kiểm thử cũ cũng đang thiếu dữ liệu tham chiếu.
SoftIP đang dùng và thư mục SoftIP-Update thật vẫn ở 2.1.30.

## Đo khởi động và kiểm tra nguồn

Nguồn ban đầu là commit `6584e33`, phiên bản 2.1.30. EXE đang dùng có đúng SHA-256
`d8d4339d127e4edf3b6e0bb2c6f4d83c5c468fb08a26cb11091146d56ec279d2`.
Build lại one-file thành công; điểm khởi động, 42 module app và DLL/PYD khớp bản
đang dùng. Gói build lại không giống từng byte toàn bộ EXE: một số file `.pyc`
phụ được thu gom khi khôi phục môi trường thư viện. Không đổi phiên bản thư viện.

| Phép đo | One-file 2.1.30 | One-dir 2.1.31 thử |
|---|---:|---:|
| Lần mở đầu với profile thử mới | 8,105 giây | 2,380 giây |
| Đóng hẳn, mở lại lần 1 | 5,241 giây | 1,127 giây |
| Đóng hẳn, mở lại lần 2 | 6,201 giây | 1,132 giây |
| Đóng hẳn, mở lại lần 3 | 5,927 giây | 1,110 giây |
| Số giữa của ba lần | **5,927 giây** | **1,127 giây** |

Giảm khoảng 81%; bản one-dir đạt mục tiêu không quá 3,5 giây. Đo từ lệnh tạo
tiến trình đến khi có cửa sổ native hiển thị và cả 7 dịch vụ HTTP trả 200; chu kỳ
thăm dò 40 ms. Đã đợi các tiến trình thử thoát trước lần sau. Không xóa cache RAM
hoặc SSD. Lần đầu được ghi trên thư mục build mới; chưa tách riêng thời gian
Defender quét sau cài đặt bằng ZIP.

Cả bốn lần mở one-dir đều không tạo `_MEI`; license hợp lệ, không phải kích hoạt
lại. Updater độc lập vẫn là one-file và có thể bung `_MEI` khi cập nhật; việc này
không xảy ra trong các lần mở app đã đo. Các tài nguyên dùng `_MEIPASS` hoặc
`__file__` vẫn được tìm trong `_internal`, theo
[tài liệu runtime PyInstaller](https://pyinstaller.org/en/stable/runtime-information.html).

Gói thử có **2.268 file, 552.162.920 byte**; ZIP 266.547.825 byte và bootstrap
265.635.345 byte. Chưa tinh gọn các `.pyc` phụ do khôi phục dependency.

## Đường chuyển đổi đã thử

Chọn hướng (a): bản chuyển đổi 2.1.31 là một EXE dùng protocol 1 để client và
updater nguyên bản 2.1.30 nhận được. Khi chạy, bản chuyển đổi xác thực gói
`onedir/SoftIP.zip` bằng manifest protocol 2, cùng khóa Ed25519 và SHA-256. Sau
khi giao dịch cũ xác nhận khởi động xong, nó tự cài one-dir cùng phiên bản.
Chỉ cho phép ngoại lệ cùng phiên bản đối với bước one-file 2.1.31 sang one-dir
2.1.31. Các bản one-dir tiếp theo phải có phiên bản cao hơn.

Gói ZIP chỉ chứa SoftIP.exe và `_internal`. Có danh mục và hash từng file, chặn
đường dẫn thoát thư mục, tên trùng trên Windows, liên kết và gói giải nén quá lớn.
Updater mới giữ staging, journal và backup ở thư mục riêng cạnh thư mục cài;
giao dịch protocol 2 chỉ thay EXE và `_internal`. Chữ ký, khóa tin cậy và
`database_contract=softip-file-documents-v1` giữ nguyên.

Thử đầu cuối dùng EXE 2.1.30 thật, updater cũ được nhúng trong EXE đó và bản sao
thư mục cài hiện tại. Đã lên 2.1.31 one-dir, mở đủ 7 dịch vụ và cửa sổ, license
hợp lệ. Rollback đã mở lại 2.1.30, SHA-256 đúng bản gốc; `_internal` không còn.

**Vướng mắc bắt buộc phải dừng:** 76 file có sẵn ngoài hai đối tượng quản lý giữ
nguyên hash, nhưng số file tăng thành 78 do updater protocol 1 cũ tạo
`.softip-update-7adbc98ae17d542f.backup.exe` và `.softip-update-7adbc98ae17d542f.lock`
trong bản sao thử. Ở máy có file backup trùng tên, updater cũ có thể ghi đè backup
đó. Code gây ra việc này nằm tại `Installer.install()` và `TargetLock` trong
`app/update_install.py`. Bản chuyển đổi chỉ được chạy sau bước này nên không thể
ngăn hoặc sao lưu trước hành vi đó từ bootstrap. Cả hướng (b) nếu giao bằng
updater cũ cũng gặp vấn đề tương tự ở giao dịch đầu.

Vì vậy chưa chứng minh được đường nâng cấp đáp ứng đúng yêu cầu **không ghi đè
bất kỳ mục nào khác**. Em không tự nới yêu cầu và không triển khai thật. Cần duyệt
ngoại lệ riêng cho các file giao dịch do updater cũ quản lý, hoặc chọn cách chuẩn
bị updater khác trên máy con trước khi tiếp tục.

## Kiểm thử, phần chưa đạt và mã nguồn

Đính chính số học theo log: `Ran 77`, `errors=8`, tức 69 bài đạt, không phải 71.
Chạy nguyên bộ `unittest discover`: 77 bài được ghi nhận, 69 bài đạt; có 8 lỗi,
gồm 6 lỗi ở test/import và 2 lỗi khởi tạo lớp test. Nguyên nhân là thiếu các
fixture cũ: `softip_filing_exe_20261023/inputs.json`,
`softip_design_filing_20261024/test_design_filing.py`, các PDF D03 và dữ liệu liên
quan. Không xóa test, không đánh dấu bỏ qua và không thay mẫu giả vào chỗ mẫu gốc.

Bộ kiểm thử updater riêng sau bổ sung có **14 bài đạt**, gồm hash/chữ ký, gói
lỗi, phục hồi tại các điểm thay file, rollback cả `_internal` cũ, health check
thất bại và giết tiến trình thật rồi phục hồi từ journal.

Đối chiếu bytecode xác nhận **37 module nghiệp vụ không đổi**, và **332 tài nguyên**
giao diện/template/OCR/dịch thuật/native host giống bản 2.1.30. Đây chưa thay thế
cho việc xuất và đối chiếu sản phẩm Word ở cả năm module: bước đó **chưa hoàn tất**
khi dừng do vướng đường nâng cấp. Chưa đạt tiêu chí toàn bộ regression phải qua.

Thử lần đầu trong đường dẫn QA dài cũng gặp giới hạn 260 ký tự của Windows lúc
giải nén. Đã bổ sung kiểm tra từ chối sớm vào nguồn và thử lại migration trong
thư mục tạm ngắn. Kiểm tra từ chối sớm này **chưa được build vào EXE prototype**;
không coi gói thử hiện có là bản build cuối. Cần kiểm tra thêm phục hồi khi mất
điện đúng khoảng trống giữa hai lần đổi tên thư mục; chưa tuyên bố hỗ trợ tình
huống đó hoàn toàn tự động.

File thay đổi/tạo mới:

- `SoftIP.spec`, `SoftIPUpdater.spec`, `version_info.txt`, `app/app_version.py`:
  cấu hình COLLECT, build bootstrap/updater độc lập, version thử 2.1.31.
- `app/update_protocol.py`, `app/update_bundle.py`: định dạng gói ZIP đã ký,
  danh mục file và xác thực đường dẫn/nội dung.
- `app/update_client.py`: chọn kênh onedir, chuyển đổi, tải ZIP và bàn giao updater.
- `app/update_directory_install.py`, `app/updater_main.py`: cài thư mục, health
  check, journal và rollback; giữ installer protocol 1 để tương thích.
- `app/update_runtime/SoftIPUpdater.exe`: binary updater thử được build lại.
- `tools/build_onedir.ps1`, `tools/package_onedir_release.py`: build có kiểm tra
  dependency và tạo bộ chờ duyệt bằng khóa ký hiện có.
- `test_bundle_protocol.py`, `test_directory_install.py`: các test mới.
- `docs/onedir-2131-plan.md`, báo cáo này; các script và log thử trong
  `qa/onedir_2131`.

Nhánh riêng: `feature/onedir-2131`. Chưa merge, chưa gắn tag phát hành. Bản 2.1.30
đang cài và file trên share thật vẫn cùng SHA-256 đã nêu. Thời gian ghi file
license thật vẫn trước lúc bắt đầu phiên thử; mã license không đổi.

Quay lại nguồn 2.1.30 bằng nhánh `fix/invitation-design-grant-fee`, đồng thời phục
hồi binary updater nguồn từ `qa/onedir_2131/original-updater-2.1.30.exe`. Có bản
chụp source trước sửa tại `qa/onedir_2131/source_2130.zip`. Không cần rollback máy
thật vì chưa cài hoặc phát hành bản thử lên đó.

Bằng chứng: `source_gate.json`, `baseline_startup.json`, `onedir_startup.json`,
`regression.log`, `update_tests_final.log`, `migration_before.json`,
`migration_result.json`, `final_audit.json` trong `qa/onedir_2131`.

Các thư mục build và hai bản sao thử chiếm tổng dung lượng logic 8.030.498.597
byte. Đã lập danh sách 12 đường dẫn tại `qa/onedir_2131/own_cleanup_plan.json`,
kiểm tra chúng thuộc vùng thử và không có tiến trình app đang chạy. Tuy nhiên,
thao tác xóa bị hệ thống duyệt tự động từ chối với thông báo `blocked by policy`,
không có lý do chi tiết. **Chưa xóa các thư mục này.** Danh sách chỉ gồm dữ liệu
build và bản sao vừa tạo, không có thư mục cài thật hoặc share thật.
