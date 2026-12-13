# Phát hành Petit-Planet-Counter v1.0

## Tạo bản Windows để chia sẻ

1. Đưa nội dung thư mục này vào thư mục gốc của kho GitHub công khai. Dùng Git để giữ cả tệp ẩn `.github/workflows/windows.yml`. Tệp `START.bat` phải nằm ngay ở gốc kho.
2. Chọn **Actions → Windows release → Run workflow** trên nhánh chính. Bước này cần quyền ghi Releases. Quy trình lấy tên kho hiện tại, tạo số bản dựng tăng dần và đóng gói trên Windows x64. Giữ tên workflow để duy trì chuỗi số bản dựng.
3. Quy trình mở thử cửa sổ chính, chế độ thu gọn và cửa sổ kho. Khi kiểm tra thành công, GitHub tạo bản nháp trong **Releases**. Tải EXE từ bản nháp và thử trên máy Windows với game. Kiểm tra đếm cá, bọ, hải sản, bỏ lượt nhặt F, đọc kho và mở lại dữ liệu đã lưu.
4. Khi muốn công khai, giữ tên tài sản `Petit-Planet-Counter.exe` và thẻ `build-N` do quy trình tạo. Chọn **Set as the latest release** rồi **Publish release**. Gửi người dùng tệp EXE, hướng dẫn và tệp LICENSE.
5. Để phát hành bản sửa tiếp theo, lặp lại từ bước 2 sau khi đưa thay đổi vào kho. Người dùng chọn **Kiểm tra cập nhật** và xác nhận để ứng dụng tự tải và cài. Tên phiên bản vẫn là v1.0 cho đến khi chủ ứng dụng yêu cầu đổi.

## Kiểm tra cập nhật thực tế

Dùng một bản dựng trước trong thư mục có quyền ghi và lưu thử số đếm. Phát hành bản dựng cao hơn trong cùng kho. Kiểm tra tên kho hiển thị, chấp thuận cập nhật, xác nhận ứng dụng mở lại với số bản dựng mới và dữ liệu cũ. Kiểm tra lần nữa để xác nhận ứng dụng báo đã mới nhất. Kênh này dùng HTTPS và mã băm của tài sản trên GitHub. Quyền phát hành của kho quyết định ai có thể cung cấp bản cập nhật.

## Tạo EXE tại máy

Đặt REPOSITORY trong channel.py thành tên kho theo dạng chủ-kho/tên-kho nếu đã có kho phát hành. Chạy TAO-EXE.bat trên Windows với Python 3.12. Tệp EXE được tạo trong dist. Khi dùng bản dựng thủ công, giữ số BUILD thấp hơn bản phát hành tiếp theo trên GitHub.
