import type { Lang, StringKey } from './strings';

// Texts that differ on macOS: no administrator rights, no Windows Firewall,
// and updates are a manual download. Keys not listed here use STRINGS.
export const MAC_STRINGS: Partial<Record<StringKey, Record<Lang, string>>> = {
  'status.locate_pc_tooltip': {
    zh: '抓取此電腦的大概位置 (IP 定位, 通常為城市等級)',
    en: 'Detect this Mac\'s approximate location (IP geolocation, usually city-level)',
  },
  'status.locate_pc_ip_fallback_failed': {
    zh: 'IP 定位失敗了, 請手動在地圖上點擊位置',
    en: 'IP geolocation failed. Please pin the location manually on the map.',
  },
  'wifi.repair_confirm_body': {
    zh: '此動作會用 USB 重建 RemotePairing 記錄。過程中 iPhone 可能會跳「信任這台電腦」,請解鎖並按信任。\n\n確定要繼續嗎?',
    en: 'This rebuilds the RemotePairing record via USB. Your iPhone may show "Trust This Computer", unlock it and tap Trust.\n\nContinue?',
  },
  'wifi.tunnel_admin_hint': {
    zh: '必須先通過 USB 信任,並在 macOS 詢問時允許 LocWarp 使用「區域網路」。',
    en: 'Device must be paired via USB first. Allow LocWarp to use the local network when macOS asks.',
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
