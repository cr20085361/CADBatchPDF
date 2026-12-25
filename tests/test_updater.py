"""GitHub Releases 自动更新检测、资产选择与流式下载校验测试。"""

import hashlib
import http.server
import threading
from pathlib import Path

import pytest

from cad2pdf.core.updater import (
    download_update_installer,
    is_newer_version,
    parse_release_payload,
    parse_semver,
    select_installer_asset,
)


def test_semver_comparison():
    assert parse_semver("v1.1.0") == (1, 1, 0)
    assert parse_semver("1.10.2") == (1, 10, 2)
    assert is_newer_version("v1.2.0", "1.1.0") is True
    assert is_newer_version("1.10.0", "1.2.9") is True
    assert is_newer_version("v1.1.0", "1.1.0") is False
    assert is_newer_version("v1.0.9", "1.1.0") is False


def test_parse_release_payload_prefers_setup_exe():
    payload = {
        "tag_name": "v1.2.0",
        "name": "CADBatchPDF 1.2.0",
        "body": "### 更新内容\n- 新增图框自动拆页",
        "published_at": "2026-12-26T08:00:00Z",
        "html_url": "https://github.com/cr20085361/CADBatchPDF/releases/tag/v1.2.0",
        "assets": [
            {
                "name": "CADBatchPDF-portable.zip",
                "browser_download_url": "https://example.com/portable.zip",
                "size": 1000,
            },
            {
                "name": "CADBatchPDF-Setup-1.2.0.exe",
                "browser_download_url": "https://example.com/CADBatchPDF-Setup-1.2.0.exe",
                "size": 98765432,
                "digest": "sha256:abcdef0123456789",
            },
        ],
    }
    info = parse_release_payload(payload, current_version="1.1.0")
    assert info.has_update is True
    assert info.latest_version == "1.2.0"
    assert info.asset_name == "CADBatchPDF-Setup-1.2.0.exe"
    assert info.download_url.endswith("CADBatchPDF-Setup-1.2.0.exe")
    assert info.expected_sha256 == "abcdef0123456789"
    assert info.published_at == "2026-12-26"

    assert select_installer_asset([]) is None


def test_streaming_download_progress_sha256_and_cancel(tmp_path: Path):
    payload_bytes = b"CADBatchPDF-fake-installer-payload-" * 5000
    expected_sha = hashlib.sha256(payload_bytes).hexdigest()

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload_bytes)))
            self.end_headers()
            self.wfile.write(payload_bytes)

        def log_message(self, format, *args):
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        url = f"http://127.0.0.1:{port}/CADBatchPDF-Setup-1.2.0.exe"
        seen_progress: list[tuple[int, int]] = []

        out_file = download_update_installer(
            url,
            "CADBatchPDF-Setup-1.2.0.exe",
            expected_sha256=expected_sha,
            dest_dir=tmp_path / "dl_ok",
            on_progress=lambda d, t, _spd: seen_progress.append((d, t)),
        )
        assert out_file.is_file()
        assert out_file.read_bytes() == payload_bytes
        assert seen_progress and seen_progress[-1] == (len(payload_bytes), len(payload_bytes))

        # 校验不匹配必须拒绝并清理半成品
        with pytest.raises(RuntimeError, match="SHA-256"):
            download_update_installer(
                url,
                "CADBatchPDF-Setup-1.2.0.exe",
                expected_sha256="0" * 64,
                dest_dir=tmp_path / "dl_bad",
            )
        assert not (tmp_path / "dl_bad" / "CADBatchPDF-Setup-1.2.0.exe").exists()

        # 取消下载应立即中止并清理 .part 文件
        with pytest.raises(InterruptedError):
            download_update_installer(
                url,
                "CADBatchPDF-Setup-1.2.0.exe",
                dest_dir=tmp_path / "dl_cancel",
                cancel_check=lambda: True,
            )
        assert not list((tmp_path / "dl_cancel").glob("*.part"))
    finally:
        server.shutdown()
        server.server_close()
