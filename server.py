#!/usr/bin/env python3
"""Heimnetz – Übersicht aller Geräte im lokalen Netz.

Nur Python-Standardbibliothek. Nutzt (falls vorhanden): ip, ping, avahi-browse,
avahi-resolve und die IEEE-OUI-Datenbank aus /usr/share/ieee-data.

Start:  python3 server.py            -> http://127.0.0.1:8088
        python3 server.py --host 0.0.0.0 --port 8088 --interval 300
"""
import argparse
import csv
import hashlib
import html
import http.client
import ipaddress
import json
import re
import socket
import ssl
import subprocess
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
STATE_FILE = BASE / "devices.json"
STATIC = BASE / "static"
OUI_DIR = Path("/usr/share/ieee-data")

PORTS = {
    21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "HTTP",
    110: "POP3", 139: "NetBIOS", 143: "IMAP", 443: "HTTPS", 445: "SMB",
    548: "AFP", 554: "RTSP", 631: "IPP (Drucken)", 1883: "MQTT", 3000: "HTTP (alt)",
    3306: "MySQL", 3389: "RDP", 5000: "HTTP/UPnP", 5001: "HTTPS (alt)",
    5432: "PostgreSQL", 5900: "VNC", 6053: "ESPHome", 7000: "AirPlay",
    8000: "HTTP (alt)", 8008: "Chromecast", 8009: "Chromecast", 8080: "HTTP-Proxy",
    8123: "Home Assistant", 8443: "HTTPS (alt)", 8883: "MQTT/TLS", 9000: "HTTP (alt)",
    9100: "Drucker (RAW)", 32400: "Plex", 49000: "FRITZ!Box TR-064", 62078: "iPhone-Sync",
}
# Ports, auf denen nach Web-Oberflächen gesucht wird (Port, TLS)
HTTP_PORTS = [(80, False), (443, True), (8080, False), (8443, True), (8000, False), (8081, False),
              (8123, False), (8888, False), (3000, False), (4408, False), (4409, False),
              (5000, False), (9000, False), (10000, False)]

TYPE_LABELS = {
    "router": "Router", "computer": "Computer", "phone": "Smartphone/Tablet",
    "printer": "Drucker", "printer3d": "3D-Drucker", "tv": "TV/Medien", "speaker": "Lautsprecher",
    "nas": "NAS/Server", "iot": "IoT/Mikrocontroller", "smarthome": "Smart Home",
    "network": "Netzwerk (Switch/AP)", "camera": "Kamera", "unknown": "Unbekannt",
}
SERVICE_TYPES = [
    ("_octoprint", "printer3d"), ("_moonraker", "printer3d"), ("_prusalink", "printer3d"),
    ("_googlecast", "tv"), ("_airplay", "tv"), ("_androidtvremote", "tv"),
    ("_ipp", "printer"), ("_ipps", "printer"), ("_printer", "printer"),
    ("_pdl-datastream", "printer"), ("_uscan", "printer"), ("_scanner", "printer"),
    ("_sonos", "speaker"), ("_spotify-connect", "speaker"), ("_raop", "speaker"),
    ("_esphomelib", "iot"), ("_arduino", "iot"),
    ("_hap", "smarthome"), ("_matter", "smarthome"), ("_hue", "smarthome"),
    ("_home-assistant", "smarthome"),
    ("_companion-link", "phone"), ("_apple-mobdev2", "phone"),
    ("_adisk", "nas"), ("_afpovertcp", "nas"), ("_nfs", "nas"), ("_smb", "nas"),
    ("_workstation", "computer"), ("_ssh", "computer"), ("_sftp-ssh", "computer"),
    ("_rfb", "computer"),
]
VENDOR_TYPES = [
    ("raspberry", "iot"), ("espressif", "iot"), ("arduino", "iot"), ("allterco", "iot"),
    ("shelly", "iot"), ("tuya", "smarthome"), ("signify", "smarthome"),
    ("philips lighting", "smarthome"), ("ikea", "smarthome"), ("tado", "smarthome"),
    ("reolink", "camera"), ("hikvision", "camera"), ("dahua", "camera"), ("axis comm", "camera"),
    ("arlo", "camera"), ("ring llc", "camera"),
    ("avm", "network"), ("ubiquiti", "network"), ("tp-link", "network"), ("netgear", "network"),
    ("arris", "network"), ("zyxel", "network"), ("mikrotik", "network"), ("cisco", "network"),
    ("sonos", "speaker"), ("bose", "speaker"), ("synology", "nas"), ("qnap", "nas"),
    ("western digital", "nas"), ("brother", "printer"), ("canon", "printer"),
    ("epson", "printer"), ("hewlett", "printer"), ("lexmark", "printer"),
    ("kyocera", "printer"), ("roku", "tv"), ("lg electronics", "tv"), ("lg innotek", "tv"),
    ("sony", "tv"), ("nintendo", "tv"), ("intel", "computer"), ("dell", "computer"),
    ("lenovo", "computer"), ("asustek", "computer"), ("micro-star", "computer"),
    ("gigabyte", "computer"), ("liteon", "computer"), ("azurewave", "computer"),
    ("realtek", "computer"), ("apple", "phone"), ("samsung", "phone"), ("xiaomi", "phone"),
    ("huawei", "phone"), ("oneplus", "phone"), ("google", "tv"), ("amazon", "speaker"),
]


