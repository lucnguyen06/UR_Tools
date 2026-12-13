import os
import json
from core.events import Signal
from core.adb_fastboot import load_config, save_config

TRANSLATIONS = {
    "Home": {
        "vi": "Trang chủ"
    },
    "Terminal": {
        "vi": "Terminal"
    },
    "Scrcpy": {
        "vi": "Trình chiếu"
    },
    "Drivers": {
        "vi": "Cài Driver"
    },
    "Settings": {
        "vi": "Cài đặt"
    },
    "Dashboard": {
        "vi": "Bảng điều khiển"
    },
    "1. Select ROM Config (.install/.json)": {
        "vi": "1. Chọn file cấu hình ROM (.install/.json)"
    },
    "Select Config File": {
        "vi": "Chọn file cấu hình"
    },
    "Re-select Config File": {
        "vi": "Chọn lại file cấu hình"
    },
    "2. Flash Options": {
        "vi": "2. Tùy chọn Flash"
    },
    "Wipe Data (Clean Flash)": {
        "vi": "Xóa sạch dữ liệu (Clean Flash)"
    },
    "Fix Fake Lock State": {
        "vi": "Fix Fake Lock State"
    },
    "Fix FastbootD": {
        "vi": "Fix FastbootD"
    },
    "Quick Reboot": {
        "vi": "Khởi động nhanh"
    },
    "System": {
        "vi": "Hệ thống"
    },
    "Bootloader": {
        "vi": "Bootloader"
    },
    "Recovery": {
        "vi": "Recovery"
    },
    "Fastbootd": {
        "vi": "Fastbootd"
    },
    "Start Flash ROM": {
        "vi": "Bắt đầu Flash ROM"
    },
    "Cancel": {
        "vi": "Hủy"
    },
    "Flash Process": {
        "vi": "Tiến trình Flash"
    },
    "Log": {
        "vi": "Nhật ký (Log)"
    },
    "Copy Log": {
        "vi": "Copy Log"
    },
    "Clear Log": {
        "vi": "Xóa Log"
    },
    "Export Log": {
        "vi": "Xuất Log"
    },
    "Device disconnected": {
        "vi": "Chưa phát hiện thiết bị"
    },
    "Connect Android device via USB cable.": {
        "vi": "Kết nối điện thoại Android qua cáp USB."
    },
    "Connected": {
        "vi": "Đã kết nối"
    },
    "Status": {
        "vi": "Trạng thái"
    },
    "No configuration file selected.": {
        "vi": "Chưa chọn file cấu hình ROM."
    },
    "Error": {
        "vi": "Lỗi"
    },
    "No firmware/system files found in ROM directories. Please check the config file.": {
        "vi": "Không tìm thấy file firmware/system nào trong các thư mục ROM. Kiểm tra lại đường dẫn trong file cấu hình."
    },
    "ADB/Fastboot not configured. Go to Settings to setup.": {
        "vi": "ADB/Fastboot chưa cấu hình. Vào Cài đặt để thiết lập."
    },
    "No device connected.": {
        "vi": "Không có thiết bị nào được kết nối."
    },
    "Bootloader is locked! Please unlock bootloader before flashing.": {
        "vi": "Bootloader đang bị khóa! Vui lòng unlock bootloader trước khi flash ROM."
    },
    "Unlock Bootloader": {
        "vi": "Unlock Bootloader"
    },
    "Bootloader is locked. Do you want to unlock it before flashing?\n\nNote: Unlocking will wipe all data on your device.": {
        "vi": "Bootloader đang bị khóa. Bạn có muốn mở khóa (Unlock Bootloader) trước khi Flash không?\n\nLưu ý: Quá trình mở khóa sẽ xóa toàn bộ dữ liệu trên thiết bị."
    },
    "Unlock": {
        "vi": "Mở khóa"
    },
    "Device info mismatch!": {
        "vi": "Thông tin thiết bị không trùng khớp!"
    },
    "Device": {
        "vi": "Thiết bị"
    },
    "ROM": {
        "vi": "Thông tin ROM"
    },
    "WARNING: Device codename ({0}) does not match ROM ({1}).\nPlease double check before flashing!\n\n": {
        "vi": "⚠ CẢNH BÁO: Codename thiết bị ({0}) không khớp với ROM ({1}).\nHãy kiểm tra kỹ file trước khi flash!\n\n"
    },
    "Device is in {0} mode (ADB).\nIt will automatically reboot to Bootloader to flash.\n\n": {
        "vi": "Thiết bị đang ở chế độ {0} (ADB).\nSẽ tự động reboot vào Bootloader để flash.\n\n"
    },
    "Flashing ROM will overwrite your current OS.": {
        "vi": "Flash ROM sẽ ghi đè hệ điều hành hiện tại."
    },
    "\n\n⚠ CLEAN FLASH: All data will be wiped!": {
        "vi": "\n\n⚠ CLEAN FLASH: Toàn bộ dữ liệu sẽ bị xóa sạch!"
    },
    "\n\nWill flash {0} partitions.\nContinue?": {
        "vi": "\n\nSẽ flash {0} phân vùng.\nTiếp tục?"
    },
    "Confirm Flash ROM": {
        "vi": "Xác nhận Flash ROM"
    },
    "Flash": {
        "vi": "Flash"
    },
    "Rebooting device to Bootloader...": {
        "vi": "🔄 Đang reboot thiết bị vào Bootloader..."
    },
    "Cannot reboot": {
        "vi": "Không thể reboot"
    },
    "Device entered Bootloader.": {
        "vi": "✔ Thiết bị đã vào Bootloader."
    },
    "Unlocking Bootloader": {
        "vi": "Đang mở khóa Bootloader"
    },
    "Please look at your phone screen:\n- Use VOLUME buttons to select 'UNLOCK THE BOOTLOADER'.\n- Press POWER button to confirm.": {
        "vi": "Vui lòng nhìn vào màn hình điện thoại:\n- Dùng phím GIẢM hoặc TĂNG âm lượng để chọn 'UNLOCK THE BOOTLOADER'.\n- Nhấn nút NGUỒN để xác nhận."
    },
    "Waiting for unlock confirmation on phone...": {
        "vi": "⏳ Đang chờ xác nhận mở khóa trên điện thoại..."
    },
    "Unlock successful": {
        "vi": "Mở khóa thành công"
    },
    "Device unlocked and reconnected.\nDo you want to flash ROM now?": {
        "vi": "Thiết bị đã được mở khóa và kết nối lại.\nBạn có muốn Flash ROM ngay không?"
    },
    "Yes, Flash ROM": {
        "vi": "Có, Flash ROM"
    },
    "Unlock Error": {
        "vi": "Lỗi Unlock"
    },
    "Device entered {0} successfully!": {
        "vi": "✔ Thiết bị đã chuyển về {0} thành công!"
    },
    "Start Flash": {
        "vi": "Bắt đầu Flash"
    },
    "Device successfully entered {0}.\n\nStart flashing ROM?": {
        "vi": "Thiết bị đã chuyển về {0} thành công.\n\nBắt đầu quá trình flash ROM?"
    },
    "Bootloader Required": {
        "vi": "Yêu cầu Bootloader"
    },
    "Device is in FastbootD (Userspace).\n\nFor Xiaomi/others, please boot to Bootloader for safe flashing.": {
        "vi": "Thiết bị đang ở chế độ FastbootD (Userspace).\n\nĐối với Xiaomi/các dòng máy khác, vui lòng đưa máy về Bootloader để flash an toàn."
    },
    "Reboot to Bootloader": {
        "vi": "Khởi động lại vào Bootloader"
    },
    "You checked Fix options. For OPLUS, please boot to Bootloader to perform these fixes safely.": {
        "vi": "Bạn đã chọn các tuỳ chọn Fix. Đối với OPLUS, vui lòng đưa máy về Bootloader để thực hiện các Fix này an toàn."
    },
    "FastbootD Required": {
        "vi": "Yêu cầu FastbootD"
    },
    "Device is in Bootloader.\n\nFor OPLUS (without Fixes), please boot to FastbootD (Userspace) for safe flashing.": {
        "vi": "Thiết bị đang ở chế độ Bootloader.\n\nĐối với OPLUS (không Fix), vui lòng đưa máy về FastbootD (Userspace) để flash an toàn."
    },
    "Reboot to FastbootD": {
        "vi": "Khởi động lại vào FastbootD"
    },
    "Rebooting to FastbootD...": {
        "vi": "🔄 Đang reboot thiết bị về FastbootD..."
    },
    "Select ROM Config File": {
        "vi": "Chọn file cấu hình ROM"
    },
    "Config File Error": {
        "vi": "Lỗi đọc file cấu hình"
    },
    "Copied": {
        "vi": "Đã copy"
    },
    "Empty": {
        "vi": "Trống"
    },
    "No log content.": {
        "vi": "Chưa có nội dung log."
    },
    "Saved": {
        "vi": "Đã lưu"
    },
    "Scrcpy - Screen Mirroring": {
        "vi": "Scrcpy - Trình chiếu màn hình"
    },
    "Scrcpy found: {0}": {
        "vi": "Đã tìm thấy Scrcpy: {0}"
    },
    "Scrcpy not found.\n\nPlease download scrcpy and extract it to 'scrcpy/' in the app directory,\nor install scrcpy to system PATH.": {
        "vi": "Không tìm thấy Scrcpy.\n\nHãy tải scrcpy và giải nén vào thư mục 'scrcpy/' trong thư mục ứng dụng,\nhoặc cài scrcpy vào PATH hệ thống."
    },
    "Open Scrcpy Download Page": {
        "vi": "Mở trang tải Scrcpy"
    },
    "Check again": {
        "vi": "Kiểm tra lại"
    },
    "Display Options": {
        "vi": "Tùy chọn hiển thị"
    },
    "Max Size:": {
        "vi": "Kích thước tối đa:"
    },
    "Default": {
        "vi": "Mặc định"
    },
    "Bitrate (Mbps):": {
        "vi": "Bitrate (Mbps):"
    },
    "Framerate (FPS):": {
        "vi": "Khung hình (FPS):"
    },
    "Keep screen on": {
        "vi": "Giữ màn hình sáng"
    },
    "Borderless": {
        "vi": "Không viền"
    },
    "Always on top": {
        "vi": "Luôn trên cùng"
    },
    "Start Scrcpy": {
        "vi": "Bắt đầu Scrcpy"
    },
    "Stop Scrcpy": {
        "vi": "Dừng Scrcpy"
    },
    "Scrcpy started.": {
        "vi": "▶ Đã bắt đầu Scrcpy."
    },
    "Please connect an Android device via ADB.": {
        "vi": "Vui lòng kết nối thiết bị Android (ADB)."
    },
    "Scrcpy exited (Code: {0})": {
        "vi": "Scrcpy kết thúc với mã {0}"
    },
    "Scrcpy stopped.": {
        "vi": "⏹ Đã dừng Scrcpy."
    },
    "Enter custom ADB or Fastboot commands, or use quick commands below:": {
        "vi": "Nhập lệnh ADB hoặc Fastboot tùy ý, hoặc chọn lệnh nhanh bên dưới:"
    },
    "Enter command (e.g., adb devices)...": {
        "vi": "Nhập lệnh (ví dụ: adb devices)..."
    },
    "Run": {
        "vi": "Chạy"
    },
    "Stop": {
        "vi": "Dừng"
    },
    "Command stopped.": {
        "vi": "⏹ Đã dừng lệnh."
    },
    "Command finished (Code: {0})": {
        "vi": "✔ Lệnh kết thúc (Mã: {0})"
    },
    "Cannot run empty command.": {
        "vi": "Không thể chạy lệnh rỗng."
    },
    "USB Driver Installation": {
        "vi": "Cài đặt USB Driver"
    },
    "Install the necessary USB drivers for your device to be recognized in ADB and Fastboot modes.": {
        "vi": "Cài đặt các USB Driver cần thiết để thiết bị của bạn được nhận diện ở chế độ ADB và Fastboot."
    },
    "Select Driver Category": {
        "vi": "Chọn danh mục Driver"
    },
    "Install": {
        "vi": "Cài đặt"
    },
    "Installed": {
        "vi": "Đã cài đặt"
    },
    "Installing {0}...": {
        "vi": "Đang cài đặt {0}..."
    },
    "Install successful!": {
        "vi": "Cài đặt thành công!"
    },
    "Installation failed (Code: {0}).": {
        "vi": "Cài đặt thất bại (Mã lỗi: {0})."
    },
    "Configure ADB and Fastboot": {
        "vi": "Cấu hình ADB và Fastboot"
    },
    "Application Settings": {
        "vi": "Cài đặt ứng dụng"
    },
    "ADB Path": {
        "vi": "Đường dẫn ADB"
    },
    "Fastboot Path": {
        "vi": "Đường dẫn Fastboot"
    },
    "Select": {
        "vi": "Chọn"
    },
    "Verify": {
        "vi": "Kiểm tra"
    },
    "Save": {
        "vi": "Lưu"
    },
    "Language": {
        "vi": "Ngôn ngữ"
    },
    "English": {
        "vi": "English"
    },
    "Vietnamese": {
        "vi": "Tiếng Việt"
    },
    "Language changed. Please restart the application for the changes to fully take effect.": {
        "vi": "Ngôn ngữ đã được thay đổi. Vui lòng khởi động lại ứng dụng để áp dụng toàn bộ."
    },
    "Settings saved successfully.": {
        "vi": "Đã lưu cấu hình thành công."
    },
    "Restart required": {
        "vi": "Yêu cầu khởi động lại"
    },
    "Success": {
        "vi": "Thành công"
    },
    "Running": {
        "vi": "Đang chạy"
    },
    "Scrcpy is not installed.": {
        "vi": "Scrcpy chưa được cài đặt."
    },
    "Scrcpy is already running. Please stop it first.": {
        "vi": "Scrcpy đang chạy. Vui lòng dừng nó trước."
    },
    "No flash steps available.": {
        "vi": "Không có bước flash nào."
    },
    "ADB/Fastboot unavailable.": {
        "vi": "ADB/Fastboot không khả dụng."
    },
    "=== STARTING FLASH ===": {
        "vi": "═══ BẮT ĐẦU FLASH ═══"
    },
    "Cancelled by user.": {
        "vi": "✖ Đã hủy bởi người dùng."
    },
    "Cancelled.": {
        "vi": "Đã hủy."
    },
    "Step {0}": {
        "vi": "Bước {0}"
    },
    "Waited {0} seconds": {
        "vi": "Đã chờ {0} giây"
    },
    "Wait cancelled": {
        "vi": "Đã hủy chờ"
    },
    "Wait error: {0}": {
        "vi": "Lỗi chờ: {0}"
    },
    "Failed (Code {0})": {
        "vi": "Thất bại (mã {0})"
    },
    "Timeout: no response, stopping flash.": {
        "vi": "Timeout: không có phản hồi, dừng flash."
    },
    "Stopped at step '{0}' (Code {1})": {
        "vi": "Dừng tại bước '{0}' (mã {1})"
    },
    "Continuing flash...": {
        "vi": "▶ Tiếp tục flash..."
    },
    "Optional step {0} failed, skipping.": {
        "vi": "Bước tuỳ chọn '{0}' lỗi, bỏ qua và tiếp tục."
    },
    "No output for {0}s, still waiting...": {
        "vi": "Không có phản hồi trong {0}s, vẫn đang chờ..."
    },
    "No output for {0}s, aborting this step.": {
        "vi": "Không có phản hồi trong {0}s, bỏ qua bước này."
    },
    "Delete leftover -cow partitions": {
        "vi": "Xoá các phân vùng -cow còn sót"
    },
    "No leftover -cow partitions found.": {
        "vi": "Không còn phân vùng -cow nào."
    },
    "Found {0} -cow partitions: {1}": {
        "vi": "Tìm thấy {0} phân vùng -cow: {1}"
    },
    "Deleted {0}": {
        "vi": "Đã xoá {0}"
    },
    "Could not delete {0}": {
        "vi": "Không xoá được {0}"
    },
    "Freed {0}/{1} -cow partitions": {
        "vi": "Đã giải phóng {0}/{1} phân vùng -cow"
    },
    "Flash in progress": {
        "vi": "Đang flash ROM"
    },
    "A ROM flash is still running.\n\nClosing the tool now will interrupt it and may brick your device.\n\nDo you really want to close?": {
        "vi": "Một ca flash ROM vẫn đang chạy.\n\nTắt tool lúc này sẽ làm gián đoạn và có thể làm hỏng máy.\n\nBạn có chắc chắn muốn tắt không?"
    },
    "Close anyway": {
        "vi": "Vẫn tắt"
    },
    "Keep flashing": {
        "vi": "Tiếp tục flash"
    },
    "Confirm once more": {
        "vi": "Xác nhận lần nữa"
    },
    "Last warning: your device is being flashed right now.\n\nConfirm again to abort the flash and close the tool.": {
        "vi": "Cảnh báo cuối: máy của bạn đang được flash.\n\nXác nhận lần nữa để huỷ ca flash và tắt tool."
    },
    "Yes, abort the flash": {
        "vi": "Đồng ý, huỷ ca flash"
    },
    "Flash failed": {
        "vi": "Flash phân vùng thất bại"
    },
    "Step '{0}' failed.\n\nDo you want to skip and continue flashing the remaining partitions?": {
        "vi": "Bước '{0}' bị lỗi.\n\nBạn có muốn bỏ qua và tiếp tục flash các phân vùng còn lại không?"
    },
    "Continue": {
        "vi": "Tiếp tục"
    },
    "Flash ROM successful! 🎉": {
        "vi": "Flash ROM thành công! 🎉"
    },
    "Flash Error": {
        "vi": "Lỗi Flash"
    },
    "Sending unlock command (fastboot flashing unlock)...": {
        "vi": "🔓 Đang gửi lệnh mở khóa (fastboot flashing unlock)..."
    },
    "Unlock command sent successfully. Device is rebooting/wiping, please wait...": {
        "vi": "✔ Lệnh mở khóa thành công. Thiết bị đang khởi động lại/xóa dữ liệu, vui lòng chờ..."
    },
    "Device reconnected in Bootloader.": {
        "vi": "✔ Đã nhận lại thiết bị ở Bootloader."
    },
    "Timeout: Device did not enter Bootloader after Unlock.": {
        "vi": "Timeout: Không tìm thấy thiết bị ở Bootloader sau khi Unlock."
    },
    "Waiting for device to enter FASTBOOT...": {
        "vi": "⏳ Đang đợi thiết bị chuyển sang FASTBOOT..."
    },
    "Device entered FASTBOOT": {
        "vi": "✔ Thiết bị đã vào FASTBOOT"
    },
    "Timeout: Device did not enter FASTBOOT in 30 seconds.": {
        "vi": "Timeout: Thiết bị không chuyển sang FASTBOOT trong 30 giây."
    },
    "Erase FRP": {
        "vi": "Xóa FRP"
    },
    "Erase Userdata": {
        "vi": "Xóa Userdata"
    },
    "Set Active A": {
        "vi": "Set Active A"
    },
    "Set Active Slot A": {
        "vi": "Kích hoạt Slot A"
    },
    "Enable DM-Verity (CDMS)": {
        "vi": "Bật DM-Verity (CDMS)"
    },
    "Flash {0}": {
        "vi": "Flash {0}"
    },
    "Flash {0} (All Slots)": {
        "vi": "Flash {0} (Tất cả Slots)"
    },
    "Flash {0}_a": {
        "vi": "Flash {0}_a"
    },
    "Flash {0}_b": {
        "vi": "Flash {0}_b"
    },
    "Fix Fake Lock: Flash vendor_boot": {
        "vi": "Fix Fake Lock: Flash vendor_boot"
    },
    "Fix FastbootD: Flash {0}": {
        "vi": "Fix FastbootD: Flash {0}"
    },
    "Initialize FastbootD (10s)": {
        "vi": "Khởi tạo FastbootD (10s)"
    },
    "Initialize Bootloader (5s)": {
        "vi": "Khởi tạo Bootloader (5s)"
    },
    "Flash modem_a": {
        "vi": "Flash modem_a"
    },
    "Flash modem_b": {
        "vi": "Flash modem_b"
    },
    "Flash vendor_boot (EDT)": {
        "vi": "Flash vendor_boot (EDT)"
    },
    "Wipe Data (-w)": {
        "vi": "Wipe Data (-w)"
    },
    "Reboot System": {
        "vi": "Khởi động lại hệ thống"
    },
    "📥 Downloading Google USB Driver...": {
        "vi": "📥 Đang tải Google USB Driver..."
    },
    "✔ Download complete.": {
        "vi": "✔ Tải xong."
    },
    "📦 Extracting...": {
        "vi": "📦 Đang giải nén..."
    },
    "No .inf file found in the downloaded driver.": {
        "vi": "Không tìm thấy file .inf trong driver tải về."
    },
    "📄 Found driver: {0}": {
        "vi": "📄 Tìm thấy driver: {0}"
    },
    "🔧 Installing driver (Admin privileges required)...": {
        "vi": "🔧 Đang cài đặt driver (yêu cầu quyền Admin)..."
    },
    "✔ Driver installed successfully!": {
        "vi": "✔ Cài đặt driver thành công!"
    },
    "Google USB Driver installed successfully.": {
        "vi": "Google USB Driver đã được cài đặt thành công."
    },
    "Unknown error": {
        "vi": "Lỗi không xác định"
    },
    "Installation might have failed: {0}": {
        "vi": "Cài đặt có thể thất bại: {0}"
    },
    "✔ Found {0} Android drivers:\n\n{1}": {
        "vi": "✔ Tìm thấy {0} driver Android:\n\n{1}"
    },
    "⚠ No Android USB drivers found. You may need to install them.": {
        "vi": "⚠ Không tìm thấy driver Android nào. Hãy cài đặt Google USB Driver."
    },
    "✖ Error checking drivers: {0}": {
        "vi": "✖ Lỗi kiểm tra: {0}"
    },
    "ℹ This USB Driver installation feature is only supported on Windows.": {
        "vi": "ℹ Tính năng cài đặt USB Driver này chỉ hỗ trợ trên hệ điều hành Windows."
    },
    "Installing": {
        "vi": "Đang cài đặt"
    },
    "Please wait.": {
        "vi": "Vui lòng đợi."
    },
    "🔍 Checking for Android drivers...": {
        "vi": "🔍 Đang kiểm tra driver Android..."
    },
    "ADB & Fastboot Version": {
        "vi": "Phiên bản ADB & Fastboot"
    },
    "Checking...": {
        "vi": "Đang kiểm tra..."
    },
    "Platform Tools Path": {
        "vi": "Đường dẫn Platform Tools"
    },
    "Not configured...": {
        "vi": "Chưa được thiết lập..."
    },
    "Download": {
        "vi": "Tải xuống"
    },
    "Auto Download Platform Tools": {
        "vi": "Tự động tải Platform Tools"
    },
    "Download latest from Google.": {
        "vi": "Tải phiên bản mới nhất từ Google."
    },
    "Ready.": {
        "vi": "Sẵn sàng."
    },
    "Theme": {
        "vi": "Giao diện"
    },
    "Select light or dark theme.": {
        "vi": "Chọn giao diện sáng hoặc tối."
    },
    "Light": {
        "vi": "Sáng"
    },
    "Dark": {
        "vi": "Tối"
    },
    "Change application language (requires restart).": {
        "vi": "Thay đổi ngôn ngữ ứng dụng (cần khởi động lại)."
    },
    "Not found. Pick path or download.": {
        "vi": "Không tìm thấy. Hãy chọn đường dẫn hoặc tải xuống."
    },
    "Downloading": {
        "vi": "Đang tải"
    },
    "Connecting...": {
        "vi": "Đang kết nối..."
    },
    "Completed!": {
        "vi": "Hoàn tất!"
    },
    "Platform Tools installed successfully.": {
        "vi": "Platform Tools đã được cài đặt thành công."
    },
    "Downloading Google USB Driver...": {
        "vi": "Đang tải Google USB Driver..."
    },
    "Extracting...": {
        "vi": "Đang giải nén..."
    },
    "Driver found: {0}": {
        "vi": "Tìm thấy driver: {0}"
    },
    "Installing driver (Admin privileges required)...": {
        "vi": "Đang cài đặt driver (yêu cầu quyền Admin)..."
    },
    "Driver installed successfully!": {
        "vi": "Cài đặt driver thành công!"
    },
    "Found {0} Android drivers:": {
        "vi": "Tìm thấy {0} driver Android:"
    },
    "No Android USB drivers found. You may need to install them.": {
        "vi": "Không tìm thấy driver Android USB nào. Bạn có thể cần cài đặt chúng."
    },
    "This USB Driver installation feature is only supported on Windows.": {
        "vi": "Tính năng cài đặt USB Driver này chỉ hỗ trợ trên Windows."
    },
    "Download at: https://github.com/Genymobile/scrcpy/releases": {
        "vi": "Tải tại: https://github.com/Genymobile/scrcpy/releases"
    },
    "Starting Scrcpy...": {
        "vi": "Đang khởi động Scrcpy..."
    },
    "Scrcpy finished.": {
        "vi": "Scrcpy đã kết thúc."
    },
    "Found!": {
        "vi": "Tìm thấy!"
    },
    "Not found": {
        "vi": "Không tìm thấy"
    },
    "Please download scrcpy and try again.": {
        "vi": "Vui lòng tải scrcpy và thử lại."
    },
    "Copy Session ID": {
        "vi": "Copy Mã Phiên"
    },
    "Copy Flash Code": {
        "vi": "Copy mã flash"
    },
    "Check error: {0}": {
        "vi": "Lỗi kiểm tra: {0}"
    },
    "Path to ROM config file (.install / .json)...": {
        "vi": "Đường dẫn tới file cấu hình ROM (.install / .json)..."
    },
    "Browse": {
        "vi": "Duyệt file"
    },
    "Brand": {
        "vi": "Thương hiệu"
    },
    "Codename": {
        "vi": "Tên mã (Codename)"
    },
    "Version": {
        "vi": "Phiên bản"
    },
    "SecurityPatch": {
        "vi": "Bản vá bảo mật"
    },
    "Type": {
        "vi": "Loại ROM"
    },
    "Developer": {
        "vi": "Nhà phát triển"
    },
    "Maintainer": {
        "vi": "Người duy trì"
    },
    "Firmware": {
        "vi": "Firmware"
    },
    "Images": {
        "vi": "Hình ảnh"
    },
    "Directory": {
        "vi": "Thư mục"
    },
    "Missing device serial or codename. Cannot proceed with flash.": {
        "vi": "Thiếu Serial hoặc Codename của thiết bị. Không thể tiến hành Flash."
    },

    # ── Chung ──
    "Scanning...": {"vi": "Đang quét..."},
    "Refresh Devices": {"vi": "Làm mới thiết bị"},
    "Select Folder": {"vi": "Chọn thư mục"},
    "Select Platform Tools Folder": {"vi": "Chọn thư mục Platform Tools"},
    "ADB & Fastboot Tools": {"vi": "Bộ công cụ ADB & Fastboot"},
    "Path: {0}": {"vi": "Đường dẫn: {0}"},
    "Failed": {"vi": "Thất bại"},
    "Command sent": {"vi": "Đã gửi lệnh"},
    "Rebooting to {0}.": {"vi": "Đang reboot vào {0}."},
    "Done": {"vi": "Hoàn tất"},
    "Error: {0}": {"vi": "Lỗi: {0}"},
    "Unknown": {"vi": "Không xác định"},
    "Confirm": {"vi": "Xác nhận"},
    "Details": {"vi": "Chi tiết"},

    # ── Cài đặt / Ngôn ngữ ──
    "Language changed successfully.": {"vi": "Đã đổi ngôn ngữ thành công."},
    "Change application language.": {"vi": "Thay đổi ngôn ngữ ứng dụng."},

    # ── Dashboard ──
    "Serial:": {"vi": "Serial:"},
    "Name:": {"vi": "Tên:"},
    "Codename:": {"vi": "Codename:"},
    "Bootloader:": {"vi": "Bootloader:"},
    "Slot:": {"vi": "Slot:"},
    "Connected ({0})": {"vi": "Đã kết nối ({0})"},
    "Serial: {0}  —  {1}: {2}": {"vi": "Serial: {0}  —  {1}: {2}"},
    "Flash Configuration": {"vi": "Cấu hình Flash"},
    "Requires Wipe Data enabled. Erases Factory Reset Protection.": {
        "vi": "Cần bật Wipe Data. Xóa Factory Reset Protection (FRP)."
    },
    "Skip LK": {"vi": "Bỏ qua LK"},
    "Skip flashing LK (Little Kernel) partitions to avoid bricking.": {
        "vi": "Bỏ qua flash phân vùng LK (Little Kernel) để tránh brick máy."
    },
    "Skip Firmware": {"vi": "Bỏ qua Firmware"},
    "Skip all images from the firmware directory.": {
        "vi": "Bỏ qua toàn bộ image trong thư mục firmware."
    },
    "Skip Preloader": {"vi": "Bỏ qua Preloader"},
    "Skip flashing preloader partitions (preloader / preloader_raw).": {
        "vi": "Bỏ qua flash phân vùng preloader (preloader / preloader_raw)."
    },
    "Skipped Preloader partition: {0}": {"vi": "⏭ Bỏ qua phân vùng preloader: {0}"},
    "Skip Modem": {"vi": "Bỏ qua Modem"},
    "Skip flashing modem partitions (modem / modemfirmware).": {
        "vi": "Bỏ qua flash phân vùng modem (modem / modemfirmware)."
    },
    "Skipped Modem partition: {0}": {"vi": "⏭ Bỏ qua phân vùng modem: {0}"},
    "Auto Reboot": {"vi": "Tự động khởi động lại"},
    "Reboot to system automatically after flashing.": {
        "vi": "Tự động khởi động vào hệ thống sau khi flash."
    },
    "No flashable images remain after applying flash options.": {
        "vi": "Không còn image nào để flash sau khi áp dụng các tùy chọn."
    },
    "Auto reboot disabled; device will stay in the current fastboot mode.": {
        "vi": "Đã tắt tự động khởi động lại; thiết bị sẽ giữ nguyên ở chế độ fastboot hiện tại."
    },
    "LK Partition Warning": {"vi": "Cảnh báo phân vùng LK"},
    "LK partition detected ({0}).\n\nFlashing LK may brick the device if the version is wrong.\n\nDo you want to flash this partition?": {
        "vi": "Phát hiện phân vùng LK ({0}).\n\nFlash LK có thể gây brick thiết bị nếu không đúng phiên bản.\n\nBạn có muốn flash phân vùng này không?"
    },
    "Flash LK": {"vi": "Flash LK"},
    "Skip": {"vi": "Bỏ qua"},
    "Skipped LK partition: {0}": {"vi": "⏭ Bỏ qua phân vùng LK: {0}"},
    "Error reading config file: {0}": {"vi": "Lỗi đọc file cấu hình: {0}"},
    "Device info mismatch!\nDevice: {0}\nROM: {1}": {
        "vi": "Thông tin thiết bị không trùng khớp!\nThiết bị: {0}\nROM: {1}"
    },
    "Device: {0}": {"vi": "Thiết bị: {0}"},
    "Codename: {0}": {"vi": "Codename: {0}"},
    "Bootloader: {0}": {"vi": "Bootloader: {0}"},
    "Slot: {0}": {"vi": "Slot: {0}"},
    "Cannot reboot to bootloader: {0}": {"vi": "Không thể reboot vào bootloader: {0}"},
    "Device entered FASTBOOT: {0}": {"vi": "✔ Thiết bị đã vào FASTBOOT: {0}"},
    "OTP verification failed or was cancelled.": {
        "vi": "✖ Xác thực OTP thất bại hoặc đã bị hủy."
    },
    "OTP verified. Starting ROM flash.": {
        "vi": "✔ Xác thực OTP thành công. Bắt đầu quá trình nạp ROM."
    },
    "Verification Error": {"vi": "Lỗi xác thực"},
    "Flash cancelled because OTP was not verified.": {
        "vi": "Quá trình Flash đã bị hủy do chưa xác thực OTP."
    },
    "Stop flashing": {"vi": "Dừng lại"},
    "Reboot": {"vi": "Khởi động lại"},
    "Initialize FastbootD": {"vi": "Khởi tạo FastbootD"},
    "Initialize Bootloader": {"vi": "Khởi tạo Bootloader"},

    # ── Terminal ──
    "Enter ADB or Fastboot commands. Example: adb devices, fastboot getvar all, adb shell getprop": {
        "vi": "Nhập lệnh ADB hoặc Fastboot. Ví dụ: adb devices, fastboot getvar all, adb shell getprop"
    },
    "ADB is not configured. Go to Settings to set it up.": {
        "vi": "✖ ADB chưa được cấu hình. Vào Cài đặt để thiết lập."
    },
    "Fastboot is not configured. Go to Settings to set it up.": {
        "vi": "✖ Fastboot chưa được cấu hình. Vào Cài đặt để thiết lập."
    },
    "Unsupported command: '{0}'. Only 'adb' and 'fastboot' are supported.": {
        "vi": "✖ Lệnh không hỗ trợ: '{0}'. Chỉ hỗ trợ 'adb' và 'fastboot'."
    },
    "Please wait for the current command to finish.": {
        "vi": "Vui lòng đợi lệnh hiện tại hoàn tất."
    },

    # ── Scrcpy ──
    "No ADB device connected. Scrcpy requires an ADB connection.": {
        "vi": "Không có thiết bị ADB nào được kết nối. Scrcpy cần kết nối ADB."
    },

    # ── Driver ──
    "Android Driver Management": {"vi": "Quản lý Driver Android"},
    "Download & Install Google USB Driver": {"vi": "Tải & Cài đặt Google USB Driver"},
    "Automatically download and install Google's USB driver so your PC can detect the device. Requires Administrator privileges.": {
        "vi": "Tự động tải về và cài đặt driver USB của Google để máy tính nhận diện thiết bị. Yêu cầu quyền Administrator."
    },
    "Check Drivers on This PC": {"vi": "Kiểm tra Driver trên máy"},
    "Check whether the system has detected the ADB/Fastboot driver.": {
        "vi": "Kiểm tra xem hệ thống đã nhận diện được driver ADB/Fastboot hay chưa."
    },

    # ── Flash worker ──
    "=== COMPLETED ===": {"vi": "═══ HOÀN TẤT ═══"},
    "Flash completed successfully!": {"vi": "Flash hoàn tất thành công!"},
    "Timeout at step '{0}'": {"vi": "Timeout tại bước '{0}'"},

    # ── Downloader ──
    "Unsupported operating system: {0}": {"vi": "Không hỗ trợ hệ điều hành: {0}"},
    "Connecting to Google server...": {"vi": "Đang kết nối tới máy chủ Google..."},
    "Downloading Platform Tools for {0} (~8MB)...": {
        "vi": "Đang tải Platform Tools cho {0} (~8MB)..."
    },
    "Download cancelled.": {"vi": "Đã hủy tải xuống."},
    "Download cancelled by user.": {"vi": "Đã hủy tải xuống bởi người dùng."},
    "Download complete! Extracting...": {"vi": "Tải thành công! Đang giải nén..."},
    "ADB & Fastboot setup complete ({0})!": {
        "vi": "Đã hoàn tất thiết lập ADB & Fastboot ({0})!"
    },
    "Download error: {0}": {"vi": "Lỗi trong quá trình tải xuống: {0}"},

    # ── OTP dialog ──
    "OTP Verification": {"vi": "Xác thực OTP"},
    "Please open the Web Dashboard to get the OTP.\n\nFlash code:": {
        "vi": "Vui lòng truy cập Web Dashboard để lấy OTP.\n\nMã flash:"
    },
    "Enter OTP code": {"vi": "Nhập mã OTP"},
    "Copied!": {"vi": "✔ Đã Copy"},
    "Server connection error: {0}": {"vi": "Lỗi kết nối tới Server: {0}"},
    "Data encryption error. Please contact Admin.": {
        "vi": "Lỗi mã hóa dữ liệu. Vui lòng liên hệ Admin."
    },
    "Please enter the OTP code.": {"vi": "Vui lòng nhập mã OTP."},
    "Verifying...": {"vi": "Đang xác thực..."},
    "Verification failed": {"vi": "Xác thực thất bại"},
    "Network error: {0}": {"vi": "Lỗi mạng: {0}"},

    # ── Dashboard (giao diện flash ROM) ──
    "Flash ROM and manage your Android device": {
        "vi": "Nạp ROM và quản lý thiết bị Android"
    },
    "Offline": {"vi": "Chưa kết nối"},
    "Android device": {"vi": "Thiết bị Android"},
    "Reboot to {0}": {"vi": "Khởi động lại vào {0}"},
    "Flash options": {"vi": "Tùy chọn nạp ROM"},
    "{0} partitions": {"vi": "{0} phân vùng"},
    "{0} partitions detected": {"vi": "Đã nhận diện {0} phân vùng"},
    "Select ROM config file": {"vi": "Chọn file cấu hình ROM"},
    "Click to browse, or drag & drop a .install file here": {
        "vi": "Bấm để chọn file, hoặc kéo thả file .install vào đây"
    },
    "Only .install config files are supported.": {
        "vi": "Chỉ hỗ trợ file cấu hình .install."
    },
    "Invalid file": {"vi": "File không hợp lệ"},
    "{0} — part {1}/{2}": {"vi": "{0} — phần {1}/{2}"},
    "Flash steps will appear here.": {"vi": "Các bước nạp ROM sẽ hiện ở đây."},
    "Waiting to start": {"vi": "Đang chờ bắt đầu"},
    "Step {0}/{1}": {"vi": "Bước {0}/{1}"},
    "Idle": {"vi": "Chờ"},
    "Flashing": {"vi": "Đang nạp"},
    "Flash completed": {"vi": "Đã nạp xong"},
    "{0} steps done": {"vi": "Hoàn tất {0} bước"},

    # ── Kéo thả file vào Terminal ──
    "Tip: drag & drop a file or path here to flash, sideload or push it.": {
        "vi": "Mẹo: kéo thả file hoặc đường dẫn vào đây để flash, sideload hoặc push."
    },
    "Dropped file": {"vi": "File vừa thả vào"},
    "Partition name (e.g. boot, vbmeta)": {"vi": "Tên phân vùng (ví dụ: boot, vbmeta)"},
    "Flash to a partition (fastboot flash)": {
        "vi": "Nạp vào một phân vùng (fastboot flash)"
    },
    "Boot temporarily, no flashing (fastboot boot)": {
        "vi": "Boot tạm thời, không ghi vào máy (fastboot boot)"
    },
    "Sideload via recovery (adb sideload)": {
        "vi": "Sideload qua Recovery (adb sideload)"
    },
    "Flash full ROM zip (fastboot update)": {
        "vi": "Nạp trọn gói ROM zip (fastboot update)"
    },
    "Install app (adb install -r)": {"vi": "Cài ứng dụng (adb install -r)"},
    "Push to device storage (adb push)": {
        "vi": "Đẩy file vào bộ nhớ máy (adb push)"
    },
    "Only put the path in the command box": {
        "vi": "Chỉ chèn đường dẫn vào ô lệnh"
    },
    "Device must be in Bootloader/Fastboot mode.": {
        "vi": "Thiết bị phải đang ở chế độ Bootloader/Fastboot."
    },
    "Device must be in Recovery → Apply update from ADB.": {
        "vi": "Thiết bị phải ở Recovery → Apply update from ADB."
    },
    "Device must be in System mode with USB debugging on.": {
        "vi": "Thiết bị phải đang ở hệ thống và đã bật gỡ lỗi USB."
    },
    "Enter the folder on the device to copy the file into.": {
        "vi": "Nhập thư mục trên máy để chép file vào."
    },
    "Destination path on device (e.g. /sdcard/Download/)": {
        "vi": "Đường dẫn đích trên máy (ví dụ: /sdcard/Download/)"
    },
    "The command is not run; you can edit it before pressing Enter.": {
        "vi": "Lệnh chưa chạy; bạn có thể sửa rồi nhấn Enter."
    },

    # ── Kiểm tra bootloader trước khi flash ──
    "Bootloader is locked": {"vi": "Bootloader đang khóa"},
    "Please unlock the bootloader before flashing ROM.": {
        "vi": "Vui lòng mở khóa bootloader (unlock) trước khi nạp ROM."
    },
    "Flash cancelled: bootloader is locked.": {
        "vi": "Đã hủy nạp ROM: bootloader đang khóa."
    },
    "Bootloader may be locked": {"vi": "Bootloader có thể đang khóa"},
    "The device reports a LOCKED bootloader (read via ADB).\n\nFlashing a locked device will fail. If you are sure it is already unlocked, reboot to Bootloader to check again and continue?": {
        "vi": "Thiết bị báo bootloader đang KHÓA (đọc qua ADB).\n\n"
              "Máy còn khóa thì nạp ROM chắc chắn thất bại. Nếu bạn chắc chắn máy đã "
              "được unlock, khởi động lại vào Bootloader để kiểm tra lại và tiếp tục?"
    },
    "Unknown bootloader state": {"vi": "Không rõ trạng thái bootloader"},
    "Could not read the bootloader lock state.\n\nFlashing only works on an unlocked bootloader. Continue anyway?": {
        "vi": "Không đọc được trạng thái khóa của bootloader.\n\n"
              "Chỉ máy đã unlock mới nạp ROM được. Vẫn tiếp tục?"
    },
    "Could not read the bootloader lock state.": {
        "vi": "Không đọc được trạng thái khóa của bootloader."
    },
    "Bootloader unlocked. Continuing.": {
        "vi": "Bootloader đã mở khóa. Tiếp tục nạp ROM."
    },

    # ── ROM Library: truy vấn Google Drive & giải nén ROM .zip ──
    "ROM Library": {"vi": "Thư viện ROM"},
    "Browse ROMs on Google Drive, download and extract .zip files": {
        "vi": "Tìm ROM trên Google Drive, tải về và giải nén file .zip"
    },
    "Google Drive": {"vi": "Google Drive"},
    "Google Drive folder link or ID": {
        "vi": "Link hoặc ID thư mục Google Drive"
    },
    "Paste a public Google Drive folder link (anyone with the link can view).": {
        "vi": "Dán link thư mục Google Drive công khai (bất kỳ ai có link đều xem được)."
    },
    "Scan ROMs": {"vi": "Quét ROM"},
    "API key (optional)": {"vi": "API key (không bắt buộc)"},
    "Optional. Helps with large folders and private links.": {
        "vi": "Không bắt buộc. Giúp xử lý thư mục lớn và link riêng tư ổn định hơn."
    },
    "Include subfolders": {"vi": "Bao gồm thư mục con"},
    "Download folder": {"vi": "Thư mục tải về"},
    "Extract .zip after download": {"vi": "Giải nén .zip sau khi tải"},
    "Open folder": {"vi": "Mở thư mục"},
    "Use in Dashboard": {"vi": "Dùng ở Bảng điều khiển"},
    "Download & Extract": {"vi": "Tải và giải nén"},
    "Local .zip ROM": {"vi": "ROM .zip trên máy"},
    "Extract a .zip ROM that is already on your computer.": {
        "vi": "Giải nén file ROM .zip đã có sẵn trên máy tính."
    },
    "Select ROM .zip and extract": {"vi": "Chọn ROM .zip và giải nén"},
    "Scanning Google Drive...": {"vi": "Đang quét Google Drive..."},
    "Found {0} ROM(s).": {"vi": "Tìm thấy {0} ROM."},
    "{0}/{1} ROM(s) match.": {"vi": "{0}/{1} ROM khớp."},
    "Filter ROMs...": {"vi": "Lọc ROM..."},
    "No .zip ROM found in this folder.": {
        "vi": "Không tìm thấy ROM .zip trong thư mục này."
    },
    "No ROM found": {"vi": "Không tìm thấy ROM"},
    "Google Drive error": {"vi": "Lỗi Google Drive"},
    "Google Drive error: {0}": {"vi": "Lỗi Google Drive: {0}"},
    "Select download folder": {"vi": "Chọn thư mục tải về"},
    "No ROM selected": {"vi": "Chưa chọn ROM"},
    "Please select a ROM first.": {"vi": "Hãy chọn một ROM trước."},
    "Select ROM .zip": {"vi": "Chọn ROM .zip"},
    "Downloading {0}...": {"vi": "Đang tải {0}..."},
    "Connecting to Google Drive...": {"vi": "Đang kết nối Google Drive..."},
    "Found ROM": {"vi": "Đã tìm thấy ROM"},
    "Downloaded {0}": {"vi": "Đã tải {0}"},
    "Extracting {0}...": {"vi": "Đang giải nén {0}..."},
    "Extracted to {0}": {"vi": "Đã giải nén vào {0}"},
    "Extracted ROM folder": {"vi": "Thư mục ROM đã giải nén"},
    "Found config: {0}": {"vi": "Tìm thấy file cấu hình: {0}"},
    "No .install config found after extraction.": {
        "vi": "Không tìm thấy file cấu hình .install sau khi giải nén."
    },
    "ROM extracted": {"vi": "Đã giải nén ROM"},
    "ROM ready": {"vi": "ROM đã sẵn sàng"},
    "Invalid Google Drive folder link.": {
        "vi": "Link thư mục Google Drive không hợp lệ."
    },
    "Google Drive connection error: {0}": {
        "vi": "Lỗi kết nối Google Drive: {0}"
    },
    "Google Drive returned invalid data.": {
        "vi": "Google Drive trả về dữ liệu không hợp lệ."
    },
    "Google Drive refused access ({0}). Check the API key and folder sharing.": {
        "vi": "Google Drive từ chối truy cập ({0}). Kiểm tra API key và quyền chia sẻ thư mục."
    },
    "Google Drive error {0}: {1}": {"vi": "Lỗi Google Drive {0}: {1}"},
    "Cannot open the Google Drive folder. Make sure it is shared publicly.": {
        "vi": "Không mở được thư mục Google Drive. Hãy chắc chắn thư mục được chia sẻ công khai."
    },
    "Blocked unsafe path in zip: {0}": {
        "vi": "Đã chặn đường dẫn không an toàn trong file zip: {0}"
    },
    "Download incomplete ({0}/{1} bytes).": {
        "vi": "Tải chưa đầy đủ ({0}/{1} byte)."
    },
    "Server does not support ranged download.": {
        "vi": "Máy chủ không hỗ trợ tải theo khoảng byte."
    },
    "The Google Drive token is not usable. Create token.enc again.": {
        "vi": "Token Google Drive không dùng được. Tạo lại token.enc."
    },
    "{0} left": {
        "vi": "còn {0}"
    },
    "Google Drive did not return the file. Check that the file is shared publicly and the download quota is not exceeded.": {
        "vi": "Google Drive không trả về file. Kiểm tra file được chia sẻ công khai và chưa vượt hạn mức tải."
    },
    "Google Drive download failed (HTTP {0}).": {
        "vi": "Tải từ Google Drive thất bại (HTTP {0})."
    },
    "Not supported on this device, skipping: {0}": {
        "vi": "Máy không hỗ trợ bước này, bỏ qua: {0}"
    },

    # ── Giải nén ROM .zip/.7z ngay trên Dashboard ──
    "Click to browse, or drag & drop a .install file or ROM .zip/.7z here": {
        "vi": "Bấm để chọn, hoặc kéo thả file .install hay ROM .zip/.7z vào đây"
    },
    "Only .install config files and ROM archives are supported.": {
        "vi": "Chỉ hỗ trợ file cấu hình .install và ROM nén (.zip/.7z/.tar)."
    },
    "Extracting... {0}%": {"vi": "Đang giải nén... {0}%"},
    "Cannot extract ROM": {"vi": "Không giải nén được ROM"},
    "Extracting": {"vi": "Đang giải nén"},
    "Extracting {0} files...": {"vi": "Đang giải nén {0} file..."},
    "Extracting with 7-Zip...": {"vi": "Đang giải nén bằng 7-Zip..."},
    "Cannot extract .7z: {0}": {"vi": "Không giải nén được .7z: {0}"},
    "Extracting .7z requires py7zr or 7-Zip. Install py7zr (pip install py7zr) or put 7z.exe next to the app.": {
        "vi": "Giải nén .7z cần py7zr hoặc 7-Zip. Cài py7zr (pip install py7zr) "
              "hoặc đặt 7z.exe cạnh app."
    },
    "Extracting .7z needs py7zr or 7z.exe next to the app.": {
        "vi": "Giải nén .7z cần py7zr hoặc 7z.exe đặt cạnh app."
    },
    "7-Zip failed (code {0}): {1}": {"vi": "7-Zip lỗi (mã {0}): {1}"},
    "Unsupported archive format: {0}": {"vi": "Định dạng nén không được hỗ trợ: {0}"},
    "Blocked unsafe path in archive: {0}": {
        "vi": "Đã chặn đường dẫn không an toàn trong file nén: {0}"
    },
    "ROM archives": {"vi": "ROM nén"},
    "Select ROM archive": {"vi": "Chọn ROM nén"},

    # ── ROM Library: token.pickle + tìm theo codename ──
    "Find a ROM by device codename, download and extract it automatically": {
        "vi": "Tìm ROM theo codename của máy, tải về và tự giải nén"
    },
    "Google Drive login": {"vi": "Đăng nhập Google Drive"},
    "Signed in with the bundled Google Drive login ({0}).": {
        "vi": "Đã đăng nhập Google Drive bằng tài khoản đi kèm ({0})."
    },
    "No token.enc found next to the app. Only public Drive folders work.": {
        "vi": "Không thấy token.enc cạnh app. Chỉ tìm được thư mục Drive công khai."
    },
    "Optional. Folder ID to limit the search, or a public folder link.": {
        "vi": "Không bắt buộc. ID thư mục để giới hạn tìm kiếm, hoặc link thư mục công khai."
    },
    "Find ROM by codename": {"vi": "Tìm ROM theo codename"},
    "Codename or model, e.g. myron": {
        "vi": "Codename hoặc tên máy, ví dụ myron"
    },
    "Detect from device": {"vi": "Lấy từ thiết bị"},
    "Find matching ROM": {"vi": "Tìm ROM phù hợp"},
    "API key (optional, for public folders)": {
        "vi": "API key (không bắt buộc, cho thư mục công khai)"
    },
    "Optional. Only used when the bundled login is missing.": {
        "vi": "Không bắt buộc. Chỉ dùng khi thiếu token đăng nhập đi kèm."
    },
    "Extract .zip / .7z after download": {
        "vi": "Giải nén .zip / .7z sau khi tải"
    },
    "Local ROM archive": {"vi": "ROM nén trên máy"},
    "Extract a ROM archive (.zip / .7z) that is already on your computer.": {
        "vi": "Giải nén ROM (.zip / .7z) đã có sẵn trên máy tính."
    },
    "Select ROM archive and extract": {"vi": "Chọn ROM nén và giải nén"},
    "Missing folder": {"vi": "Thiếu thư mục"},
    "Enter a Google Drive folder link or ID to scan.": {
        "vi": "Nhập link hoặc ID thư mục Google Drive để quét."
    },
    "Nothing to search": {"vi": "Chưa có gì để tìm"},
    "Enter a codename or detect the connected device.": {
        "vi": "Nhập codename hoặc lấy codename từ máy đang cắm."
    },
    "Searching for {0}...": {"vi": "Đang tìm {0}..."},
    "No matching ROM found. Try another codename.": {
        "vi": "Không tìm thấy ROM phù hợp. Thử codename khác."
    },
    "Reading device codename...": {"vi": "Đang đọc codename của máy..."},
    "Device codename: {0}": {"vi": "Codename của máy: {0}"},
    "Device detected": {"vi": "Đã nhận diện thiết bị"},
    "Codename {0} detected. A Google Drive folder is needed to search.": {
        "vi": "Đã nhận diện codename {0}. Cần thư mục Google Drive để tìm ROM."
    },
    "Cannot detect device": {"vi": "Không nhận diện được thiết bị"},
    "Could not read the device codename.": {
        "vi": "Không đọc được codename của thiết bị."
    },
    "Enter a Google Drive folder, or put token.enc next to the app to search the whole drive.": {
        "vi": "Nhập thư mục Google Drive, hoặc đặt token.enc cạnh app để tìm trên toàn bộ Drive."
    },
    "Google Drive login not found (token.enc). Put token.enc next to the app.": {
        "vi": "Không thấy đăng nhập Google Drive (token.enc). Đặt token.enc cạnh app."
    },
    "Cannot read token file: {0}": {"vi": "Không đọc được file token: {0}"},
    "Token file is empty.": {"vi": "File token rỗng."},
    "Unsupported token file format: {0}": {
        "vi": "Định dạng file token không hỗ trợ: {0}"
    },
    "The Google Drive token has no refresh token. Create token.enc again with Drive scope.": {
        "vi": "Token Google Drive không có refresh token. Tạo lại token.enc với quyền Drive."
    },
    "Cannot refresh the Google Drive token: {0}": {
        "vi": "Không làm mới được token Google Drive: {0}"
    },
    "Cannot start Google Drive client: {0}": {
        "vi": "Không khởi tạo được client Google Drive: {0}"
    },
    "The Google Drive token expired. Create token.enc again.": {
        "vi": "Token Google Drive đã hết hạn. Tạo lại token.enc."
    },
    "The Google Drive token lacks Drive permission. Create token.enc again with Drive scope.": {
        "vi": "Token Google Drive thiếu quyền Drive. Tạo lại token.enc với scope Drive."
    },
    "Google Drive folder not found. Check the folder ID and access rights.": {
        "vi": "Không tìm thấy thư mục Google Drive. Kiểm tra ID và quyền truy cập."
    },
    "google-api-python-client is required for token.enc: {0}": {
        "vi": "Cần google-api-python-client để dùng token.enc: {0}"
    },

    # ── Mã hoá token.enc (core/tokenstore.py) ──
    "Token data is empty.": {"vi": "Dữ liệu token rỗng."},
    "Token file is not encrypted with this app's key.": {
        "vi": "File token không được mã hoá bằng khoá của app này."
    },
    "Cannot decrypt token file (wrong key or corrupted data).": {
        "vi": "Không giải mã được token (sai khoá hoặc file hỏng)."
    },
    "Token file not found: {0}": {"vi": "Không tìm thấy file token: {0}"},
    "Source token not found: {0}": {"vi": "Không tìm thấy token nguồn: {0}"},
    "Source file is already encrypted.": {"vi": "File nguồn đã được mã hoá sẵn."},
    "cryptography is required: {0}": {"vi": "Cần thư viện cryptography: {0}"},
    "Token file has no token or refresh_token: {0}": {
        "vi": "File token không có token hoặc refresh_token: {0}"
    },
    "This is an OAuth client secret file, not a token. Create token.pickle by signing in first.": {
        "vi": "Đây là file client secret của OAuth, không phải token. "
              "Hãy đăng nhập để tạo token.pickle trước."
    },
    "Token file is not a valid Google Drive credential": {
        "vi": "File token không phải thông tin đăng nhập Google Drive hợp lệ"
    },
    "Token file is a .zip/.docx archive, not a token": {
        "vi": "File token là file nén .zip/.docx, không phải token"
    },
    "Token file looks like JSON but cannot be read": {
        "vi": "File token trông giống JSON nhưng không đọc được"
    },
    "Token file has a UTF-8 BOM and cannot be read": {
        "vi": "File token có BOM UTF-8 nên không đọc được"
    },
    # ── UI v2 Keys ──
    "Hardware Status": {"vi": "Trạng thái phần cứng"},
    "Partition Queue": {"vi": "Danh sách phân vùng"},
    "Browse File": {"vi": "Chọn file"},
    "Copy Serial": {"vi": "Sao chép Serial"},
    "Serial copied": {"vi": "Đã sao chép Serial"},
    "Offline": {"vi": "Ngoại tuyến"},
    "Codename Match": {"vi": "Khớp Codename"},
    "Codename Mismatch": {"vi": "Sai Codename"},
    "Codename Unverified": {"vi": "Chưa đối chiếu Codename"},
    "Switch Device": {"vi": "Đổi thiết bị"},
    "Quick Commands": {"vi": "Lệnh nhanh"},
    "All Partitions": {"vi": "Tất cả phân vùng"},
    "Skipped": {"vi": "Bỏ qua"},
    "Active": {"vi": "Sẽ nạp"},
    "Elapsed": {"vi": "Thời gian"},
    "Auto-scroll": {"vi": "Tự cuộn"},
    "Clear": {"vi": "Xóa"},
    "ROM Package Inspector": {"vi": "Thông tin gói ROM"},
    "No ROM loaded": {"vi": "Chưa nạp ROM"},
    "Load a .install config, ROM archive, or folder to inspect partitions and flash steps.": {
        "vi": "Chọn file .install, file nén ROM hoặc thư mục ROM để kiểm tra phân vùng và các bước flash."
    },
    "Flash {0} partitions": {"vi": "Flash {0} phân vùng"},
    "ADB / Fastboot missing": {"vi": "Thiếu ADB / Fastboot"},
    "Configure in Settings": {"vi": "Cấu hình trong Cài đặt"},
    "Search Google Drive ROMs": {"vi": "Tìm ROM trên Google Drive"},
    "No terminal output yet. Type a command below or drag a file here.": {
        "vi": "Chưa có nhật ký lệnh. Nhập lệnh bên dưới hoặc kéo thả file vào đây."
    },
    "Driver logs will appear here.": {
        "vi": "Nhật ký kiểm tra và cài đặt driver sẽ hiển thị tại đây."
    },
    "Scrcpy logs will appear here.": {
        "vi": "Nhật ký chạy Scrcpy sẽ hiển thị tại đây."
    },
    "Command Preview": {"vi": "Xem trước lệnh"},
    "Clear ROM": {"vi": "Gỡ ROM"},
    "Click to pick file, or drag & drop .install / .zip / .7z / folder": {
        "vi": "Bấm để chọn file, hoặc kéo thả .install / .zip / .7z / thư mục vào đây"
    },
    "Drop ROM or Folder here": {"vi": "Thả file ROM hoặc thư mục vào đây"},
    "Drop file to choose ADB/Fastboot action": {
        "vi": "Thả file để chọn thao tác ADB/Fastboot"
    },
    "Dark": {"vi": "Tối"},
    "Light": {"vi": "Sáng"},
    "System (Auto)": {"vi": "Theo hệ thống"},
    "Appearance & Language": {"vi": "Giao diện & Ngôn ngữ"},
    "Confirm Exit": {"vi": "Xác nhận thoát"},
    "Enter command (e.g. adb devices)...": {"vi": "Nhập lệnh (vd: adb devices)..."},
    "Idle": {"vi": "Sẵn sàng"},
    "Flashing": {"vi": "Đang Flash"},
    "Done": {"vi": "Hoàn tất"},
    "Failed": {"vi": "Thất bại"},
    "Extracting": {"vi": "Đang giải nén"},
    "USB Driver": {"vi": "Driver USB"},
    "Total Size": {"vi": "Tổng dung lượng"},
    "Folder": {"vi": "Thư mục"},
    "Partition": {"vi": "Phân vùng"},
    "Size": {"vi": "Dung lượng"},
    "No ADB device connected": {"vi": "Chưa có thiết bị ADB"},
    "Ready to mirror": {"vi": "Sẵn sàng trình chiếu"},
    "Mirroring active": {"vi": "Đang trình chiếu"},
    "Flash ROM": {"vi": "Flash ROM"},
    "Logs": {"vi": "Nhật ký"},
    "Flash Log": {"vi": "Nhật ký Flash"},
    "Terminal Log": {"vi": "Nhật ký Terminal"},
    "Close": {"vi": "Đóng"},
    "ADB missing": {"vi": "Thiếu ADB"},
    "Clean Flash (Format Data)": {"vi": "Clean Flash (Xóa sạch dữ liệu)"},
    "Keep Data": {"vi": "Giữ dữ liệu"},
    "Runs fastboot -w to wipe userdata and metadata cleanly.": {
        "vi": "Xóa sạch userdata và metadata theo chuẩn Clean Flash."
    },
    "Preserves existing user data (dirty flash / OTA update).": {
        "vi": "Giữ lại dữ liệu người dùng hiện có (nâng cấp / dirty flash)."
    },
    "After flashing completes": {"vi": "Sau khi flash xong"},
    "Action after all partitions succeed": {
        "vi": "Hành động sau khi nạp xong tất cả phân vùng"
    },
    "Auto Reboot to System": {"vi": "Tự khởi động vào hệ thống"},
    "Stay in Fastboot": {"vi": "Giữ ở chế độ Fastboot"},
    "Skip Firmware Flash": {"vi": "Bỏ qua nạp Firmware"},
    "Flash only system images, keeping current firmware & baseband.": {
        "vi": "Chỉ nạp ảnh system, giữ nguyên firmware & baseband hiện tại."
    },
    "Execution Plan": {"vi": "Kế hoạch thực thi"},
    "Execution Logs": {"vi": "Nhật ký thực thi"},
    "Firmware flashes to both slots A & B": {
        "vi": "Firmware sẽ nạp vào cả 2 slot A & B"
    },
    "OPLUS FastbootD + Bootloader sequence": {
        "vi": "Chuỗi nạp OPLUS FastbootD + Bootloader"
    },
    "Finish": {"vi": "Hoàn tất"},
    "Load a ROM package to preview the execution plan.": {
        "vi": "Chọn gói ROM để xem trước kế hoạch phân vùng sẽ nạp."
    },
    "Saved Runs": {"vi": "Các lần chạy đã lưu"},
    "Open Logs Folder": {"vi": "Mở thư mục Log"},
    "Refresh": {"vi": "Làm mới"},
    "Delete": {"vi": "Xóa"},
    "Clear All": {"vi": "Xóa tất cả"},
    "Passed": {"vi": "Thành công"},
    "Aborted": {"vi": "Đã hủy"},
    "No saved run logs yet. Each flash run is automatically saved here.": {
        "vi": "Chưa có lịch sử log nào. Mỗi lần chạy flash sẽ tự động lưu tại đây."
    },
    "Select a run to view its log.": {
        "vi": "Chọn một lần chạy để xem nhật ký."
    },
    "Cannot delete a log while it is actively being written.": {
        "vi": "Không thể xóa log của phiên đang chạy."
    },
    "Deleted": {"vi": "Đã xóa"},
    "Cleared {0} log file(s).": {"vi": "Đã xóa {0} tệp nhật ký."},
    "All": {"vi": "Tất cả"},
    "OS": {"vi": "OS"},
}

