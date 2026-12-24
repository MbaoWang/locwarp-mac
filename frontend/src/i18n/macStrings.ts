import type { Lang, StringKey } from './strings';

// Texts that differ on macOS: no administrator rights, no Windows Firewall,
// and updates are a manual download. Keys not listed here use STRINGS.
export const MAC_STRINGS: Partial<Record<StringKey, Record<Lang, string>>> = {
  'status.locate_pc_tooltip': {
    zh: '抓取這台 Mac 的目前位置 (macOS 定位服務, 會有誤差)',
    en: 'Detect this Mac\'s location with Location Services (some inaccuracy expected)',
  },
  'status.locate_pc_denied': {
    zh: 'macOS 沒有允許 LocWarp 使用定位服務。請到 系統設定 → 隱私權與安全性 → 定位服務, 開啟「定位服務」並打開 LocWarp, 再試一次。已經是打開的話, 請關掉再開一次',
    en: 'macOS has not allowed LocWarp to use Location Services. Go to System Settings → Privacy & Security → Location Services, turn on Location Services and LocWarp, then try again. If LocWarp is already on, turn it off and on again.',
  },
  'status.locate_pc_source_wifi': {
    zh: '來源: macOS 定位服務 (Wi-Fi)',
    en: 'Source: macOS Location Services (Wi-Fi)',
  },
  'status.locate_pc_ip_fallback_failed': {
    zh: 'macOS 定位服務跟 IP 定位都失敗了, 請手動在地圖上點擊位置',
    en: 'Location Services and IP positioning both failed. Please pin the location manually on the map.',
  },
  'wifi.warning_body': {
    zh: '本 WiFi Tunnel(USB 拔除)模式透過 pymobiledevice3 的 RemotePairing 協議與 iOS 裝置建立 TLS-PSK 加密通道,再於其上封裝 TCP tunnel 以存取 RemoteXPC / RSD 服務。需 Python 3.13+ 的原生 TLS-PSK 支援,且必須先經 USB 配對、取得 remote pair record 方可使用。\n\n由於各家網路卡驅動、VPN 客戶端、第三方防火牆、路由器 mDNS/Bonjour 支援與作業系統修補等級差異,此模式並非在所有電腦上皆能穩定建立 Tunnel,部分環境可能出現以下情況:\n\n• RemotePairing 握手失敗或 RSD 連線逾時\n• 裝置 IP/Port 無法被自動探索\n• macOS 沒有允許 LocWarp 使用「區域網路」\n• iPhone 螢幕鎖定或 WiFi 瞬斷時 tunnel 斷線須重連\n\n若您的環境無法成功建立 Tunnel,建議改用 USB 連線;USB 模式透過 usbmuxd 相容性最佳且不需此側欄。',
    en: 'WiFi Tunnel (USB-free) mode uses pymobiledevice3\'s RemotePairing protocol to open a TLS-PSK encrypted channel with the iOS device, then layers a TCP tunnel on top for access to RemoteXPC / RSD services. Python 3.13+ is required (for native TLS-PSK) and the device must have been paired over USB first so that a remote pair record exists.\n\nBecause NIC drivers, VPN clients, third-party firewalls, router mDNS/Bonjour behavior and OS patch levels vary widely, this mode does not work reliably on every computer. In some environments you may see:\n\n• RemotePairing handshake failure or RSD connection timeout\n• Device IP/port cannot be auto-discovered\n• macOS has not allowed LocWarp to use the local network\n• Tunnel drops and needs reconnection when the iPhone screen locks or Wi-Fi briefly fluctuates\n\nIf the tunnel cannot be established in your environment, please use a USB connection instead, USB mode goes through usbmuxd, has the best compatibility, and does not require this panel.',
  },
  'map.device_disconnected': {
    zh: 'iPhone 已斷線。解鎖 iPhone 或插上 USB, 就會自動重新連線',
    en: 'The iPhone is disconnected. Unlock it or plug in USB and it reconnects by itself',
  },
  'wifi.repair_confirm_body': {
    zh: '此動作會用 USB 重建 RemotePairing 記錄。過程中 iPhone 可能會跳「信任這台電腦」,請解鎖並按信任。\n\n確定要繼續嗎?',
    en: 'This rebuilds the RemotePairing record via USB. Your iPhone may show "Trust This Computer", unlock it and tap Trust.\n\nContinue?',
  },
  'wifi.tunnel_admin_hint': {
    zh: '必須先通過 USB 信任,並在 macOS 詢問時允許 LocWarp 使用「區域網路」。',
    en: 'Device must be paired via USB first. Allow LocWarp to use the local network when macOS asks.',
  },
  'wifi.diag_tooltip': {
    zh: '逐項檢查網路、區域網路權限與配對,找出連不上的原因',
    en: 'Checks the network, local network permission and pairing one by one to find why it will not connect',
  },
  'wifi.diag_send_fail': {
    zh: '送不出去,可能是 macOS 沒有允許 LocWarp 使用區域網路',
    en: 'Queries cannot be sent, macOS may not have allowed LocWarp to use the local network',
  },
  'wifi.diag_v_phone_unreachable_body': {
    zh: '常見原因:\n1. macOS 沒有允許區域網路。到 Mac 的系統設定 → 隱私權與安全性 → 區域網路,打開 LocWarp 後重新開啟 App\n2. IP 填錯或已經變了。到 iPhone 的設定 → Wi-Fi → (i) 確認「IP 位址」\n3. 路由器開了「AP 隔離」,或 iPhone 連的是訪客網路,裝置之間不能互連\n4. iPhone 鎖定太久,WiFi 進入休眠。解鎖後再診斷一次',
    en: 'Common causes:\n1. macOS has not allowed local network access. On the Mac: System Settings → Privacy & Security → Local Network, turn on LocWarp and reopen the app\n2. The IP is wrong or has changed. Check it on the iPhone: Settings → Wi-Fi → (i) → IP Address\n3. The router has AP isolation on, or the iPhone is on a guest network, so devices cannot talk to each other\n4. The iPhone has been locked for a while and its Wi-Fi is asleep. Unlock it and run this again',
  },
  'wifi.diag_v_mdns_send_blocked_body': {
    zh: '到 Mac 的系統設定 → 隱私權與安全性 → 區域網路,打開 LocWarp 後重新開啟 App。已經打開的話,請暫時關閉 VPN 或防火牆軟體再試。',
    en: 'On the Mac, go to System Settings → Privacy & Security → Local Network, turn on LocWarp and reopen the app. If it is already on, turn off your VPN or firewall software for a moment and try again.',
  },
  'update.idle_note': {
    zh: 'Mac 版不能在程式內更新。請從下方連結下載新版 DMG,拖進「應用程式」覆蓋舊版,座標與設定都會保留。',
    en: 'The Mac version cannot update itself. Download the new DMG from the link below and drag it into Applications over the old one. Coordinates and settings are kept.',
  },
};
