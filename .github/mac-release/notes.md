LocWarp 的 Mac 版,支援 **M 系列晶片**(Intel 不支援)、macOS 13 以上;在 macOS 26 上測試過。移植自 [keezxc1223/locwarp](https://github.com/keezxc1223/locwarp)。

## 安裝

1. 下載下方的 `.dmg`,打開後把 LocWarp 拖進「應用程式」。
2. App 沒有 Apple 開發者簽章,在「終端機」執行一次下面這行,否則 macOS 會擋下(每次換新版都要再做一次):

   ```bash
   xattr -dr com.apple.quarantine /Applications/LocWarp.app
   ```

3. 打開 LocWarp。macOS 詢問是否允許使用區域網路時,按「允許」。

iPhone 需要先開啟開發者模式並掛載 DDI,見 [README](https://github.com/MbaoWang/locwarp-mac#安裝與前置設定)。

## 已知限制

- 蓋上 Mac 會睡眠並斷線;打開後會自動重連,但要自己再瞬移一次
- 換新版後如果連不上 iPhone,到「系統設定 → 隱私權與安全性 → 區域網路」把 LocWarp 關掉再打開,然後重開 App
- 沒有程式內更新,新版要從這裡下載
