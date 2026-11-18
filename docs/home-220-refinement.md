# SoftIP 2.2.0 — tinh chỉnh bố cục trang chủ

Đã mở rộng vùng làm việc và đưa nội dung lên cao hơn để giảm khoảng trống
trên màn hình lớn. Giữ bố cục A hai hàng, hai cột cùng bốn chức năng cũ.

- Bộ chọn loại hồ sơ thành một hàng riêng, có nhãn và trạng thái chọn rõ.
- Tiêu đề, biểu tượng và mô tả dễ đọc hơn; các ô có kích thước đồng đều,
  khoảng cách rộng hơn, viền và bóng nhẹ, nút mũi tên thống nhất.
- Kiểu sáng/tối, hover và focus bàn phím được đồng bộ.
- Màn hình thấp dùng khoảng cách và chiều cao ô gọn hơn để giữ đủ bốn ô.

## Phạm vi và kiểm tra

Chỉ sửa mã sản phẩm ở `app/ui/home-launcher.css`, commit `6bbf58f`.
Không đổi HTML, JavaScript, ID, iframe, Python, template, license hay updater.

Đã kiểm tra trên backend nguồn, rồi lặp lại với backend của EXE thực:

- 12/12 đường điều hướng đạt; giữ dữ liệu chưa lưu và không nạp lại iframe.
- Đọc PDF, tự chuyển loại hồ sơ theo số đơn và giữ ảnh xem trước đều đạt.
- Sáng/tối, 1366 × 768, 1920 × 1080, 1093 × 615, 768 × 900 đạt.
- Ảnh bố cục cuối tại 1664 × 936 được chụp từ backend của EXE thực.
- Enter mở Filing / về trang chủ, Space chọn loại hồ sơ, focus rõ; không có
  lỗi JavaScript hoặc cảnh báo/lỗi console trong lượt kiểm tra tương tác.
- Cửa sổ WebView2 thật của bản thử đã mở, 7 dịch vụ sẵn sàng, license hợp lệ.

Các lượt kiểm tra giao diện dùng Chromium riêng; không điều khiển chuột của
anh. Chưa kiểm tra trên máy con thứ hai hoặc thay đổi DPI thật của Windows.

## Bản thử hiện có

Đã cập nhật tài nguyên CSS ngay trong `SoftIP_2.2.0_Thu`, không tạo thêm một
bộ cài lớn. Bản one-dir vẫn có 2.269 file; dung lượng tăng 851 byte, thành
552.203.584 byte. Inventory đã được tạo lại và xác minh toàn bộ cây file.

Chỉ hai file trong gói thay hash: `_internal/ui/home-launcher.css` và
`_internal/softip-bundle.json`. EXE, thư viện, tài nguyên xử lý tài liệu và
template giữ nguyên hash so với bản thử trước; vì vậy không chạy lại toàn
bộ unittest hoặc xuất lại Word chỉ cho thay đổi CSS này. Kết quả Word và
124 unittest của lượt trước được giữ làm bằng chứng trước tinh chỉnh.

EXE SHA-256:
`7a254202783aa9f7430d650be616cef25e85e719b3e0be659b00a692f87675fd`

Đã mở thêm cửa sổ bản thử có bố cục mới, không đóng các cửa sổ đang làm việc.
Anh có thể mở lại bằng `Chay_thu_SoftIP_2.2.0.cmd`. Bản 2.1.31 đang cài và
kênh SoftIP-Update thật không đổi; chưa phát hành 2.2.0.

## Rollback

Nguồn: revert commit `6bbf58f`; bản CSS trước sửa có trong
`qa/home220_refine/before_css.zip`. Để khôi phục bản thử, dùng CSS trước sửa
và tạo lại inventory tương ứng. Không cần rollback bản cài thật.

Bằng chứng mới nằm ở `Evidence/Refinement`: ảnh sáng/tối, kiểm tra bàn phím,
log điều hướng, xác minh cửa sổ WebView2 và bản kiểm kê thay đổi của gói.
