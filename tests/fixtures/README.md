# Bộ mẫu hồi quy SoftIP

Fixture chạy hoàn toàn từ thư mục này, không cần thư mục work cũ, NAS hoặc Drive.
`fixture_support.py` chuyển các đường dẫn tương đối trong inputs.json thành đường
dẫn của checkout hiện tại. Không sửa thuật toán app hoặc template để dựng fixture.

`PROVENANCE.json` ghi nguồn và SHA-256 từng PDF/tệp gốc. `inputs.json` được dựng
lại từ chín PDF Filing gốc trên Desktop/template. Dữ liệu kỳ vọng kiểu dáng được
đọc từ trang 1 và trang bổ sung của 00428, 02879, 02882; các nhãn đã xác minh được
ghi trong test_design_filing.py. Dữ liệu kỳ vọng thông báo lấy từ nhãn in trong
bảy PDF gốc, độc lập với invitation_core; xem EXPECTED_PROVENANCE.json.

PDF 62175, các tệp annex thử và user-title.txt được tải từ bản sao nguồn 2.1.9
trên Google Drive. Ảnh scan PDF, PDF 61864, PDF công bố 05840 và raw OCR của bằng
kiểu dáng được khôi phục từ các kết quả QA còn giữ trong repo cũ.

Tra cứu hai tên fixture trên Drive không có kết quả. Gói RAR nguồn 553.849.276
byte không tải được qua connector vì giới hạn 268.435.456 byte. GitHub API công
khai không tìm thấy softip-chatgpt; không có đường dẫn/quyền repo riêng để khôi
phục từ đó. Các oracle dựng lại được ghi rõ, không gọi là nguyên bản khôi phục.
