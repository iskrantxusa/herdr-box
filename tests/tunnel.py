"""Run with unshare -Urn python3 tests/tunnel.py /path/to/sing-box."""
from contextlib import contextmanager
import json
from pathlib import Path
import runpy
import select
import socket
import subprocess as sp
import sys
import time

box = runpy.run_path(str(Path(__file__).resolve().parents[1] / "herdr-box"))
PUBLIC = "93.184.216.34"


@contextmanager
def namespace():
    with sp.Popen(["unshare", "-n", "sleep", "90"]) as proc:
        try:
            ns = Path(f"/proc/{proc.pid}/ns/net")
            for _ in range(100):
                if ns.readlink() != Path("/proc/self/ns/net").readlink():
                    break
                time.sleep(.02)
            else:
                raise RuntimeError("namespace unavailable")
            yield proc.pid, ["nsenter", "--net=" + str(ns)]
        finally:
            proc.terminate()


def serve():
    # Report the source address seen at the fake TCP, UDP and DNS endpoints.
    tcp, udp, dns = socket.socket(), socket.socket(type=socket.SOCK_DGRAM), socket.socket()
    for sock, ip, port in [(tcp, PUBLIC, 80), (udp, PUBLIC, 80), (dns, "1.1.1.1", 443)]:
        sock.bind((ip, port))
        if sock != udp:
            sock.listen()
    print("ready", flush=True)
    while True:
        for sock in select.select([tcp, udp, dns], [], [])[0]:
            if sock == udp:
                _, peer = udp.recvfrom(1024)
                udp.sendto(peer[0].encode(), peer)
            else:
                conn, peer = sock.accept()
                with conn:
                    conn.recv(4096)
                    if sock == dns:
                        print(peer[0], flush=True)
                    else:
                        conn.sendall(peer[0].encode())


def probe(prefix, kind):
    script = f"""import socket
s = socket.socket(type=socket.{kind})
s.settimeout(2)
s.connect(('{PUBLIC}', 80))
s.send(b'x')
print(s.recv(32).decode())
"""
    return sp.run([*prefix, sys.executable, "-c", script], capture_output=True, timeout=4).stdout.strip()


def query_dns(guest, label):
    query = (bytes.fromhex("123401000001000000000000") + bytes([len(label)]) + label
             + b"\x04test\x00\x00\x01\x00\x01")
    sp.run([*guest, sys.executable, "-c",
            f"import socket; socket.socket(type=socket.SOCK_DGRAM).sendto({query!r}, ('172.30.255.2',53))"],
           check=True)


def main():
    # Refuse to touch the host's network.
    links = json.loads(sp.check_output(["ip", "-j", "link"]))
    if len(links) != 1 or links[0]["ifname"] != "lo" or "UP" in links[0]["flags"]:
        sys.exit("Run this test in a clean network namespace")
    with namespace() as (peer_pid, peer), namespace() as (guest_pid, guest):
        def ip(*args, prefix=()):
            sp.run([*prefix, "ip", *args], check=True)

        for remote in ([], peer, guest):
            ip("link", "set", "lo", "up", prefix=remote)
        for dest in (PUBLIC, "1.1.1.1"):
            ip("addr", "add", dest + "/32", "dev", "lo", prefix=peer)
        for n, dev in enumerate(("vpn", "fallback"), 1):
            net = f"10.8.{n}."
            ip("link", "add", dev, "type", "veth", "peer", "name", dev, "netns", str(peer_pid))
            for prefix, end in (([], "2"), (peer, "1")):
                ip("addr", "add", net + end + "/30", "dev", dev, prefix=prefix)
                ip("link", "set", dev, "up", prefix=prefix)
            ip("route", "add", "default", "via", net + "1", "metric", str(n))
        interfaces = json.loads(sp.check_output(["ip", "-j", "address", "show"]))
        policy = box["gateway"](dict(network="tunnel", tunnel_ip="10.8.1.2"),
                                f"/proc/{guest_pid}/ns/net", interfaces)
        with (sp.Popen([*peer, sys.executable, __file__, "--peer"], stdout=sp.PIPE) as endpoint,
              sp.Popen([sys.argv[1], "run", "-c", "stdin"], stdin=sp.PIPE) as gw):
            try:
                gw.stdin.write(json.dumps(policy).encode())
                gw.stdin.close()
                assert endpoint.stdout.readline() == b"ready\n"
                for _ in range(100):
                    if b"dev herdr0" in sp.run([*guest, "ip", "route", "get", PUBLIC], capture_output=True).stdout:
                        break
                    time.sleep(.05)
                else:
                    raise RuntimeError("guest route not ready")
                for kind in ("SOCK_STREAM", "SOCK_DGRAM"):
                    assert probe(guest, kind) == b"10.8.1.2"
                query_dns(guest, b"online")
                assert select.select([endpoint.stdout], [], [], 4)[0]
                assert endpoint.stdout.readline().strip() == b"10.8.1.2"
                # The host can still reach the peer after the tunnel goes down.
                ip("link", "set", "vpn", "down")
                for kind in ("SOCK_STREAM", "SOCK_DGRAM"):
                    assert probe([], kind) == b"10.8.2.2"
                    assert not probe(guest, kind), "traffic escaped through the fallback route"
                query_dns(guest, b"offline")
                assert not select.select([endpoint.stdout], [], [], 1)[0], "DNS escaped via fallback"
                assert gw.poll() is None
            finally:
                gw.terminate()
                endpoint.terminate()
    print("OK: tunnel TCP, UDP, DNS and fallback isolation")


if __name__ == "__main__":
    if sys.argv[1:] == ["--peer"]:
        serve()
    else:
        main()