NAME_TYPES = [
    ("creality", "printer3d"), ("k1-", "printer3d"), ("k1c-", "printer3d"), ("prusa", "printer3d"),
    ("bambu", "printer3d"), ("octoprint", "printer3d"), ("klipper", "printer3d"), ("voron", "printer3d"),
    ("android_tv", "tv"), ("androidtv", "tv"), ("webos", "tv"), ("chromecast", "tv"),
    ("iphone", "phone"), ("ipad", "phone"), ("galaxy", "phone"), ("redmi", "phone"),
    ("pixel", "phone"), ("android", "phone"),
    ("macbook", "computer"), ("mac-mini", "computer"), ("imac", "computer"),
    ("thinkpad", "computer"), ("desktop-", "computer"), ("laptop", "computer"),
    ("fritz", "network"), ("repeater", "network"), ("switch", "network"),
    ("reolink", "camera"), ("camera", "camera"), ("kamera", "camera"),
    ("shelly", "iot"), ("esp32", "iot"), ("esp-", "iot"), ("tasmota", "iot"),
    ("homeassistant", "smarthome"), ("sonos", "speaker"), ("echo", "speaker"),
    ("soundsystem", "speaker"), ("speaker", "speaker"), ("hp-print", "printer"), ("direct-", "printer"),
    ("vodafone", "network"), ("telekom", "network"), ("o2-", "network"), ("unify", "network"),
    ("hotspot", "network"), ("homespot", "network"), ("tp-link", "network"), ("devolo", "network"),
]


# ---------------------------------------------------------------- Hilfen
def run(cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except subprocess.TimeoutExpired as e:
        out = e.stdout or b""
        return out.decode(errors="replace") if isinstance(out, bytes) else out
    except OSError:
        return ""


def ip_key(ip):
    try:
        return int(ipaddress.ip_address(ip))
    except ValueError:
        return 0


def now():
    return int(time.time())


# ---------------------------------------------------------------- Hersteller (OUI)
class OUI:
    def __init__(self):
        self.tables = {}  # Präfixlänge (Hex-Zeichen) -> {präfix: name}
        for fname in ("oui36.csv", "mam.csv", "oui.csv", "iab.csv"):
            p = OUI_DIR / fname
            if not p.exists():
                continue
            with p.open(encoding="utf-8", errors="replace") as f:
                for row in csv.DictReader(f):
                    a = (row.get("Assignment") or "").upper()
                    if a:
                        self.tables.setdefault(len(a), {})[a] = (row.get("Organization Name") or "").strip()

    def lookup(self, mac):
        h = mac.replace(":", "").upper()
        for n in sorted(self.tables, reverse=True):
            v = self.tables[n].get(h[:n])
            if v:
                return v
        return None


def mac_is_random(mac):
    try:
        return bool(int(mac.split(":")[0], 16) & 0x02)
    except (ValueError, IndexError):
        return False


# ---------------------------------------------------------------- Erkennung
def detect_network():
    out = run(["ip", "-4", "route", "show", "default"])
    dev = re.search(r"dev (\S+)", out)
    gw = re.search(r"via (\S+)", out)
    if not dev:
        raise RuntimeError("Keine Default-Route gefunden")
    dev = dev.group(1)
    m = re.search(r"inet (\S+)", run(["ip", "-4", "-o", "addr", "show", "dev", dev]))
    iface = ipaddress.ip_interface(m.group(1))
    try:
        mac = Path(f"/sys/class/net/{dev}/address").read_text().strip()
    except OSError:
        mac = None
    net = iface.network
    if net.prefixlen < 22:  # sehr große Netze: nur das /24 um die eigene IP
        net = ipaddress.ip_interface(f"{iface.ip}/24").network
    return {"dev": dev, "gateway": gw.group(1) if gw else None, "ip": str(iface.ip),
            "network": str(net), "mac": mac, "hostname": socket.gethostname()}


def connection_name(dev):
    """Name der aktiven Verbindung (z. B. WLAN-SSID) – für die Netzwerk-Beschriftung."""
    m = re.search(r"GENERAL.CONNECTION:(.+)", run(["nmcli", "-t", "-f", "GENERAL.CONNECTION", "dev", "show", dev]))
    name = m.group(1).strip() if m else ""
    if not name or name == "--":
        name = run(["iwgetid", "-r"]).strip()
    return name or None


def _nm_split(line):
    """nmcli -t -e yes: Felder durch ':' getrennt, ':' und '\\' im Wert escaped."""
    parts, cur, esc_ = [], "", False
    for ch in line:
        if esc_:
            cur += ch
            esc_ = False
        elif ch == "\\":
            esc_ = True
        elif ch == ":":
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return parts


def wifi_scan():
    """WLAN-Funkzellen in Reichweite (BSSIDs) über NetworkManager."""
    out = run(["nmcli", "-t", "-e", "yes", "-f", "IN-USE,BSSID,SSID,MODE,CHAN,FREQ,RATE,SIGNAL,SECURITY",
               "dev", "wifi", "list", "--rescan", "yes"], timeout=25)
    cells = []
    for line in out.splitlines():
        f = _nm_split(line)
        if len(f) < 9:
            continue
        inuse, bssid, ssid, mode, chan, freq, rate, signal, sec = f[:9]
        try:
            mhz = int(freq.split()[0])
        except (ValueError, IndexError):
            mhz = 0
        cells.append({
            "bssid": bssid.lower(), "ssid": ssid, "in_use": inuse.strip() == "*", "mode": mode,
            "chan": int(chan) if chan.isdigit() else None, "freq": mhz,
            "band": "6 GHz" if mhz >= 5925 else "5 GHz" if mhz >= 4900 else "2,4 GHz",
            "rate": rate, "signal": int(signal) if signal.isdigit() else 0,
            "security": sec.strip() or None,
        })
    return cells


def _mac_bytes(mac):
    try:
        b = [int(x, 16) for x in mac.split(":")]
    except (ValueError, AttributeError):
        return None
    if len(b) != 6:
        return None
    b[0] &= ~0x02  # lokal administrierte Variante (z. B. Gast-WLAN) wie Original behandeln
    return b


def bssid_owner(bssid, devices):
    """Gerät, zu dem eine BSSID gehört: Router/APs senden mit MACs, die sich von der LAN-MAC
    nur in einem Byte um wenige Stellen unterscheiden (gleicher Hersteller-Präfix)."""
    a = _mac_bytes(bssid)
    if not a:
        return None
    best = None
    for d in devices:
        b = _mac_bytes(d.get("mac"))
        if not b or a[:3] != b[:3]:
            continue
        diff = [(i, abs(x - y)) for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(diff) > 1 or (diff and diff[0][1] > 8):
            continue
        score = diff[0][1] if diff else 0
        if best is None or score < best[0]:
            best = (score, d)
    return best[1] if best else None


def ping(ip, count=1, wait=1):
    out = run(["ping", "-n", "-c", str(count), "-W", str(wait), ip], timeout=count * wait + 3)
    times = [float(t) for t in re.findall(r"time=([\d.]+)", out)]
    return round(sum(times) / len(times), 2) if times else None


def ping_sweep(net, own_ip):
    hosts = [str(h) for h in ipaddress.ip_network(net).hosts() if str(h) != own_ip]
    with ThreadPoolExecutor(128) as ex:
        return {ip: rtt for ip, rtt in zip(hosts, ex.map(ping, hosts)) if rtt is not None}


def read_neigh(dev):
    try:
        data = json.loads(run(["ip", "-j", "neigh", "show", "dev", dev]) or "[]")
    except json.JSONDecodeError:
        data = []
    v4, v6 = {}, {}
    for e in data:
        mac, state = e.get("lladdr"), e.get("state", [])
        if not mac or "FAILED" in state or "INCOMPLETE" in state:
            continue
        if ":" in e["dst"]:
            v6.setdefault(mac.lower(), []).append(e["dst"])
        else:
            v4[e["dst"]] = {"mac": mac.lower(), "state": state[0] if state else "?"}
    return v4, v6


def _avahi_unescape(s):
    return re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1))), s).replace("\\.", ".").replace("\\\\", "\\")


