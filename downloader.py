"""Run yt-dlp with restricted DNS and socket destinations, including redirects."""

import ipaddress
import socket
import sys


def allowed(host):
    return any(
        host == d or host.endswith("." + d)
        for d in (
            "youtube.com",
            "googlevideo.com",
            "ytimg.com",
            "googleapis.com",
            "ggpht.com",
            "youtube-nocookie.com",
        )
    )


def public(ip):
    a = ipaddress.ip_address(ip)
    return a.is_global and not a.is_multicast


def install_checkpoint():
    import json
    from pathlib import Path

    from yt_dlp.downloader.fragment import FragmentFD

    original = FragmentFD._write_ytdl_file

    def commit(self, ctx):
        original(self, ctx)
        path = Path(self.ytdl_filename(ctx["filename"]))
        part = Path(ctx["tmpfilename"])
        tmp = Path(str(path) + ".new")
        tmp.write_text(
            json.dumps(
                {
                    "length": part.stat().st_size if part.exists() else 0,
                    "state": path.read_text(),
                }
            )
        )
        tmp.replace(str(path) + ".ae")

    FragmentFD._write_ytdl_file = commit


def main():
    resolve = socket.getaddrinfo
    connect = socket.socket.connect

    def lookup(host, port, *a, **kw):
        if isinstance(host, bytes):
            host = host.decode()
        if not host or not allowed(host.lower()) or int(port) != 443:
            raise OSError("Blocked destination")
        results = resolve(host, port, *a, **kw)
        if not all(public(x[4][0]) for x in results):
            raise OSError("Blocked address")
        return results

    def checked(self, addr):
        if not isinstance(addr, tuple) or addr[1] != 443 or not public(addr[0]):
            raise OSError("Blocked address")
        return connect(self, addr)

    socket.getaddrinfo = lookup
    socket.socket.connect = checked
    import yt_dlp

    install_checkpoint()
    yt_dlp.main(
        [
            "--proxy",
            "",
            "--no-plugin-dirs",
            "--downloader",
            "native",
            "--fixup",
            "never",
            "--abort-on-unavailable-fragments",
            *sys.argv[1:],
        ]
    )


if __name__ == "__main__":
    main()
