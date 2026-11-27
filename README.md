# Heimnetz

Web-Oberfläche, die alle Geräte im lokalen Netz anzeigt – als Netzwerkkarte und als Tabelle,
mit Detailansicht pro Gerät. Nur Python-Standardbibliothek, keine Installation nötig.

```bash
python3 server.py                     # http://127.0.0.1:8088
python3 server.py --host 0.0.0.0      # im ganzen LAN erreichbar (ohne Login!)
python3 server.py --interval 120      # alle 2 min automatisch scannen (Standard 300 s)
```

**Quellen:** Ping-Sweep des eigenen Subnetzes, ARP/Neighbor-Tabelle (`ip neigh`), mDNS (`avahi-browse`,
`avahi-resolve`), Reverse-DNS, NetBIOS, UPnP/SSDP, Hersteller aus der IEEE-OUI-Liste (`/usr/share/ieee-data`)
und – falls installiert – Tailscale (`tailscale status --json`): VPN-Geräte erscheinen in einem eigenen
Bereich der Karte, LAN-Geräte im Tailnet werden zusammengeführt (Badge „TS“).

**Detailansicht:** Beim Öffnen werden gängige TCP-Ports geprüft, Web-Oberflächen (Titel/Server) und
SSH-Banner gelesen sowie 3× gepingt. Eigene Gerätenamen lassen sich vergeben.

Bekannte Geräte werden in `devices.json` gespeichert, so erscheinen auch Offline-Geräte mit „zuletzt gesehen“.