def mdns_browse(timeout=9):
    """-> ({ipv4: {host, services[]}}, {host: [ipv6...]})"""
    out = run(["avahi-browse", "-aprtk"], timeout=timeout)
    by_ip, v6 = {}, {}
    seen = set()
    for line in out.splitlines():
        if not line.startswith("="):
            continue
        parts = line.split(";", 9)
        if len(parts) < 10:
            continue
        _, _, _, name, stype, _, host, addr, port, txt = parts
        name, host = _avahi_unescape(name), _avahi_unescape(host)
        if ":" in addr:
            v6.setdefault(host, set()).add(addr.split("%")[0])
            continue
        key = (addr, name, stype)
        if key in seen:
            continue
        seen.add(key)
        txt_list = [_avahi_unescape(t) for t in re.findall(r'"((?:[^"\\]|\\.)*)"', txt)]
        d = by_ip.setdefault(addr, {"host": host, "services": []})
        d["services"].append({"name": name, "type": stype, "port": int(port or 0), "txt": txt_list})
    return by_ip, {h: sorted(a) for h, a in v6.items()}


def avahi_resolve(ips):
    if not ips:
        return {}
    res = {}
    for line in run(["avahi-resolve", "-a", *ips], timeout=6).splitlines():
        p = line.split("\t")
        if len(p) == 2:
            res[p[0]] = p[1].strip()  # ohne ".local" = kein echter mDNS-Name, wird verworfen
    return res


def reverse_dns(ip):
    try:
        name = socket.gethostbyaddr(ip)[0]
        return None if name == ip else name
    except OSError:
        return None


def netbios_name(ip, timeout=1.0):
    query = (b"\x13\x37\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x20"
             + b"CK" + b"A" * 30 + b"\x00\x00\x21\x00\x01")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(query, (ip, 137))
        data, _ = s.recvfrom(2048)
        n, off = data[56], 57
        for _ in range(n):
            name = data[off:off + 15].decode("ascii", "replace").strip()
            suffix, flags = data[off + 15], data[off + 16]
            if suffix == 0 and not flags & 0x80:
                return name
            off += 18
    except (OSError, IndexError):
        pass
    finally:
        s.close()
    return None


