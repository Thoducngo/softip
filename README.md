# SoftIP

Phần mềm hỗ trợ soạn thảo hồ sơ sở hữu trí tuệ của HAVIP Intellectual Property Co., Ltd — bốn module Filing, Publication, Invitation và Granting mở trực tiếp từ màn hình chính.

## Bản chính thức hiện tại: 2.2.0

- Phát hành 19/11/2026, dạng one-dir (PyInstaller), updater protocol 2
- Gói cài đặt `SoftIP.zip` (271.421.355 byte, SHA256 `35c563be3ac8fb0f7dc107b75a8e6d1dd90df6d5ec5296f5c2c03d72e79fd117`) nằm ở mục **Releases**, tag `v2.2.0`
- Regression: 124/124 đạt; đối chiếu Word 5 module đạt như bản 2.1.31

## Ghi chú về lịch sử repo

Repo này được đẩy lên GitHub ngày 19/11/2026 từ repo gốc trên máy phát triển (nhánh `feature/home-launcher-220`).

- Commit phát hành 2.2.0 trong repo gốc là `4e8063a127d1894ad6890172af817037ee1f9719` (xem `package.json` của gói phát hành trong Release).
- Khi đẩy lên GitHub, tệp `app/app.rar` (132 MB — bản nén sao lưu thư mục `app`, nội dung đã có đầy đủ dạng từng tệp trong repo) bị loại khỏi lịch sử vì GitHub giới hạn 100 MB/tệp. Vì vậy hash các commit trên GitHub khác hash trong repo gốc; nội dung mã nguồn giữ nguyên. Repo gốc nguyên vẹn vẫn lưu tại máy phát triển và bản sao lưu của Muse.

**Repo phải giữ Private** — mã nguồn chứa cơ chế license/kích hoạt nội bộ.
