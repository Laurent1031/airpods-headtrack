# AirPods 頭部追蹤 WORKLOG

## 2026-12-18 第一版
- Laurent 拍板：不加薩克斯相關；Windows、iPad、iPhone 都能用。
- 架構：iOS/iPadOS 通用 SwiftUI 應用（CMHeadphoneMotionManager 約 25 Hz）
  當傳感器＋自身功能；Windows 伴侶 Python tkinter 單檔，UDP 47800 接收 JSON。
  Win10 無法直連 AirPods 姿態，故必須橋接（PodMotion 需 Win11＋接管藍牙，不採用）。
- iOS：總覽（連接狀態、相對/原始角、四元數、校準、後台限制註明）、
  肩頸（前傾/側傾/負荷估算標明估算/端正率/久坐計時+本地通知）、
  空間照片（內置程式繪製全景 3600×900，可選相簿照片）、
  橋接（IP 或廣播、25 Hz JSON、傳送計數與錯誤顯示）。
  部署目標 iOS 17.0、TARGETED_DEVICE_FAMILY 1,2、bundle com.laurent.airpodsheadtrack。
- Windows：即時角度、校準偏移、前傾超標（閾值/停留可調，蜂鳴）、久坐提醒、
  端正率、多螢幕焦點切換（EnumDisplayMonitors＋EnumWindows/SetForegroundWindow，
  yaw 區間＋0.8 秒停留＋5° 死區，預設關，單螢幕自動停用）。
- 驗證：Windows 端 --selftest 本機（沙箱擋 UDP 發送，以封包解析實測替代）
  與 Laurent 筆電真機（Python 3.14，E:\AirPodsHeadTrack\）均全過，
  真機含真 UDP 迴路 5/5 封包。
- 待驗：iOS CI 編譯 IPA、AltStore 裝機後 AirPods Pro 3 實機姿態與橋接。