# Ngôn ngữ mặc định khi config chưa có khóa "language".
# Phải khớp với giá trị mặc định mà SettingsPage dùng để chọn mục trong ComboBox,
# nếu không ComboBox sẽ hiển thị sai ngôn ngữ đang dùng và người dùng
# không thể chọn lại đúng mục đó (index không đổi → không có signal).
DEFAULT_LANG = "vi"

# Thứ tự phải khớp với thứ tự các mục trong ComboBox ngôn ngữ ở SettingsPage.
LANGUAGES = ("en", "vi")

_current_lang = DEFAULT_LANG


class _LanguageNotifier:
    """Phát signal mỗi khi ngôn ngữ thay đổi để UI tự dịch lại."""

    def __init__(self):
        self.language_changed = Signal()


language_notifier = _LanguageNotifier()


def _normalize(lang):
    return lang if lang in LANGUAGES else DEFAULT_LANG


def init_translator():
    """Nạp ngôn ngữ từ config. Gọi một lần lúc khởi động, trước khi dựng UI."""
    global _current_lang
    cfg = load_config()
    _current_lang = _normalize(cfg.get("language", DEFAULT_LANG))
    return _current_lang


def get_language():
    return _current_lang


def set_language(lang, persist=True):
    """Đổi ngôn ngữ ngay lập tức và phát signal để UI dịch lại.

    Trả về True nếu ngôn ngữ thực sự thay đổi.
    """
    global _current_lang
    lang = _normalize(lang)
    if lang == _current_lang:
        return False

    _current_lang = lang
    if persist:
        cfg = load_config()
        cfg["language"] = lang
        save_config(cfg)

    language_notifier.language_changed.emit(lang)
    return True


def retranslate_combo(combo, texts):
    """Đổi nhãn các mục của ComboBox mà không đổi mục đang chọn.

    setItemText() giữ nguyên currentIndex nên không phát currentIndexChanged;
    fallback dựng lại danh sách (có chặn signal) cho bản qfluentwidgets cũ.
    """
    if hasattr(combo, "setItemText"):
        for i, text in enumerate(texts):
            combo.setItemText(i, text)
        return

    index = combo.currentIndex()
    blocked = combo.blockSignals(True)
    try:
        combo.clear()
        combo.addItems(texts)
        combo.setCurrentIndex(index)
    finally:
        combo.blockSignals(blocked)


def tr(text):
    """Dịch chuỗi nguồn (tiếng Anh) sang ngôn ngữ hiện tại."""
    if _current_lang == "en":
        return text
    entry = TRANSLATIONS.get(text)
    if not entry:
        return text
    return entry.get(_current_lang, text)