def ssdp_discover(own_ip, timeout=3.0):
    msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
           "MX: 2\r\nST: ssdp:all\r\n\r\n").encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    found = {}
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(own_ip))
        s.settimeout(0.4)
        for _ in range(2):
            s.sendto(msg, ("239.255.255.250", 1900))
        end = time.time() + timeout
        while time.time() < end:
            try:
                data, (ip, _) = s.recvfrom(4096)
            except socket.timeout:
                continue
            hdr = {}
            for line in data.decode(errors="replace").split("\r\n")[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    hdr[k.strip().lower()] = v.strip()
            d = found.setdefault(ip, {"locations": set(), "server": None})
            if hdr.get("location"):
                d["locations"].add(hdr["location"])
            d["server"] = d["server"] or hdr.get("server")
    except OSError:
        pass
    finally:
        s.close()
    return found


def upnp_describe(ip, info):
    res = {"server": info.get("server")}
    locs = [l for l in info["locations"] if urlparse(l).hostname == ip]
    for loc in sorted(locs)[:3]:
        try:
            with urllib.request.urlopen(loc, timeout=2) as r:
                root = ET.fromstring(r.read(200_000))
        except Exception:
            continue
        dev = next((e for e in root.iter() if e.tag.split("}")[-1] == "device"), None)
        if dev is None:
            continue
        for child in dev:
            tag = child.tag.split("}")[-1]
            if tag in ("friendlyName", "manufacturer", "modelName", "modelNumber",
                       "modelDescription", "presentationURL", "deviceType", "serialNumber") and child.text:
                res.setdefault(tag, child.text.strip())
        res["location"] = loc
        break
    return res


# ---------------------------------------------------------------- Tailscale
def _ts_time(v):
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return int(dt.timestamp()) if dt.year > 2000 else None
    except (ValueError, AttributeError):
        return None


def tailscale_status():
    """-> (tailnet-Info, [Knoten]) oder (None, []) wenn Tailscale fehlt/nicht läuft."""
    try:
        j = json.loads(run(["tailscale", "status", "--json"], timeout=6) or "{}")
    except json.JSONDecodeError:
        return None, []
    if j.get("BackendState") != "Running":
        return None, []
    users = {str(k): v.get("DisplayName") or v.get("LoginName") for k, v in (j.get("User") or {}).items()}
    nodes = []
    for is_self, p in [(True, j.get("Self") or {})] + [(False, p) for p in (j.get("Peer") or {}).values()]:
        ips = p.get("TailscaleIPs") or []
        cur = p.get("CurAddr") or ""
        nodes.append({
            "node_id": p.get("ID") or p.get("NodeID") or p.get("PublicKey", "")[-12:],
            "is_self": is_self,
            "host": p.get("HostName"),
            "dns": (p.get("DNSName") or "").rstrip(".") or None,
            "ipv4": next((i for i in ips if ":" not in i), None),
            "ipv6": next((i for i in ips if ":" in i), None),
            "os": p.get("OS"),
            "online": True if is_self else bool(p.get("Online")),
            "last_seen": _ts_time(p.get("LastSeen")),
            "created": _ts_time(p.get("Created")),
            "key_expiry": _ts_time(p.get("KeyExpiry")),
            "connection": None if is_self else ("direkt über " + cur) if cur
                          else ("über Relay (DERP " + (p.get("Relay") or "?") + ")") if p.get("Active")
                          else ("keine aktive Verbindung (Heim-Relay " + p["Relay"] + ")") if p.get("Relay") else None,
            "cur_addr_ip": cur.rsplit(":", 1)[0].strip("[]") if cur else None,
            "exit_node": bool(p.get("ExitNode")),
            "exit_node_option": bool(p.get("ExitNodeOption")),
            "rx": p.get("RxBytes"), "tx": p.get("TxBytes"),
            "user": users.get(str(p.get("UserID"))),
        })
    info = {"tailnet": (j.get("CurrentTailnet") or {}).get("Name"),
            "magic_dns": j.get("MagicDNSSuffix"), "version": j.get("Version")}
    return info, nodes


def _norm(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower().removesuffix(".local"))


OS_TYPES = {"android": "phone", "ios": "phone", "macos": "computer", "windows": "computer",
            "linux": "computer", "freebsd": "computer"}


# ---------------------------------------------------------------- Klassifikation
def classify(dev):
    if dev.get("is_gateway"):
        return "router"
    svc_types = [s["type"] for s in dev.get("services", [])]
    for s in dev.get("services", []):
        if s["type"] == "_device-info._tcp":
            model = next((t[6:] for t in s["txt"] if t.startswith("model=")), "")
            for pre, t in (("Mac", "computer"), ("iMac", "computer"), ("AppleTV", "tv"),
                           ("iPhone", "phone"), ("iPad", "phone"), ("AudioAccessory", "speaker"),
                           ("HomePod", "speaker"), ("RackMac", "nas")):
                if model.startswith(pre):
                    return t
    names = " ".join(filter(None, (dev.get("dns_name"), dev.get("mdns_name"), dev.get("netbios_name"),
                                   (dev.get("upnp") or {}).get("friendlyName")))).lower()
    for key, t in NAME_TYPES:
        if key in names:
            return t
    for prefix, t in SERVICE_TYPES:
        if any(st.startswith(prefix + ".") for st in svc_types):
            return t
    dt = (dev.get("upnp") or {}).get("deviceType", "")
    for key, t in (("InternetGatewayDevice", "network"), ("MediaRenderer", "tv"),
                   ("Printer", "printer"), ("MediaServer", "nas")):
        if key in dt:
            return t
    v = (dev.get("vendor") or "").lower()
    for key, t in VENDOR_TYPES:
        if key in v:
            return t
    if dev.get("is_self"):
        return "computer"
    ts_os = ((dev.get("tailscale") or {}).get("os") or "").lower()
    if ts_os in OS_TYPES:
        return OS_TYPES[ts_os]
    return "unknown"


def apply_type(dev):
    """Manuell gesetzter Typ hat Vorrang vor der automatischen Erkennung."""
    auto = dev.get("type_auto") or dev.get("type") or "unknown"
    dev["type"] = dev.get("type_override") if dev.get("type_override") in TYPE_LABELS else auto
    dev["type_label"] = TYPE_LABELS.get(dev["type"], "Unbekannt")
    dev["type_auto"] = auto


def n_name(dev):
    ts = dev.get("tailscale") or {}
    return ts.get("host") or (ts.get("dns") or "").split(".")[0] or dev.get("ip")


def best_name(dev):
    if dev.get("alias"):
        return dev["alias"]
    for k in ("dns_name", "mdns_name", "netbios_name"):
        if dev.get(k):
            return dev[k].removesuffix(".local").removesuffix(".fritz.box").removesuffix(".lan")
    if (dev.get("upnp") or {}).get("friendlyName"):
        return dev["upnp"]["friendlyName"]
    if dev.get("services"):
        return dev["services"][0]["name"]
    return dev.get("ip")


# ---------------------------------------------------------------- Scanner
# Felder, die "Liste neu aufbauen" überleben: eigene Angaben und gelernte Namen
# (mDNS/NetBIOS/DNS antworten nicht bei jedem Scan, z. B. Handys im Ruhezustand)
KEEP_ON_RESET = ("alias", "type_override", "mdns_name", "netbios_name", "dns_name", "services")


def migrate_v1(old):
    """Alte flache devices.json in Netze aufteilen (nach /24-Subnetz, VPN-Geräte separat).
    Phantom-Einträge ohne MAC, die noch als neu markiert sind, werden verworfen."""
    store = {"version": 2, "networks": {}, "tailscale": {}}
    groups = {}
    for did, d in old.items():
        if d.get("network") == "tailscale" or did.startswith("ts-"):
            store["tailscale"][did] = d
        elif did.startswith("ip-") and d.get("new"):
            continue
        elif d.get("ip"):
            subnet = str(ipaddress.ip_interface(d["ip"] + "/24").network)
            groups.setdefault(subnet, {})[did] = d
    for subnet, devs in groups.items():
        gw = next((d for d in devs.values() if d.get("is_gateway") and d.get("mac")), None)
        key = gw["mac"].replace(":", "") if gw else "net-" + subnet
        if not gw:  # fremdes Netz aus der alten, vermischten Liste: nichts mehr als "neu" markieren
            for d in devs.values():
                d["new"] = False
        store["networks"][key] = {
            "subnet": subnet, "gateway": gw["ip"] if gw else None,
            "gateway_mac": gw["mac"] if gw else None, "label": subnet,
            "first_seen": min(d.get("first_seen") or 0 for d in devs.values()),
            "last_seen": max(d.get("last_seen") or 0 for d in devs.values()), "devices": devs}
    return store


class Scanner:
    def __init__(self, interval):
        self.interval = interval
        self.oui = OUI()
        self.lock = threading.Lock()
        self.scanning = False
        self.phase = ""
        self.last_scan = None
        self.net = None
        self.error = None
        self.tailnet = None
        self.netkey = None          # Schlüssel des aktuell verbundenen Netzes
        self.ts_matched = set()     # Tailscale-Knoten, die gerade einem LAN-Gerät zugeordnet sind
        self.store = {"version": 2, "networks": {}, "tailscale": {}}
        if STATE_FILE.exists():
            try:
                data = json.loads(STATE_FILE.read_text())
                self.store = data if data.get("version") == 2 else migrate_v1(data)
            except (json.JSONDecodeError, AttributeError):
                pass
        self.ts = self.store["tailscale"]

    @property
    def network(self):
        return self.store["networks"].get(self.netkey)

    @property
    def devices(self):
        n = self.network
        return n["devices"] if n else {}

    def _get(self, did):
        return self.devices.get(did) or self.ts.get(did) or (self.network or {}).get("wifi", {}).get(did)

    def save(self):
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.store, indent=1, ensure_ascii=False))
        tmp.replace(STATE_FILE)

    def _select_network(self, net, neigh4, t):
        """Jedes Netz (erkannt an der MAC des Gateways) bekommt eine eigene Geräteliste."""
        gw_mac = (neigh4.get(net["gateway"]) or {}).get("mac") if net["gateway"] else None
        key = gw_mac.replace(":", "") if gw_mac else "net-" + net["network"]
        nets = self.store["networks"]
        if key not in nets:
            # aus alter Datei übernommenes Netz ohne bekannte Gateway-MAC, gleiches Subnetz
            old = next((k for k, n in nets.items() if not n.get("gateway_mac")
                        and n.get("subnet") == net["network"] and k.startswith("net-")), None)
            nets[key] = nets.pop(old) if old else {"first_seen": t, "devices": {}}
        n = nets[key]
        n.update({"subnet": net["network"], "gateway": net["gateway"], "gateway_mac": gw_mac,
                  "last_seen": t})
        n["label"] = connection_name(net["dev"]) or n.get("label") or net["network"]
        self.netkey = key
        return n

    def reset_network(self):
        """Geräteliste des aktuellen Netzes verwerfen und neu scannen.
        Eigene Namen, Gerätetypen und gelernte Netzwerknamen bleiben (per Geräte-ID) erhalten –
        sie werden übernommen, sobald das Gerät wieder auftaucht."""
        with self.lock:
            if self.scanning or not self.network:
                return False
            n = self.network
            manual = n.setdefault("manual", {})
            for did, d in n["devices"].items():
                # auch ohne gemerkte Felder: ein bekanntes Gerät gilt beim Wiederauftauchen nicht als neu
                manual[did] = {**manual.get(did, {}), **{k: d[k] for k in KEEP_ON_RESET if d.get(k)}}
            for did, d in n.get("wifi", {}).items():
                manual[did] = {**manual.get(did, {}), **{k: d[k] for k in ("alias", "type_override") if d.get(k)}}
            n["devices"] = {}
            n["wifi"] = {}
            # VPN-Geräte: nur den Neu-Status zurücksetzen
            for d in self.ts.values():
                d["new"] = False
            self.save()
        return self.start_scan()

    def start_scan(self):
        with self.lock:
            if self.scanning:
                return False
            self.scanning = True
        threading.Thread(target=self._scan, daemon=True).start()
        return True

    def loop(self):
        while True:
            self.start_scan()
            time.sleep(self.interval)

    def _scan(self):
        try:
            self.error = None
            self.phase = "Netz erkennen"
            net = self.net = detect_network()
            self.phase = "Ping-Sweep, mDNS & UPnP"
            with ThreadPoolExecutor(5) as ex:
                f_ping = ex.submit(ping_sweep, net["network"], net["ip"])
                f_mdns = ex.submit(mdns_browse)
                f_ssdp = ex.submit(ssdp_discover, net["ip"])
                f_ts = ex.submit(tailscale_status)
                f_wifi = ex.submit(wifi_scan)
                rtts, (mdns, mdns_v6), ssdp = f_ping.result(), f_mdns.result(), f_ssdp.result()
                self.tailnet, ts_nodes = f_ts.result()
            self.phase = "ARP-Tabelle"
            neigh4, neigh6 = read_neigh(net["dev"])
            netw = ipaddress.ip_network(net["network"])
            t = now()
            netinfo = self._select_network(net, neigh4, t)

            online = {ip for ip in rtts}
            online |= {ip for ip, n in neigh4.items() if n["state"] in ("REACHABLE", "PERMANENT")}
            online |= {ip for ip in list(mdns) + list(ssdp) if ip in neigh4}
            online = {ip for ip in online if ipaddress.ip_address(ip) in netw}
            # ohne MAC (kein ARP-Eintrag) ist ein Gerät nicht direkt im LAN – z. B. nur über
            # VPN/Routing erreichbar. Solche Treffer würden sonst als Phantom-Duplikate auftauchen.
            online = {ip for ip in online if ip in neigh4}
            online.add(net["ip"])

            self.phase = "Namen auflösen"
            ips = sorted(online, key=ip_key)
            with ThreadPoolExecutor(64) as ex:
                rdns = dict(zip(ips, ex.map(reverse_dns, ips)))
                nb = dict(zip(ips, ex.map(netbios_name, ips)))
                upnp = dict(zip(ssdp, ex.map(lambda ip: upnp_describe(ip, ssdp[ip]), ssdp)))
            ares = avahi_resolve([ip for ip in ips if ip not in mdns and ip != net["ip"]])
            self.phase = "Web-Oberflächen suchen"
            with ThreadPoolExecutor(32) as ex:
                webs = dict(zip(ips, ex.map(web_scan, ips)))

            devices = netinfo["devices"]
            manual = netinfo.get("manual", {})
            first_run = not devices  # beim ersten Scan eines Netzes ist nichts "neu"
            seen_ids = set()
            for ip in ips:
                if ip == net["ip"]:
                    mac = net["mac"]
                else:
                    mac = (neigh4.get(ip) or {}).get("mac")
                did = mac.replace(":", "") if mac else "ip-" + ip.replace(".", "-")
                seen_ids.add(did)
                if did not in devices:
                    devices[did] = {"id": did, "first_seen": t, "new": not (first_run or did in manual),
                                    **manual.get(did, {})}
                d = devices[did]
                m = mdns.get(ip, {})
                mdns_host = m.get("host") or ares.get(ip)
                if mdns_host and not mdns_host.endswith(".local"):
                    mdns_host = None
                if ip == net["ip"] and not mdns_host:
                    mdns_host = net["hostname"] + ".local"
                d.update({
                    "ip": ip, "mac": mac, "online": True, "last_seen": t,
                    "rtt": rtts.get(ip), "arp_state": (neigh4.get(ip) or {}).get("state"),
                    "vendor": self.oui.lookup(mac) if mac else None,
                    "mac_random": mac_is_random(mac) if mac else False,
                    # Namen bleiben erhalten, falls ein Dienst diesmal nicht antwortet
                    "dns_name": rdns.get(ip) or (net["hostname"] if ip == net["ip"] else None) or d.get("dns_name"),
                    "mdns_name": mdns_host or d.get("mdns_name"),
                    "netbios_name": nb.get(ip) or d.get("netbios_name"),
                    "is_gateway": ip == net["gateway"], "is_self": ip == net["ip"],
                })
                if m.get("services"):
                    d["services"] = sorted(m["services"], key=lambda s: s["type"])
                d["web"] = webs.get(ip, [])
                if ip in upnp:
                    d["upnp"] = upnp[ip]
                v6 = set(neigh6.get(mac, [])) | set(mdns_v6.get(d["mdns_name"], []))
                if v6:
                    d["ipv6"] = sorted(v6)
                d["type_auto"] = classify(d)
                apply_type(d)
                d["name"] = best_name(d)
            self._merge_tailscale(ts_nodes, netw, seen_ids, first_run, t)
            self._merge_wifi(f_wifi.result(), netinfo, t)
            for did, d in list(devices.items()) + list(self.ts.items()):
                if did not in seen_ids:
                    d["online"] = False
                    d["rtt"] = None
            self.last_scan = t
            self.save()
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
        finally:
            self.phase = ""
            self.scanning = False

    def _merge_tailscale(self, nodes, netw, seen_ids, first_run, t):
        """Tailscale-Knoten einem LAN-Gerät zuordnen (Self, direkte LAN-Verbindung oder gleicher
        Name) – sonst als eigenes Tailscale-Gerät führen."""
        lan = [d for d in self.devices.values() if d.get("network") != "tailscale" and d["id"] in seen_ids]
        by_ip = {d["ip"]: d for d in lan}
        by_name = {}
        for d in lan:
            for k in ("dns_name", "mdns_name", "netbios_name"):
                if d.get(k):
                    by_name.setdefault(_norm(d[k]), d)
        ts_only = []
        self.ts_matched = set()
        # Beim ersten Einbinden von Tailscale ist kein VPN-Gerät "neu" – ebenso wenig ein Knoten,
        # der in irgendeinem Netz schon als LAN-Gerät bekannt ist (z. B. raspi500 unterwegs)
        first_ts = not self.ts
        known = {d["tailscale"]["node_id"] for n in self.store["networks"].values()
                 for d in n["devices"].values() if d.get("tailscale")}
        for n in nodes:
            target = None
            if n["is_self"]:
                target = next((d for d in lan if d.get("is_self")), None)
            if not target and n["cur_addr_ip"]:
                try:
                    if ipaddress.ip_address(n["cur_addr_ip"]) in netw:
                        target = by_ip.get(n["cur_addr_ip"])
                except ValueError:
                    pass
            if not target:
                target = by_name.get(_norm(n["host"])) or by_name.get(_norm((n["dns"] or "").split(".")[0]))
            if target:
                self.ts_matched.add(n["node_id"])
                target["tailscale"] = n
                target["type_auto"] = classify(target)
                apply_type(target)
                continue
            did = "ts-" + re.sub(r"[^\w-]", "", str(n["node_id"]))
            seen_ids.add(did)
            d = self.ts.setdefault(did, {"id": did, "first_seen": t,
                                         "new": not (first_run or first_ts or n["node_id"] in known)})
            d.update({"network": "tailscale", "tailscale": n, "ip": n["ipv4"], "mac": None,
                      "online": n["online"], "dns_name": n["dns"], "vendor": None,
                      "last_seen": t if n["online"] else (n["last_seen"] or d.get("last_seen")),
                      "rtt": None, "ipv6": [n["ipv6"]] if n["ipv6"] else []})
            if not n["online"]:
                d["web"] = d.get("web", [])
            ts_only.append(d)
        # Web-Oberflächen der erreichbaren Tailscale-Geräte
        reach = [d for d in ts_only if d["online"] and d["ip"]]
        with ThreadPoolExecutor(16) as ex:
            for d, web in zip(reach, ex.map(lambda d: web_scan(d["ip"]), reach)):
                d["web"] = web
        for d in ts_only:
            d["type_auto"] = classify(d)
            apply_type(d)
            d["name"] = d.get("alias") or n_name(d)

    def _merge_wifi(self, cells, netinfo, t):
        """WLANs in Reichweite: je SSID ein Eintrag (versteckte Netze je BSSID), mit allen
        Funkzellen und – falls erkennbar – dem LAN-Gerät, das sie aussendet."""
        wifi = netinfo.setdefault("wifi", {})
        first = not wifi
        lan = list(netinfo["devices"].values())
        groups = {}
        for c in cells:
            o = bssid_owner(c["bssid"], lan)
            c["owner"] = o["id"] if o else None
            c["vendor"] = self.oui.lookup(c["bssid"]) or self.oui.lookup(
                ":".join(f"{x:02x}" for x in _mac_bytes(c["bssid"])))
            # gleiche SSID von verschiedenen Besitzern (z. B. "Vodafone Hotspot" vom eigenen
            # Router und vom Nachbarn) getrennt halten
            key = ("ssid:" + c["ssid"] + ("|" + c["owner"] if c["owner"] else "")) if c["ssid"] \
                else "bssid:" + c["bssid"]
            groups.setdefault(key, []).append(c)
        seen = set()
        for key, cs in groups.items():
            did = "wifi-" + hashlib.sha1(key.encode()).hexdigest()[:10]
            seen.add(did)
            cs.sort(key=lambda c: -c["signal"])
            top = cs[0]
            owners = list(dict.fromkeys(c["owner"] for c in cs if c["owner"]))
            if did not in wifi:
                # nur gut empfangbare WLANs als "neu" markieren – schwache Nachbarnetze kommen und gehen
                manual = netinfo.get("manual", {})
                wifi[did] = {"id": did, "first_seen": t, **manual.get(did, {}),
                             "new": not (first or did in manual) and top["signal"] >= 40}
            d = wifi[did]
            ssid = top["ssid"]
            d.update({
                "network": "wifi", "ip": None, "mac": top["bssid"], "vendor": top["vendor"],
                "mac_random": False, "online": True, "last_seen": t, "missed": 0, "rtt": None,
                "wifi": {"ssid": ssid, "hidden": not ssid, "security": top["security"],
                         "open": not any(c["security"] for c in cs),
                         "own": any(c["in_use"] for c in cs) or (ssid and ssid == netinfo.get("label")),
                         "signal": top["signal"], "bssids": cs, "owners": owners},
            })
            owner = netinfo["devices"].get(owners[0]) if owners else None
            d["type_auto"] = (owner or {}).get("type") or classify(
                {"dns_name": ssid, "vendor": top["vendor"]})
            if d["type_auto"] == "unknown":
                d["type_auto"] = "network"
            apply_type(d)
            d["name"] = d.get("alias") or ssid or f"(verborgenes WLAN {top['bssid']})"
        for did, d in wifi.items():
            if did not in seen:
                d["missed"] = d.get("missed", 0) + 1
                if d["missed"] >= 3:  # erst nach 3 Scans ohne Empfang als weg markieren
                    d["online"] = False
                    d["wifi"]["signal"] = 0

    # --- Detail-Probe für ein Gerät
    def probe(self, did):
        d = self._get(did)
        if not d:
            return None
        ip = d.get("ip")
        if not ip:
            return None

        def check(port):
            try:
                with socket.create_connection((ip, port), timeout=0.8):
                    return port
            except OSError:
                return None

        with ThreadPoolExecutor(48) as ex:
            f_rtt = ex.submit(ping, ip, 3, 1)
            open_ports = sorted(p for p in ex.map(check, PORTS) if p)
        web = web_scan(ip)
        d["web"] = web
        res = {"time": now(), "rtt": f_rtt.result(),
               "ports": [{"port": p, "service": PORTS[p]} for p in open_ports],
               "http": web, "ssh": None}
        if 22 in open_ports:
            try:
                with socket.create_connection((ip, 22), timeout=1.5) as s:
                    s.settimeout(1.5)
                    res["ssh"] = s.recv(256).decode(errors="replace").strip()
            except OSError:
                pass
        d["probe"] = res
        self.save()
        return res

    def set_alias(self, did, alias):
        d = self._get(did)
        if not d:
            return None
        d["alias"] = alias.strip()[:64] or None
        d["name"] = best_name(d)
        self.save()
        return d

    def set_type(self, did, t):
        d = self._get(did)
        if not d:
            return None
        d["type_override"] = t if t in TYPE_LABELS else None
        apply_type(d)
        self.save()
        return d

    def acknowledge(self, did):
        d = self._get(did)
        if not d:
            return None
        if d.get("new"):
            d["new"] = False
            self.save()
        return d

    def snapshot(self):
        n = self.network
        ts = [d for d in self.ts.values() if d["tailscale"]["node_id"] not in self.ts_matched]
        wifi = list((n or {}).get("wifi", {}).values())
        devs = sorted(list(self.devices.values()) + ts + wifi, key=lambda d: ip_key(d.get("ip") or "0.0.0.0"))
        nets = [{"key": k, "label": v.get("label"), "subnet": v.get("subnet"), "current": k == self.netkey,
                 "devices": len(v["devices"]), "last_seen": v.get("last_seen")}
                for k, v in self.store["networks"].items()]
        return {"meta": {"network": self.net, "scanning": self.scanning, "phase": self.phase,
                         "netinfo": {"key": self.netkey, "label": n.get("label"),
                                     "first_seen": n.get("first_seen")} if n else None,
                         "networks": nets,
                         "last_scan": self.last_scan, "interval": self.interval,
                         "error": self.error, "type_labels": TYPE_LABELS,
                         "tailnet": self.tailnet},
                "devices": devs}


