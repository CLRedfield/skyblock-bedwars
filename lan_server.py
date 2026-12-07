#!/usr/bin/env python3
"""
浮空方块：起床大乱斗 2D — 零依赖局域网联机服务器 (Pure Python 3 Stdlib)
无需 pip install 任何第三方库！直接运行：
    python3 lan_server.py
同一 Wi-Fi / 校园网 / 手机热点下的同学用浏览器打开终端打印的 http://<局域网IP>:8080 即可输入房间号秒连对战！
"""
import asyncio
import base64
import hashlib
import os
import socket
import struct
import urllib.parse

PORT = int(os.environ.get("PORT", "8080"))
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")

# ROOMS[room_id] = {"peers": [writer, ...]}
ROOMS = {}


def get_lan_ips():
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    return sorted(ips) or ["127.0.0.1"]


def encode_ws_frame(text: str) -> bytes:
    payload = text.encode("utf-8")
    n = len(payload)
    header = bytearray([0x81])  # FIN + text frame
    if n < 126:
        header.append(n)
    elif n < 65536:
        header.append(126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", n))
    return bytes(header) + payload


async def read_ws_frame(reader: asyncio.StreamReader):
    head = await reader.readexactly(2)
    opcode = head[0] & 0x0F
    masked = (head[1] & 0x80) != 0
    length = head[1] & 0x7F
    if length == 126:
        length = struct.unpack("!H", await reader.readexactly(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", await reader.readexactly(8))[0]
    mask_key = await reader.readexactly(4) if masked else b""
    data = bytearray(await reader.readexactly(length))
    if masked:
        for i in range(length):
            data[i] ^= mask_key[i % 4]
    if opcode == 0x8:
        return None
    if opcode == 0x9:
        return ("__ping__", bytes(data))
    return data.decode("utf-8", errors="replace")


async def handle_conn(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    try:
        raw_req = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10)
    except Exception:
        writer.close()
        return

    lines = raw_req.decode("utf-8", errors="replace").split("\r\n")
    if not lines:
        writer.close()
        return
    parts = lines[0].split(" ")
    path = parts[1] if len(parts) > 1 else "/"
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()

    if headers.get("upgrade", "").lower() == "websocket":
        key = headers.get("sec-websocket-key", "")
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        resp = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        )
        writer.write(resp.encode("utf-8"))
        await writer.drain()

        parsed = urllib.parse.urlsplit(path)
        qs = urllib.parse.parse_qs(parsed.query)
        room_id = (qs.get("room", ["2026"])[0] or "2026")[:12]
        role = qs.get("role", ["join"])[0]

        room = ROOMS.setdefault(room_id, {"peers": []})
        room["peers"].append(writer)
        print(f"[房间 #{room_id}] 玩家连入 ({role})，当前房间人数: {len(room['peers'])}")

        try:
            while True:
                msg = await read_ws_frame(reader)
                if msg is None:
                    break
                if isinstance(msg, tuple) and msg[0] == "__ping__":
                    pong = bytearray([0x8A, len(msg[1])]) + msg[1]
                    writer.write(bytes(pong))
                    await writer.drain()
                    continue
                frame = encode_ws_frame(msg)
                dead_peers = []
                for peer in list(room["peers"]):
                    if peer is not writer:
                        try:
                            peer.write(frame)
                            await peer.drain()
                        except Exception:
                            dead_peers.append(peer)
                for dp in dead_peers:
                    if dp in room["peers"]:
                        room["peers"].remove(dp)
        except Exception:
            pass
        finally:
            if writer in room.get("peers", []):
                room["peers"].remove(writer)
            if not room.get("peers"):
                ROOMS.pop(room_id, None)
            writer.close()
        return

    if os.path.exists(HTML_PATH):
        body = open(HTML_PATH, "rb").read()
        hdr = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: text/html; charset=utf-8\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Cache-Control: no-cache\r\n"
            "Connection: close\r\n\r\n"
        ).encode("utf-8")
        writer.write(hdr + body)
    else:
        writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 9\r\n\r\nNot Found")
    await writer.drain()
    writer.close()


async def main():
    server = await asyncio.start_server(handle_conn, "0.0.0.0", PORT)
    ips = get_lan_ips()
    print("=" * 62)
    print("🚀 浮空方块：起床大乱斗 2D — 局域网联机服务器已启动！")
    print("请让同一 Wi-Fi / 手机热点下的同学在浏览器打开以下地址：")
    for ip in ips:
        print(f"   👉  http://{ip}:{PORT}")
    print(f"   (本机访问也可打开: http://127.0.0.1:{PORT})")
    print("进入页面后点击【局域网联机大厅 -> ⚡ 4位房间号秒连】输入相同房号即可对战！")
    print("=" * 62)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n服务器已关闭。")
