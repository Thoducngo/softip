# Chuẩn bị chuyển SoftIP 2.1.30 sang 2.1.31 one-dir

**Tài liệu cho bộ chờ duyệt. Chưa được thực hiện trên máy thật hoặc share thật.**

Sau khi anh duyệt phát hành, admin phải thực hiện bước chuẩn bị trên **từng máy
con**, trước khi người dùng bấm cập nhật. Biên bản gắn với đúng đường dẫn cài,
đúng gói đã ký và đúng tài khoản Windows; không dùng biên bản của máy khác.

## Thứ tự thao tác sau khi được duyệt

1. Đăng nhập vào **tài khoản Windows đang dùng SoftIP trên máy con**. Admin thao
   tác trong phiên này. Không chạy bằng một tài khoản quản trị khác: kho lưu trữ
   và biên bản nằm trong `%LOCALAPPDATA%` của người chạy công cụ.
2. Lưu công việc, đợi tác vụ hoàn tất rồi đóng SoftIP và các cửa sổ updater.
3. Chạy `Tools\Prepare-OnedirTransition.exe` trong bộ phát hành đã được duyệt.
   Chọn **SoftIP.exe 2.1.30 đang cài trên chính máy con**. Tiếp theo, chọn
   **Update\version.json ở cấp gốc của bộ chuyển đổi 2.1.31**, cùng thư mục với
   EXE chuyển đổi và chữ ký `version.json.sig`; không chọn manifest con
   `Update\onedir\version.json`.
4. Công cụ xác minh chữ ký và payload trước, suy ra đúng hai tên file giao dịch
   cũ, kiểm tra tiến trình/journal. Nếu có trùng tên, công cụ dời nguyên vẹn sang
   `%LOCALAPPDATA%\SoftIP\UpdateReleaseBackups\OnedirTransition_2.1.31_<UTC>_<mã>\before\`.
   Nếu không có, log ghi **“không trùng tên”**. Công cụ chuẩn bị không xóa file.
5. Chỉ tiếp tục khi nhận thông báo **“Đã chuẩn bị xong”**. Giữ lại kho lưu trữ,
   `transition.log.jsonl` và biên bản trong `%LOCALAPPDATA%\SoftIP\Updates`.
   Khi công cụ báo có giao dịch dở dang hoặc file đang dùng, dừng tại đây và
   phục hồi giao dịch đó; không tự xóa lock, journal hay backup.
6. Mở lại SoftIP 2.1.30 bằng tài khoản trên, rồi bấm cập nhật qua kênh đã được
   duyệt. Không xử lý tài liệu mới trong khoảng chuyển đổi. Updater cũ cài bản
   chuyển đổi; bản chuyển đổi xác minh gói one-dir rồi bàn giao updater bên ngoài.
7. Sau khi đủ bảy dịch vụ và cửa sổ mới sẵn sàng, updater dời backup protocol 1
   vừa tạo sang **cùng kho**, mục `protocol1-created`, xóa đúng lock mới nếu
   không bị giữ và ghi log. Backup/lock có sẵn trước đó vẫn nằm riêng ở `before`.
8. Kiểm tra phiên bản 2.1.31, mở hồ sơ và xuất một tài liệu kiểm tra. Lặp lại đủ
   các bước trên ở máy con còn lại; giữ bản dự phòng cho tới khi nghiệm thu.

Ví dụ dùng dòng lệnh, sau khi đã được duyệt (thay đường dẫn bằng đường dẫn thật):

```powershell
.\Prepare-OnedirTransition.exe --target "C:\Users\<user>\Documents\SoftIP\SoftIP.exe" --manifest "C:\<bo-da-duyet>\Update\version.json"
```

Không hardcode phần mã trong tên `.softip-update-<mã>`: updater protocol 1 thực
tế băm đường dẫn EXE chuẩn hóa, không lấy mã từ manifest. Công cụ dùng lại đúng
thuật toán đó và ràng buộc biên bản với SHA-256 manifest/gói đã ký.

## Phục hồi nếu bị ngắt giữa hai lần đổi tên `_internal`

Đã thử giết tiến trình đúng lúc `_internal` cũ đã nằm trong backup, còn thư mục
mới chưa được đặt vào. Khi đó EXE one-dir có thể không tự mở được vì thiếu runtime.
**Đường phục hồi đã kiểm chứng là chạy công cụ bên ngoài bằng tay**, không phải
cam kết tự phục hồi khi mất điện vật lý.

1. Không chép, xóa hoặc sửa `_internal`, thư mục `.softip-update2-<mã>` cạnh thư
   mục cài, journal hoặc backup. Đợi updater thoát; nếu giao dịch còn chạy, không
   chạy thêm updater.
2. Trong cùng tài khoản Windows, chạy công cụ độc lập:

```powershell
.\Prepare-OnedirTransition.exe --recover --target "C:\Users\<user>\Documents\SoftIP\SoftIP.exe"
```

3. Công cụ đọc journal, kiểm tra hash và phục hồi EXE/thư viện cũ, rồi mở lại
   SoftIP. Nếu journal/backup bị thiếu hoặc hash sai, công cụ sẽ từ chối; giữ
   nguyên hiện trạng để kiểm tra, không ép ghi đè.

Tùy chọn `--result "C:\<duong-dan-ngan>\ket-qua-moi.json"` dùng khi cần log
JSON; phải chọn tên chưa tồn tại. Công cụ không ghi đè tệp kết quả có sẵn.

## Quay về 2.1.30 trong đợt chuyển đổi đã được kiểm chứng

Đóng SoftIP, dùng updater ngoài bộ cài trong cùng tài khoản:

```powershell
.\SoftIPUpdater.exe --rollback-bundle "C:\Users\<user>\Documents\SoftIP\SoftIP.exe" --original
```

Lệnh dùng backup gốc được ghi nhận trong giao dịch chuyển đổi này. Không phải
lệnh hạ cấp tùy ý cho các bản tương lai. Hash EXE 2.1.30 dự kiến:
`d8d4339d127e4edf3b6e0bb2c6f4d83c5c468fb08a26cb11091146d56ec279d2`.

Không dùng bản ZIP one-dir để chép đè thủ công lên thư mục cài hỗn hợp. Khi công
cụ báo đường dẫn quá dài, chọn vị trí cài ngắn hơn trong kế hoạch đã được duyệt;
không tắt kiểm tra đường dẫn để ép cài.
