"""Integration test: unshare -Urn python3 tests/gateway.py /path/to/sing-box."""
import ipaddress
import json
from pathlib import Path
import runpy
import socket
import socketserver
import struct
import subprocess as sp
import sys
import tempfile
import threading
import time

box = runpy.run_path(str(Path(__file__).resolve().parents[1] / "herdr-box"))
PUBLIC = "93.184.216.34"


class Echo(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"direct")


class Proxy(socketserver.StreamRequestHandler):
    def handle(self):
        first = self.rfile.read(1)
        if first == b"C":
            line = self.rfile.readline()
            address = line.split()[1]
            if address == b"1.1.1.1:443":
                self.server.dns_attempt.set()
                return
            assert address == PUBLIC.encode() + b":80"
            while self.rfile.readline().strip():
                pass
            self.wfile.write(b"HTTP/1.1 200 OK\r\n\r\nproxied")
            return
        assert first == b"\x05"
        self.rfile.read(self.rfile.read(1)[0])
        self.wfile.write(b"\x05\x00")
        version, command, _, kind = self.rfile.read(4)
        assert version == 5
        raw = self.rfile.read({1: 4, 4: 16}[kind])
        port = struct.unpack("!H", self.rfile.read(2))[0]
        if command == 1:
            if socket.inet_aton("1.1.1.1") == raw and port == 443:
                self.server.dns_attempt.set()
                return
            assert str(ipaddress.ip_address(raw)) in (PUBLIC, "2606:4700::1111") and port == 80
            self.wfile.write(b"\x05\x00\x00\x01" + bytes(6) + b"proxied")
        else:
            assert command == 3
            with socket.socket(type=socket.SOCK_DGRAM) as relay:
                relay.bind(("127.0.0.1", 0))
                relay.settimeout(4)
                self.wfile.write(b"\x05\x00\x00\x01\x7f\x00\x00\x01" + struct.pack("!H", relay.getsockname()[1]))
                data, peer = relay.recvfrom(1024)
                assert data[:10] == bytes.fromhex("00000001") + socket.inet_aton(PUBLIC) + struct.pack("!H", 80)
                relay.sendto(data, peer)


def server(handler, host="127.0.0.1"):
    s = socketserver.ThreadingTCPServer((host, 0), handler)
    s.daemon_threads = True
    s.dns_attempt = threading.Event()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def main():
    # Keep every packet, including a failed policy test, off the real network.
    if sys.argv[-1] != "--nested":
        links = json.loads(sp.check_output(["ip", "-j", "link"]))
        assert len(links) == 1 and links[0]["ifname"] == "lo" and "UP" not in links[0]["flags"]
        sp.run(["ip", "link", "set", "lo", "up"], check=True)
        sp.run(["ip", "addr", "add", "192.168.10.8/32", "dev", "lo"], check=True)
        # Like podman unshare, the gateway does not own its outbound network namespace.
        sp.run(["unshare", "-Ur", sys.executable, *sys.argv, "--nested"], check=True)
        return
    with (server(Echo, "0.0.0.0") as echo, server(Echo, "0.0.0.0") as other,
          server(Proxy) as proxy, tempfile.TemporaryDirectory() as tmp):
        port = echo.server_address[1]
        keeper = sp.Popen(["unshare", "-n", "sleep", "120"])
        try:
            ns = f"/proc/{keeper.pid}/ns/net"
            for _ in range(100):
                if Path(ns).readlink() != Path("/proc/self/ns/net").readlink():
                    break
                time.sleep(.02)
            else:
                raise RuntimeError("namespace unavailable")
            enter = ["nsenter", "--net=" + ns]
            sp.run([*enter, "ip", "link", "set", "lo", "up"], check=True)
            def probe(script, expect=True):
                result = sp.run([*enter, sys.executable, "-c", "import socket,struct;socket.setdefaulttimeout(2);" + script],
                                capture_output=True, timeout=5)
                assert (result.returncode == 0) == expect, (script, result.stdout, result.stderr)
                return result.stdout.strip()
            def tcp(ip, port, expect=True):
                return probe(f"s=socket.create_connection(('{ip}',{port}));s.sendall(b'x');data=s.recv(32);assert data;print(data.decode())", expect)
            query = bytes.fromhex("123401000001000000000000096c6f63616c686f73740000010001")
            for scheme in ("socks5", "http"):
                cfg = box["gateway"](dict(proxy=f"{scheme}://127.0.0.1:{proxy.server_address[1]}",
                                   direct_allow=[f"localhost:{port}", f"127.0.0.1:{port}", f"192.168.10.8:{port}"]), ns, [])
                file = Path(tmp) / "config.json"
                file.write_text(json.dumps(cfg))
                gw = sp.Popen([sys.argv[1], "run", "-c", str(file)])
                try:
                    for _ in range(100):
                        if gw.poll() is not None:
                            raise RuntimeError("gateway exited")
                        if b"dev herdr0" in sp.run([*enter, "ip", "route", "get", PUBLIC], capture_output=True).stdout:
                            break
                        time.sleep(.05)
                    assert tcp(PUBLIC, 80) == b"proxied"
                    if scheme == "socks5":
                        assert tcp("2606:4700::1111", 80) == b"proxied"
                    udp = f"s=socket.socket(type=socket.SOCK_DGRAM);s.sendto(b'udp',('{PUBLIC}',80));assert s.recv(16)==b'udp'"
                    probe(udp, scheme == "socks5")
                    fake = probe(f"s=socket.socket(type=socket.SOCK_DGRAM);s.sendto({query!r},('172.30.255.2',53));print(socket.inet_ntoa(s.recv(1024)[-4:]))").decode()
                    assert ipaddress.ip_address(fake) in ipaddress.ip_network("198.18.0.0/15")
                    assert tcp(fake, port) == b"direct"
                    proxy.dns_attempt.clear()
                    outside = query.replace(b"localhost", b"unrelated")
                    probe(f"s=socket.socket(type=socket.SOCK_DGRAM);s.sendto({outside!r},('172.30.255.2',53))")
                    assert proxy.dns_attempt.wait(3), "external DNS must dial DoH through proxy"
                    assert tcp("127.0.0.1", port) == b"direct"
                    assert tcp("192.168.10.8", port) == b"direct"
                    tcp("192.168.10.8", other.server_address[1], False)
                    tcp("192.168.1.1", port, False)
                    if scheme == "http":
                        proxy.shutdown()
                        proxy.server_close()
                        tcp(PUBLIC, 80, False)
                        assert tcp(fake, port) == b"direct"
                finally:
                    gw.terminate()
                    gw.wait(timeout=5)
                tcp(PUBLIC, 80, False)
        finally:
            keeper.terminate()
            keeper.wait()
    print("OK: SOCKS5 TCP/UDP/IPv6, CONNECT, DNS exception, failure isolation")


if __name__ == "__main__":
    main()
