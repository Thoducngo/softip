# SoftIP 2.2.0 — trang chủ mẫu A ban đầu

Đã áp dụng đúng mẫu A ban đầu: bốn ô Filing / Publication / Invitation /
Granting dạng 2 × 2, biểu tượng bên trái, chọn loại hồ sơ ngay phía trên. Mỗi ô
mở thẳng module hiện có. Nút **Màn hình chính** đưa về bốn ô mà không nạp lại
iframe hoặc xóa dữ liệu đang nhập trong cùng phiên làm việc.

## Phạm vi thay đổi

- `app/ui/focus-dashboard.html`: đưa bốn nút hiện có thành ô trên trang chủ,
  thêm nút trở về, giữ đủ 12 iframe và kiểm tra nguồn/origin của postMessage.
  Chỉ bổ sung trạng thái hiển thị; các URL, tham số loại hồ sơ, lệnh workflow và
  dữ liệu giao tiếp với module giữ nguyên. Kết quả đọc PDF trong nền được giữ
  mà không tự kéo người dùng khỏi trang chủ.
- `app/ui/home-launcher.css`: định dạng riêng cho trang chủ, sáng/tối, focus và
  màn hình nhỏ. Tách lớp ô chức năng khỏi lớp CSS tab cũ để tránh ghi đè kiểu nút.
- `app/branding.py`: nạp CSS mới **chỉ cho dashboard**.
- `app/app_version.py`, `version_info.txt`: đặt phiên bản Python và Windows PE
  thành **2.2.0**. Không dùng số thấp hơn 2.1.31 cho updater.

Không sửa Python xử lý Word/PDF, OCR, dịch, phí, template, license hoặc updater.
So frozen code với 2.1.31: 45 module Python đã kiểm tra, chỉ `branding` và
`app_version` khác; 43 module còn lại giữ nguyên. Các thư viện, template, model,
module UI nhúng và binary updater giữ nguyên byte. `base_library.zip` thay hash
đóng gói nhưng các thành viên và bytecode thư viện bên trong tương đương.

## Kiểm thử

- `unittest discover`: **124 bài, 124 đạt, 0 lỗi / thất bại / bỏ qua**, 93,005 giây.
- Trên backend thật với profile thử riêng, sau đó lặp lại với EXE đóng gói:
  đủ **12/12** đường điều hướng (4 chức năng × 3 loại hồ sơ), dữ liệu chưa lưu
  giữ nguyên, iframe không bị nạp lại khi về trang chủ và quay lại module.
- Chọn hồ sơ 2-2026-00536 từ màn hình Filing kiểu dáng: quy tắc số đơn cũ vẫn
  chuyển đúng sang GPHI và giữ dữ liệu đã đọc. Trở về trang chủ lúc đang đọc
  vẫn giữ được kết quả, lựa chọn loại hồ sơ và hình xem trước PDF.
- Sáng/tối truyền tiếp đến các iframe đã mở; kiểm tra tương phản chữ trên ô,
  icon và thẻ không bị CSS tab cũ che. Không có lỗi JavaScript trong lượt kiểm tra.
- Kiểm tra 1366 × 768, 1920 × 1080, 1093 × 615 và 768 × 900 trong Chromium.
  EXE đã mở được cửa sổ WebView2 thật, 7 dịch vụ sẵn sàng và license hợp lệ.
  Chưa kiểm thử trực tiếp trên máy con thứ hai hoặc mọi cấu hình Windows DPI.

## Đối chiếu Word 2.1.31 → 2.2.0

Dùng cùng PDF và cùng dữ liệu biểu mẫu; hai bản EXE thực xuất **10 file mỗi
phiên bản**, qua Filing, Filing kiểu dáng, Publication, Invitation và Granting.

| Module | Kết quả |
|---|---|
| Filing / 2-2026-00536 | Tờ khai DOCX khớp XML chính, quan hệ và hash ảnh. Report DOC giữ nguyên chữ và ảnh; bản DOCX phân tích khác các ID Word tự tạo. |
| Filing kiểu dáng / 3-2026-00428 | Cả hai đầu ra khớp ba nhóm nội dung so sánh. |
| Publication / 1-2026-03055 | Cả hai đầu ra khớp ba nhóm nội dung so sánh. |
| Invitation / 1-2023-09060 | Report khớp; thông báo tiếng Anh chỉ khác ID quan hệ của QR. Chữ, vị trí/cấu trúc và hash ảnh khớp. |
| Granting / 58774 | Cả hai đầu ra khớp ba nhóm nội dung so sánh. |

Tổng cộng **8/9 DOCX gốc khớp** XML chính, quan hệ và hash ảnh; DOCX Invitation
khác mã QR ngẫu nhiên đã có từ trước. Report Filing dạng DOC được giữ nguyên
file gốc và chuyển thành bản phân tích riêng bằng Word, có khác ID nội bộ.
Không loại bỏ các khác biệt này khỏi kết quả nghiêm ngặt hoặc kết luận mọi file
giống nhau từng byte. Nội dung chữ và hash ảnh khớp ở cả 10 đầu ra trong bộ thử.
Chi tiết trong `Evidence/word_results.json`, hai bộ file tại `Evidence/Word`.

## Bản chạy và rollback

Bản one-dir sau tinh chỉnh có **2.269 file, 552.203.584 byte**. Giữ nguyên cả thư mục `SoftIP`
và `_internal`. Mở bằng `Chay_thu_SoftIP_2.2.0.cmd`: script tạo profile thử
riêng, dùng cache license hợp lệ của chính máy đó và giữ nguyên kiểm tra license.
Không đóng app đang dùng, không ghi đè cài đặt chính hoặc cấu hình cập nhật thật.

Đây là bản 2.2.0 đã áp dụng giao diện thật để kiểm tra trước khi phát hành.
Kênh SoftIP-Update thật và bản đang cài vẫn là 2.1.31; phiên này chưa phát hành
2.2.0 hoặc cài đè lên bản đang làm việc.

Nguồn ở nhánh `feature/home-launcher-220`; thay đổi UI tại commit `0746213`.
Rollback nguồn bằng `git revert 0746213` sau khi xử lý/lưu thay đổi đang làm;
bản nguồn trước sửa còn trong `qa/home220/ui_before_2131.zip`. Không cần rollback
máy thật vì chưa thay bản cài. Vùng QA cũ và các dữ liệu người dùng không bị dọn.

Theo phản hồi tiếp theo của anh, bố cục trang chủ đã được mở rộng và đưa lên
cao hơn; bộ chọn loại hồ sơ thành một hàng riêng. Phần bổ sung chỉ sửa
`home-launcher.css` tại commit `6bbf58f`; EXE và các tài nguyên nghiệp vụ giữ
nguyên hash. Xem `home-220-refinement.md` và `Evidence/Refinement` để biết kết
quả kiểm tra mới. Các log regression và Word phía trên thuộc lượt kiểm tra
2.2.0 trước tinh chỉnh CSS; không tính chúng là các lượt vừa chạy lại.
