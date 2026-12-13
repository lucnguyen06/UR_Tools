import re
import subprocess
import threading
import time
from core.events import WorkerThread, signal
from core.adb_fastboot import ADBFastbootManager, get_startup_info, IS_WINDOWS
from core.translator import tr


class FlashWorker(WorkerThread):
    log_signal = signal(str)
    step_signal = signal(int, int)   # (index, status)
    progress_signal = signal(int)
    finished_signal = signal(bool, str)
    ask_continue_signal = signal(str)  # Hỏi user khi flash lỗi
    # (index bước, tên phân vùng, part hiện tại, tổng số part) — super được
    # fastboot chia nhỏ thành nhiều part sparse, dùng để chạy tiến trình mượt
    sparse_signal = signal(int, str, int, int)

    PENDING, RUNNING, SUCCESS, FAILED = 0, 1, 2, 3

    # Chu kỳ flush log (giây) — gộp nhiều dòng rồi emit 1 lần
    LOG_FLUSH_INTERVAL = 0.15
    # Số dòng tối đa giữ trong buffer log — output chạy loạn không được làm nghẽn UI
    MAX_LOG_BUFFER = 2000
    # Im lặng quá lâu (giây) thì nhắc user một lần cho biết tool vẫn đang chạy
    STALL_WARN_AFTER = 60
    # Không có output nào trong ngần này giây thì coi như fastboot đã treo
    STALL_TIMEOUT = 300
    # Thời gian chờ user trả lời hộp thoại "có chạy tiếp không"
    ASK_TIMEOUT = 300

    # Phân vùng snapshot OTA để lại, dạng '<part>_<slot>-cow'
    COW_RE = re.compile(r"([A-Za-z0-9_]+-cow)")

    # Dòng fastboot báo đang gửi part sparse thứ mấy:
    #   Sending sparse 'super' 3/12 (786428 KB)
    SPARSE_RE = re.compile(r"Sending sparse '([^']+)'\s+(\d+)\s*/\s*(\d+)")

    def __init__(self, manager: ADBFastbootManager, steps, serial=None):
        super().__init__()
        self.manager = manager
        self.steps = steps
        self.serial = serial
        self._proc = None
        self._cancelled = False
        self._continue_event = threading.Event()
        self._continue_answer = False
        # Buffer cho batch log
        self._log_buffer = []
        self._log_lock = threading.Lock()
        # Mốc thời gian có output gần nhất, dùng để phát hiện treo
        self._last_output_ts = time.monotonic()
        # Bước đang chạy, để quy đổi tiến trình part sparse ra % tổng thể
        self._step_index = 0

    def reply_continue(self, yes: bool):
        """UI gọi method này để trả lời có tiếp tục flash hay không."""
        self._continue_answer = yes
        self._continue_event.set()

    def cancel(self):
        self._cancelled = True
        self._kill_proc(self._proc)
        # Nếu worker đang đứng chờ user trả lời hộp thoại lỗi thì thả ra ngay,
        # nếu không bấm Cancel sẽ không có tác dụng gì cho tới khi hết ASK_TIMEOUT.
        self._continue_answer = False
        self._continue_event.set()

    def _kill_proc(self, proc):
        """Kết liễu tiến trình adb/fastboot đang treo.

        terminate() không phải lúc nào cũng đủ: trên Windows fastboot có thể còn
        kẹt trong driver USB, nên cần taskkill cả cây tiến trình rồi mới kill().
        """
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=3)
            return
        except Exception:
            pass
        if IS_WINDOWS:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    startupinfo=get_startup_info(), timeout=10
                )
            except Exception:
                pass
        try:
            proc.kill()
            proc.wait(timeout=3)
        except Exception:
            pass

    def _flush_log(self):
        """Gửi toàn bộ log buffer ra UI, gộp thành 1 lần emit."""
        with self._log_lock:
            if not self._log_buffer:
                return
            batch = "\n".join(self._log_buffer)
            self._log_buffer.clear()
        self.log_signal.emit(batch)

    def _buffered_log(self, text):
        """Thêm dòng log vào buffer. Sẽ được flush theo chu kỳ."""
        self._last_output_ts = time.monotonic()
        with self._log_lock:
            if len(self._log_buffer) >= self.MAX_LOG_BUFFER:
                # Cắt bớt phần cũ nhất thay vì để buffer phình vô hạn
                del self._log_buffer[:len(self._log_buffer) // 2]
            self._log_buffer.append(text)

    def _report_sparse_progress(self, line):
        """Quy đổi 'Sending sparse ... N/M' ra tiến trình chung.

        super là một image lớn được fastboot cắt thành nhiều part; nếu tính cả
        bước này là 1 đơn vị thì thanh tiến trình đứng im hàng phút. Ở đây tính
        theo số part đã gửi để tiến trình chạy đều trong lúc nạp super.
        """
        m = self.SPARSE_RE.search(line)
        if not m:
            return
        partition, current, total = m.group(1), int(m.group(2)), int(m.group(3))
        if total <= 0:
            return
        current = min(current, total)

        self.sparse_signal.emit(self._step_index, partition, current, total)

        steps_total = len(self.steps) or 1
        done = self._step_index + current / total
        self.progress_signal.emit(int(min(done, steps_total) * 100 / steps_total))

    @staticmethod
    def _is_harmless_fastboot_noise(line: str) -> bool:
        """Nhận diện các dòng cảnh báo vô hại từ fastboot để không làm nhiễu log.

        - 'Invalid sparse file format at header magic': fastboot cảnh báo khi đọc
          raw image trước khi gửi.
        - 'Fetching super ... FAILED (fetch:super:... remote: unknown command)'
          và 'Failed to fetch first ... bytes of super partition': fastboot 36/37+
          tự gửi trước lệnh fetch:super để đọc metadata nhưng nhiều bootloader
          (ví dụ Xiaomi ở fastboot thường) không hỗ trợ và trả về unknown
          command rồi vẫn flash bình thường.
        """
        low = line.lower()
        if "invalid sparse file" in low:
            return True
        if "fetch:super:" in low and "unknown command" in low:
            return True
        if "failed to fetch first" in low and "bytes of super partition" in low:
            return True
        return False

    def _stream_output(self, proc):
        """Đọc stdout và stderr real-time từ process.
        Fastboot ghi output chính ra stderr, nên cần đọc cả hai.
        Sử dụng batch logging để giảm tải cho UI thread."""

        output_lines = []
        errors = []
        self._last_output_ts = time.monotonic()

        def read_stream(stream, target_list):
            try:
                for line in iter(stream.readline, ''):
                    if self._cancelled:
                        break
                    if line:
                        stripped = line.rstrip()
                        if stripped and not self._is_harmless_fastboot_noise(stripped):
                            target_list.append(stripped)
                            self._buffered_log("   " + stripped)
                            self._report_sparse_progress(stripped)
            except Exception:
                pass

        stdout_thread = threading.Thread(
            target=read_stream, args=(proc.stdout, output_lines), daemon=True)
        stderr_thread = threading.Thread(
            target=read_stream, args=(proc.stderr, errors), daemon=True)

        stdout_thread.start()
        stderr_thread.start()

        # Chờ process kết thúc, flush log theo chu kỳ.
        # Nếu fastboot mất phản hồi (rớt USB, thiết bị treo) thì phải tự cắt,
        # nếu không vòng lặp này quay vô hạn và cả ca flash đứng im.
        warned = False
        while proc.poll() is None:
            self._flush_log()
            time.sleep(self.LOG_FLUSH_INTERVAL)

            if self._cancelled:
                self._kill_proc(proc)
                break

            silent_for = time.monotonic() - self._last_output_ts
            if not warned and silent_for >= self.STALL_WARN_AFTER:
                warned = True
                self._buffered_log(
                    "   ⏳ " + tr("No output for {0}s, still waiting...").format(int(silent_for)))
            elif silent_for >= self.STALL_TIMEOUT:
                self._buffered_log(
                    "   ⏱ " + tr("No output for {0}s, aborting this step.").format(int(silent_for)))
                self._kill_proc(proc)
                break

        stdout_thread.join(timeout=5)
        stderr_thread.join(timeout=5)
        # Flush log còn lại sau khi process kết thúc
        self._flush_log()

        if proc.returncode is None:
            try:
                proc.wait(timeout=3)
            except Exception:
                pass

        return proc.returncode if proc.returncode is not None else -1

    def _ask_and_wait(self, name, step=None):
        """Hỏi user có bỏ qua bước lỗi để chạy tiếp không.

        Bước được đánh dấu 'optional' (ví dụ phân vùng cust — nhiều máy không
        có sẵn) thì tự bỏ qua, chỉ ghi log chứ không hiện cảnh báo.

        Trả về 'continue' | 'stop' | 'timeout'.
        """
        if step and step.get("optional"):
            self.log_signal.emit(
                f"   ⏭ {tr('Optional step {0} failed, skipping.').format(name)}\n")
            return "continue"
        self._continue_event.clear()
        self.ask_continue_signal.emit(name)
        if not self._continue_event.wait(timeout=self.ASK_TIMEOUT):
            return "timeout"
        if self._cancelled:
            return "stop"
        return "continue" if self._continue_answer else "stop"

    def _fastboot(self, args, timeout=60):
        """Chạy một lệnh fastboot ngắn, trả về (output gộp, returncode)."""
        cmd = [self.manager.fastboot_path]
        if self.serial:
            cmd += ["-s", self.serial]
        cmd += args
        try:
            r = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding='utf-8', errors='ignore',
                startupinfo=get_startup_info(), timeout=timeout
            )
            return ((r.stdout or "") + "\n" + (r.stderr or "")), r.returncode
        except subprocess.TimeoutExpired:
            return "", -2
        except Exception:
            return "", -3

    def _delete_cow_partitions(self, index):
        """Xoá các phân vùng *-cow còn sót lại trong super trước khi flash.

        Snapshot OTA của Android để lại các phân vùng logic dạng
        '<part>_<slot>-cow' nằm trong super; không dọn thì chúng chiếm chỗ và
        các phân vùng khác không đủ size để flash.

        Bước này chỉ chạy được ở FastbootD và không được phép làm hỏng cả ca
        flash, nên mọi lỗi chỉ ghi log rồi đi tiếp.
        """
        # Huỷ update snapshot đang treo (nếu có) để cow được giải phóng trước
        self._fastboot(["snapshot-update", "cancel"], timeout=30)

        out, _ = self._fastboot(["getvar", "all"], timeout=90)
        names = sorted({m.group(1) for m in self.COW_RE.finditer(out or "")})

        if not names:
            self.log_signal.emit(f"   ✔ {tr('No leftover -cow partitions found.')}\n")
            self.step_signal.emit(index, self.SUCCESS)
            return

        self.log_signal.emit(
            "   " + tr("Found {0} -cow partitions: {1}").format(len(names), ", ".join(names)))

        removed = 0
        for part in names:
            if self._cancelled:
                break
            _, rc = self._fastboot(["delete-logical-partition", part], timeout=60)
            if rc == 0:
                removed += 1
                self.log_signal.emit(f"   ✔ {tr('Deleted {0}').format(part)}")
            else:
                self.log_signal.emit(f"   ⚠ {tr('Could not delete {0}').format(part)}")

        self.log_signal.emit(
            f"   ✔ {tr('Freed {0}/{1} -cow partitions').format(removed, len(names))}\n")
        self.step_signal.emit(index, self.SUCCESS)

    def run(self):
        if not self.steps:
            self.finished_signal.emit(False, tr("No flash steps available."))
            return
        if not self.manager.is_available():
            self.finished_signal.emit(False, tr("ADB/Fastboot unavailable."))
            return

        total = len(self.steps)
        self.log_signal.emit(tr("=== STARTING FLASH ===") + "\n")

        for i, step in enumerate(self.steps):
            if self._cancelled:
                self.log_signal.emit("\n" + tr("Cancelled by user."))
                self.finished_signal.emit(False, tr("Cancelled."))
                return

            name = step.get("name", tr("Step {0}").format(i + 1))
            exe = self.manager.adb_path if step.get("type") == "ADB" else self.manager.fastboot_path
            args = list(step.get("args", []))

            cmd = [exe]
            if self.serial:
                cmd += ["-s", self.serial]
            cmd += args

            self.log_signal.emit(f"── [{i+1}/{total}] {name}")
            self.step_signal.emit(i, self.RUNNING)
            self._step_index = i

            if step.get("type") == "SLEEP":
                try:
                    delay = float(args[0])
                    for _ in range(int(delay * 10)):
                        if self._cancelled:
                            break
                        time.sleep(0.1)
                    if not self._cancelled:
                        self.log_signal.emit(f"   ✔ {tr('Waited {0} seconds').format(delay)}\n")
                        self.step_signal.emit(i, self.SUCCESS)
                    else:
                        self.log_signal.emit(f"   ✖ {tr('Wait cancelled')}\n")
                        self.step_signal.emit(i, self.FAILED)
                except Exception as e:
                    self.log_signal.emit(f"   ✖ {tr('Wait error: {0}').format(e)}\n")
                    self.step_signal.emit(i, self.FAILED)
                
                
                self.progress_signal.emit(int((i + 1) * 100 / total))
                continue

            if step.get("type") == "DELETE_COW":
                try:
                    self._delete_cow_partitions(i)
                except Exception as e:
                    # Dọn cow là bước phụ trợ, hỏng thì bỏ qua chứ không chặn flash
                    self.log_signal.emit(f"   ⚠ {tr('Error: {0}').format(e)}\n")
                    self.step_signal.emit(i, self.FAILED)
                self.progress_signal.emit(int((i + 1) * 100 / total))
                continue

            try:
                # Tạo process với stdout và stderr riêng để stream real-time
                self._proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, encoding='utf-8', errors='ignore',
                    startupinfo=get_startup_info(), bufsize=1
                )

                rc = self._stream_output(self._proc)

                # Người dùng bấm Cancel giữa chừng: dừng luôn, đừng hỏi
                # "có chạy tiếp không" rồi đứng chờ hết ASK_TIMEOUT.
                if self._cancelled:
                    self.log_signal.emit("\n" + tr("Cancelled by user."))
                    self.step_signal.emit(i, self.FAILED)
                    self.finished_signal.emit(False, tr("Cancelled."))
                    return

                if rc == 0:
                    self.log_signal.emit(f"   ✔ {tr('Success')}\n")
                    self.step_signal.emit(i, self.SUCCESS)
                elif step.get("ignore_failure"):
                    # Lệnh không được bootloader hỗ trợ (ví dụ 'oem cdms' trên
                    # nhiều máy Xiaomi/MTK): coi như bỏ qua, không hỏi user và
                    # không làm cả ca flash báo lỗi.
                    self.log_signal.emit(
                        f"   ⏭ {tr('Not supported on this device, skipping: {0}').format(name)}\n")
                    self.step_signal.emit(i, self.SUCCESS)
                else:
                    self.log_signal.emit(f"   ✖ {tr('Failed (Code {0})').format(rc)}\n")
                    self.step_signal.emit(i, self.FAILED)
                    answer = self._ask_and_wait(name, step)
                    if answer == "timeout":
                        self.log_signal.emit(f"   ⏱ {tr('Timeout: no response, stopping flash.')}\n")
                        self.finished_signal.emit(False, tr("Timeout at step '{0}'").format(name))
                        return
                    if answer == "stop":
                        self.finished_signal.emit(
                            False, tr("Stopped at step '{0}' (Code {1})").format(name, rc))
                        return
                    self.log_signal.emit(f"   ▶ {tr('Continuing flash...')}\n")
            except Exception as e:
                if step.get("ignore_failure"):
                    self.log_signal.emit(
                        f"   ⏭ {tr('Not supported on this device, skipping: {0}').format(name)}\n")
                    self.step_signal.emit(i, self.SUCCESS)
                    self.progress_signal.emit(int((i + 1) * 100 / total))
                    continue
                self.log_signal.emit(f"   ✖ {tr('Error: {0}').format(e)}\n")
                self.step_signal.emit(i, self.FAILED)
                if self._cancelled:
                    self.finished_signal.emit(False, tr("Cancelled."))
                    return
                answer = self._ask_and_wait(name, step)
                if answer == "timeout":
                    self.log_signal.emit(f"   ⏱ {tr('Timeout: no response, stopping flash.')}\n")
                    self.finished_signal.emit(False, tr("Timeout at step '{0}'").format(name))
                    return
                if answer == "stop":
                    self.finished_signal.emit(False, str(e))
                    return
                self.log_signal.emit(f"   ▶ {tr('Continuing flash...')}\n")

            self.progress_signal.emit(int((i + 1) * 100 / total))

        self.log_signal.emit(tr("=== COMPLETED ==="))
        self.finished_signal.emit(True, tr("Flash completed successfully!"))
