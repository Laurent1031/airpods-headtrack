# AirPods Head Track

AirPods 頭部追蹤：iPhone／iPad 原生應用讀取 AirPods 姿態（Apple 官方
`CMHeadphoneMotionManager`，約 25 Hz），Windows 伴侶程式經局域網 UDP 接收。
支援 AirPods 3／4、Pro 全系、Max 等帶傳感器型號。

## 功能

- **iOS／iPadOS 應用**（SwiftUI，零第三方依賴，繁體中文）：即時 pitch/yaw/roll
  與四元數、校準、肩頸姿勢（前傾／側傾／負荷估算／端正率／久坐提醒）、
  空間照片（全景隨轉頭平移，可選相簿照片）、UDP 橋接到 Windows。
- **Windows 伴侶**（Python 3 單檔 tkinter，零依賴）：即時角度、校準、
  前傾超標持續提醒（閾值與停留時間可調）、久坐提醒、
  轉頭切換多螢幕焦點（yaw 區間＋停留＋死區，預設關；單螢幕自動停用）。

## 協議

UDP 埠 **47800**，每封包一筆 JSON（UTF-8）：

```json
{"v":1,"ts":1734500000.0,"pitch":-12.0,"yaw":8.0,"roll":2.0,
 "relPitch":-12.0,"relYaw":8.0,"relRoll":2.0,
 "quat":[1,0,0,0],"calibrated":true}
```

角度單位度；pitch 正＝抬頭，yaw 正＝向左轉，roll 正＝向右側傾；
`rel*` 為手機端校準後相對角。

## 使用

1. Windows：`python headtrack_windows.py`（建議放 `E:\AirPodsHeadTrack\`，
   防火牆詢問時允許專用網路）。
2. iPhone／iPad 開應用 →「橋接」頁填電腦局域網 IP → 開始傳送。
   兩端須連同一 Wi-Fi；填 IP 比廣播穩。
3. 坐直看前方，任一端點「校準」定正前方。

## 已知限制

- 姿態約 25 Hz，水平角會緩慢漂移，需不時重新校準。
- iOS 後台／鎖屏時系統暫停讀取，監測與橋接需應用保持前台。
- 頸椎負荷為角度換算的經驗估算，不是醫學測量。
- Windows 無法直連讀取 AirPods 姿態，必須經 iPhone／iPad 橋接。

By [Laurent](https://github.com/Laurent1031).
