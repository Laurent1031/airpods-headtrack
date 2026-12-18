#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AirPods 頭部追蹤 — Windows 伴侶程式（單檔，零第三方依賴）

接收 iPhone/iPad 應用經局域網 UDP 傳來的 AirPods 姿態，顯示即時角度、
前傾超標提醒、久坐提醒，並可選用轉頭切換多螢幕焦點。

協議：UDP 埠 47800，每封包一筆 JSON：
  {"v":1,"ts":unix秒,"pitch":度,"yaw":度,"roll":度,
   "relPitch":度,"relYaw":度,"relRoll":度,"quat":[w,x,y,z],"calibrated":bool}
角度慣例：pitch 正＝抬頭；yaw 正＝向左轉；roll 正＝向右側傾。
rel* 為手機端校準後相對角；本程式另有自己的校準（疊加偏移）。

啟動：python headtrack_windows.py        （GUI）
      python headtrack_windows.py --selftest   （邏輯自測，不開視窗）
建議放 E:\\AirPodsHeadTrack\\ 運行；首次運行 Windows 防火牆會詢問，允許專用網路。
"""
import json
import socket
import sys
import threading
import time

PORT = 47800


def neck_load_estimate(forward_tilt_deg: float) -> float:
    """前傾角→頸椎負荷估算（Hansraj 2014 經驗曲線，僅供參考）。"""
    pts = [(0, 5.0), (15, 12.2), (30, 18.1), (45, 22.2), (60, 27.2)]
    x = min(max(forward_tilt_deg, 0.0), 60.0)
    for i in range(1, len(pts)):
        if x <= pts[i][0]:
            x0, y0 = pts[i - 1]
            x1, y1 = pts[i]
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return 27.2


class PostureMonitor:
    """純邏輯：前傾超標持續提醒、久坐提醒、端正率。時間由外部傳入，可測。"""

    def __init__(self, tilt_threshold=20.0, dwell_seconds=10.0, sedentary_minutes=45):
        self.tilt_threshold = tilt_threshold
        self.dwell_seconds = dwell_seconds
        self.sedentary_seconds = sedentary_minutes * 60
        self.over_since = None
        self.alert_active = False
        self.session_start = None
        self.good = 0.0
        self.total = 0.0
        self._last_t = None

    def reset_session(self, now):
        self.session_start = now
        self.good = 0.0
        self.total = 0.0
        self._last_t = now

    def update(self, now, forward_tilt, side_tilt):
        """回傳事件列表：'tilt_alert' / 'tilt_clear' / 'sedentary'。"""
        events = []
        if self.session_start is None:
            self.reset_session(now)
        if self._last_t is not None:
            dt = min(now - self._last_t, 2.0)
            self.total += dt
            if forward_tilt <= 15 and abs(side_tilt) <= 10:
                self.good += dt
        self._last_t = now

        if forward_tilt > self.tilt_threshold:
            if self.over_since is None:
                self.over_since = now
            elif now - self.over_since >= self.dwell_seconds and not self.alert_active:
                self.alert_active = True
                events.append("tilt_alert")
        else:
            self.over_since = None
            if self.alert_active:
                self.alert_active = False
                events.append("tilt_clear")

        if now - self.session_start >= self.sedentary_seconds:
            events.append("sedentary")
            self.session_start = now  # 提醒後重新計時
        return events

    @property
    def good_rate(self):
        return 100.0 if self.total <= 0 else self.good / self.total * 100.0


class FocusSwitcher:
    """yaw 區間→螢幕索引：均分 [-range, +range]，停留＋死區防誤觸。
    螢幕由左至右排列；yaw 正＝向左轉，故左螢幕對應正 yaw。"""

    def __init__(self, monitor_count, yaw_range=45.0, dwell_seconds=0.8, dead_zone=5.0):
        self.count = monitor_count
        self.yaw_range = yaw_range
        self.dwell = dwell_seconds
        self.dead_zone = dead_zone
        self.current = None
        self.candidate = None
        self.candidate_since = None

    def target_for(self, yaw):
        if self.count < 2:
            return None
        # yaw +range（最左）→ index 0；-range（最右）→ count-1
        frac = (self.yaw_range - max(-self.yaw_range, min(self.yaw_range, yaw))) / (2 * self.yaw_range)
        idx = int(frac * self.count)
        return min(idx, self.count - 1)

    def update(self, now, yaw):
        """回傳應切換到的螢幕索引，或 None。"""
        target = self.target_for(yaw)
        if target is None or target == self.current:
            self.candidate = None
            return None
        # 死區：yaw 距區間邊界太近不算
        width = 2 * self.yaw_range / self.count
        pos = (self.yaw_range - yaw) % width
        if min(pos, width - pos) < self.dead_zone and self.current is not None:
            self.candidate = None
            return None
        if self.candidate != target:
            self.candidate = target
            self.candidate_since = now
            return None
        if now - self.candidate_since >= self.dwell:
            self.current = target
            self.candidate = None
            return target
        return None


def list_monitors():
    """Windows：回傳 [(left, top, right, bottom), ...] 由左至右；非 Windows 回傳 []。"""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    monitors = []

    class RECT(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                    ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

    def callback(hmon, hdc, lprect, lparam):
        r = lprect.contents
        monitors.append((r.left, r.top, r.right, r.bottom))
        return True

    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE,
                               ctypes.POINTER(RECT), wintypes.LPARAM)
    ctypes.windll.user32.EnumDisplayMonitors(None, None, proc(callback), 0)
    return sorted(monitors, key=lambda m: m[0])


def focus_monitor(index, monitors):
    """把焦點切到指定螢幕上最上層的視窗（Windows）。成功回傳 True。"""
    if sys.platform != "win32" or not (0 <= index < len(monitors)):
        return False
    import ctypes
    from ctypes import wintypes

    left, top, right, bottom = monitors[index]
    user32 = ctypes.windll.user32
    found = []

    def callback(hwnd, lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        cx = (rect.left + rect.right) // 2
        cy = (rect.top + rect.bottom) // 2
        if left <= cx < right and top <= cy < bottom and rect.right - rect.left > 200:
            found.append(hwnd)
            return False  # EnumWindows 由上至下，第一個即最上層
        return True

    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(proc(callback), 0)
    if not found:
        return False
    hwnd = found[0]
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    return bool(user32.SetForegroundWindow(hwnd))


class Receiver(threading.Thread):
    def __init__(self, port=PORT):
        super().__init__(daemon=True)
        self.port = port
        self.latest = None
        self.latest_at = 0.0
        self.count = 0
        self.error = None

    def run(self):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", self.port))
        except OSError as e:
            self.error = str(e)
            return
        while True:
            try:
                data, _addr = sock.recvfrom(4096)
                self.handle(data)
            except OSError:
                break

    def handle(self, data: bytes):
        """解析一筆姿態封包；格式不符靜默忽略。"""
        try:
            obj = json.loads(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return
        if isinstance(obj, dict) and obj.get("v") == 1:
            self.latest = obj
            self.latest_at = time.time()
            self.count += 1


def run_gui():
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Tk()
    root.title("AirPods 頭部追蹤 — Windows 伴侶")
    root.geometry("460x560")
    root.minsize(420, 520)

    receiver = Receiver()
    receiver.start()
    monitors = list_monitors()
    monitor = PostureMonitor()
    switcher = FocusSwitcher(len(monitors))
    offset = {"pitch": 0.0, "yaw": 0.0, "roll": 0.0}

    style = ttk.Style()
    try:
        style.theme_use("vista")
    except tk.TclError:
        pass

    pad = {"padx": 14, "pady": 4}
    status = ttk.Label(root, text="等待手機傳送姿態…（UDP 埠 %d）" % PORT, font=("", 11))
    status.pack(anchor="w", **pad)

    angles = ttk.Label(root, text="pitch —    yaw —    roll —", font=("", 15, "bold"))
    angles.pack(anchor="w", **pad)
    posture = ttk.Label(root, text="前傾 —    側傾 —    負荷估算 —", font=("", 12))
    posture.pack(anchor="w", **pad)
    verdict = ttk.Label(root, text="", font=("", 13, "bold"))
    verdict.pack(anchor="w", **pad)
    stats = ttk.Label(root, text="端正率 —    已久坐 —", font=("", 11))
    stats.pack(anchor="w", **pad)

    ttk.Separator(root).pack(fill="x", padx=14, pady=8)

    def calibrate():
        if receiver.latest:
            offset["pitch"] = receiver.latest.get("relPitch", 0.0)
            offset["yaw"] = receiver.latest.get("relYaw", 0.0)
            offset["roll"] = receiver.latest.get("relRoll", 0.0)
            status.config(text="已校準：目前姿勢定為正前方")

    ttk.Button(root, text="校準（坐直看前方後點）", command=calibrate).pack(anchor="w", **pad)

    frame = ttk.Frame(root)
    frame.pack(anchor="w", fill="x", **pad)
    ttk.Label(frame, text="前傾提醒閾值（度）").grid(row=0, column=0, sticky="w")
    thresh_var = tk.DoubleVar(value=20.0)
    ttk.Spinbox(frame, from_=10, to=45, increment=1, width=6,
                textvariable=thresh_var).grid(row=0, column=1, padx=6)
    ttk.Label(frame, text="持續秒數").grid(row=0, column=2, sticky="w")
    dwell_var = tk.DoubleVar(value=10.0)
    ttk.Spinbox(frame, from_=3, to=60, increment=1, width=6,
                textvariable=dwell_var).grid(row=0, column=3, padx=6)
    ttk.Label(frame, text="久坐提醒（分鐘）").grid(row=1, column=0, sticky="w")
    sed_var = tk.IntVar(value=45)
    ttk.Spinbox(frame, from_=15, to=90, increment=5, width=6,
                textvariable=sed_var).grid(row=1, column=1, padx=6)

    def reset_session():
        monitor.reset_session(time.time())
        status.config(text="久坐計時已重置")

    ttk.Button(root, text="重新計時（已起身活動）", command=reset_session).pack(anchor="w", **pad)

    ttk.Separator(root).pack(fill="x", padx=14, pady=8)
    focus_var = tk.BooleanVar(value=False)
    if len(monitors) >= 2:
        ttk.Checkbutton(root, text="轉頭切換螢幕焦點（%d 塊螢幕，停留 0.8 秒觸發）" % len(monitors),
                        variable=focus_var).pack(anchor="w", **pad)
    else:
        ttk.Checkbutton(root, text="轉頭切換螢幕焦點（目前單螢幕，已自動停用）",
                        variable=focus_var, state="disabled").pack(anchor="w", **pad)

    ttk.Label(root, text="用法：手機開「頭部追蹤」→ 橋接頁填本機局域網 IP → 開始傳送。\n"
                         "負荷為角度換算估算，僅供參考。關閉視窗即停止接收。",
              foreground="#666666").pack(anchor="w", **pad)

    def beep():
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            root.bell()

    def tick():
        now = time.time()
        monitor.tilt_threshold = thresh_var.get()
        monitor.dwell_seconds = dwell_var.get()
        monitor.sedentary_seconds = sed_var.get() * 60
        data = receiver.latest
        if receiver.error:
            status.config(text="UDP 綁定失敗：%s（埠 %d 可能被佔用）" % (receiver.error, PORT))
        elif data and now - receiver.latest_at < 2.0:
            rel_pitch = data.get("relPitch", 0.0) - offset["pitch"]
            rel_yaw = data.get("relYaw", 0.0) - offset["yaw"]
            rel_roll = data.get("relRoll", 0.0) - offset["roll"]
            forward = max(0.0, -rel_pitch)
            status.config(text="接收中（已收 %d 封包）" % receiver.count)
            angles.config(text="pitch %+.1f°    yaw %+.1f°    roll %+.1f°"
                               % (rel_pitch, rel_yaw, rel_roll))
            posture.config(text="前傾 %.1f°    側傾 %+.1f°    負荷估算 %.1f kg"
                                % (forward, rel_roll, neck_load_estimate(forward)))
            if forward > 30:
                verdict.config(text="前傾過多，抬頭休息一下", foreground="#c0392b")
            elif forward > 15:
                verdict.config(text="輕微前傾", foreground="#d4820a")
            elif abs(rel_roll) > 10:
                verdict.config(text="側傾偏多", foreground="#d4820a")
            else:
                verdict.config(text="姿勢端正", foreground="#1e8449")
            for event in monitor.update(now, forward, rel_roll):
                if event == "tilt_alert":
                    beep()
                    verdict.config(text="前傾已持續超標，抬頭！", foreground="#c0392b")
                elif event == "sedentary":
                    beep()
                    messagebox.showinfo("久坐提醒", "已連續坐了 %d 分鐘，起身活動一下。" % sed_var.get())
            if focus_var.get():
                target = switcher.update(now, rel_yaw)
                if target is not None:
                    focus_monitor(target, monitors)
        elif data:
            status.config(text="訊號中斷（手機切後台或離開局域網？）")
            verdict.config(text="")
        if monitor.session_start:
            seated = int(now - monitor.session_start)
            stats.config(text="端正率 %.0f%%    已久坐 %d 分 %d 秒"
                              % (monitor.good_rate, seated // 60, seated % 60))
        root.after(100, tick)

    tick()
    root.mainloop()


def selftest():
    # 頸椎負荷曲線
    assert abs(neck_load_estimate(0) - 5.0) < 0.01
    assert abs(neck_load_estimate(30) - 18.1) < 0.01
    assert neck_load_estimate(90) == 27.2

    # 前傾超標：閾值 20°、持續 10 秒才提醒，回正清除
    m = PostureMonitor(tilt_threshold=20, dwell_seconds=10, sedentary_minutes=45)
    assert m.update(0, 25, 0) == []
    assert m.update(9, 25, 0) == []
    assert m.update(10, 25, 0) == ["tilt_alert"]
    assert m.update(11, 25, 0) == []
    assert m.update(12, 5, 0) == ["tilt_clear"]

    # 久坐：45 分鐘到點提醒並重新計時
    m2 = PostureMonitor(sedentary_minutes=45)
    m2.update(0, 0, 0)
    assert m2.update(44 * 60, 0, 0) == []
    assert m2.update(45 * 60, 0, 0) == ["sedentary"]

    # 端正率
    m3 = PostureMonitor()
    m3.update(0, 0, 0)
    for t in range(1, 11):
        m3.update(t, 0, 0)       # 端正 10 秒
    for t in range(11, 21):
        m3.update(t, 40, 0)      # 前傾 10 秒
    assert 45 < m3.good_rate < 55, m3.good_rate

    # 焦點切換：雙螢幕、停留、死區、單螢幕停用
    s = FocusSwitcher(2)
    assert s.target_for(40) == 0 and s.target_for(-40) == 1
    assert s.update(0, 40) is None          # 開始停留
    assert s.update(0.5, 40) is None        # 未滿 0.8 秒
    assert s.update(0.9, 40) == 0           # 切到左屏
    assert s.update(1.0, -40) is None
    assert s.update(2.0, -40) == 1          # 切到右屏
    assert FocusSwitcher(1).update(0, 40) is None

    # 封包解析實測：模擬手機封包（含壞封包應被忽略）
    payload = {"v": 1, "ts": time.time(), "pitch": -12.0, "yaw": 8.0, "roll": 2.0,
               "relPitch": -12.0, "relYaw": 8.0, "relRoll": 2.0,
               "quat": [1, 0, 0, 0], "calibrated": True}
    r = Receiver(port=47899)
    for _ in range(5):
        r.handle(json.dumps(payload).encode())
    r.handle(b"not json")
    r.handle(json.dumps({"v": 2}).encode())
    assert r.count == 5 and r.latest["relPitch"] == -12.0, (r.count, r.latest)

    # 真 UDP 迴路（部分沙箱環境擋 UDP 發送，擋下時跳過並註明）
    udp_note = "真 UDP 迴路通過"
    try:
        r2 = Receiver(port=47899)
        r2.start()
        time.sleep(0.2)
        assert r2.error is None, r2.error
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for _ in range(5):
            sock.sendto(json.dumps(payload).encode(), ("127.0.0.1", 47899))
        time.sleep(0.3)
        assert r2.count == 5, r2.count
    except PermissionError:
        udp_note = "真 UDP 發送被執行環境擋下，已以封包解析實測替代"
    print("selftest OK：負荷曲線／超標提醒／久坐／端正率／焦點切換／封包解析全過；" + udp_note)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        run_gui()