def web_scan(ip):
    """Sucht Web-Oberflächen: Port offen + echte HTTP-Antwort, die nach einer UI aussieht."""
    def one(pt):
        port, tls = pt
        try:
            socket.create_connection((ip, port), timeout=0.6).close()
        except OSError:
            return None
        info = http_info(ip, port, tls)
        # 4xx/5xx ohne Titel sind meist APIs/AirPlay o.ä. – 401 (Login) ist dagegen eine echte UI
        if not info or (info["status"] >= 400 and info["status"] != 401 and not info["title"]):
            return None
        return info
    with ThreadPoolExecutor(len(HTTP_PORTS)) as ex:
        found = [w for w in ex.map(one, HTTP_PORTS) if w]
    # http->https-Weiterleitung auf denselben Host: nur das HTTPS-Ziel zeigen
    https_ports = {w["port"] for w in found if w["url"].startswith("https")}
    found = [w for w in found if not (w["redirect"] and w["redirect"].startswith(f"https://{ip}")
                                      and urlparse(w["redirect"]).port in (None, *https_ports)
                                      and https_ports)]
    return found


def http_info(ip, port, tls):
    try:
        if tls:
            c = http.client.HTTPSConnection(ip, port, timeout=2.5, context=ssl._create_unverified_context())
        else:
            c = http.client.HTTPConnection(ip, port, timeout=2.5)
        c.request("GET", "/", headers={"User-Agent": "heimnetz/1.0"})
        r = c.getresponse()
        body = r.read(65536).decode(errors="replace")
        c.close()
    except Exception:
        return None
    t = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
    default = (tls and port == 443) or (not tls and port == 80)
    url = f"{'https' if tls else 'http'}://{ip}{'' if default else f':{port}'}/"
    return {"port": port, "tls": tls, "url": url,
            "status": r.status, "server": r.getheader("Server"),
            "title": html.unescape(re.sub(r"\s+", " ", t.group(1))).strip()[:120] if t else None,
            "redirect": r.getheader("Location")}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    scanner: Scanner = None

    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            body = (STATIC / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/devices":
            self._json(self.scanner.snapshot())
        elif m := re.fullmatch(r"/api/device/([\w-]+)/probe", path):
            res = self.scanner.probe(m.group(1))
            self._json(res if res else {"error": "unbekannt"}, 200 if res else 404)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/scan":
            self._json({"started": self.scanner.start_scan()})
        elif path == "/api/reset":
            self._json({"started": self.scanner.reset_network()})
        elif m := re.fullmatch(r"/api/device/([\w-]+)/type", path):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                t = json.loads(self.rfile.read(n) or b"{}").get("type") or ""
            except json.JSONDecodeError:
                t = ""
            d = self.scanner.set_type(m.group(1), str(t))
            self._json(d if d else {"error": "unbekannt"}, 200 if d else 404)
        elif m := re.fullmatch(r"/api/device/([\w-]+)/ack", path):
            d = self.scanner.acknowledge(m.group(1))
            self._json(d if d else {"error": "unbekannt"}, 200 if d else 404)
        elif m := re.fullmatch(r"/api/device/([\w-]+)/alias", path):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                alias = json.loads(self.rfile.read(n) or b"{}").get("alias", "")
            except json.JSONDecodeError:
                alias = ""
            d = self.scanner.set_alias(m.group(1), str(alias))
            self._json(d if d else {"error": "unbekannt"}, 200 if d else 404)
        else:
            self._json({"error": "not found"}, 404)


def main():
    ap = argparse.ArgumentParser(description="Heimnetz-Geräteübersicht")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8088)
    ap.add_argument("--interval", type=int, default=300, help="Sekunden zwischen Scans")
    a = ap.parse_args()
    Handler.scanner = Scanner(a.interval)
    threading.Thread(target=Handler.scanner.loop, daemon=True).start()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"Heimnetz läuft auf http://{a.host}:{a.port}/")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
