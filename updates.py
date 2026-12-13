"""Check a publisher-selected GitHub Releases channel on explicit request."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from channel import BUILD, REPOSITORY

ASSET = "Petit-Planet-Counter.exe"
MAX_SIZE = 160 * 1024 * 1024


def valid_repo(value):
    return re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_][a-zA-Z0-9._-]{0,99}", value)


def latest(repo):
    if not valid_repo(repo):
        raise ValueError("Cần tên kho GitHub theo dạng chủ-kho/tên-kho.")
    def fetch(path):
        request = Request(f"https://api.github.com/repos/{repo}/releases{path}",
                          headers={"Accept": "application/vnd.github+json"})
        with urlopen(request, timeout=15) as response:
            return json.loads(response.read(2 * 1024 * 1024))

    try:
        data = fetch("/latest")
    except HTTPError as error:
        if error.code != 404:
            raise
        try:
            releases = fetch("?per_page=30")
        except HTTPError as second:
            if second.code == 404:
                raise ValueError("Không tìm thấy kho công khai hoặc không có quyền truy cập.") from second
            raise
        builds = [r for r in releases if not r.get("draft")
                  and re.fullmatch(r"build-[0-9]+", r.get("tag_name", ""))]
        if not builds:
            return "Chưa có bản cập nhật công khai cho ứng dụng."
        stable = [r for r in builds if not r.get("prerelease")]
        data = max(stable or builds, key=lambda r: int(r["tag_name"][6:]))
    match = re.fullmatch(r"build-([0-9]+)", data["tag_name"])
    if not match:
        raise ValueError("Kênh này chưa có bản phát hành đúng định dạng.")
    build = int(match[1])
    if build <= BUILD:
        return None
    url = f"https://github.com/{repo}/releases/download/build-{build}/{ASSET}"
    for asset in data["assets"]:
        if asset["name"] == ASSET and asset["browser_download_url"].lower() == url.lower():
            digest = asset.get("digest") or ""
            if not re.fullmatch("sha256:[0-9a-f]{64}", digest) or not 0 < asset["size"] <= MAX_SIZE:
                break
            return build, asset["browser_download_url"], asset["size"], digest[7:], bool(data.get("prerelease"))
    raise ValueError("Thiếu tệp Windows hoặc mã kiểm tra SHA-256.")


def download(info, target):
    _, url, size, expected = info[:4]
    partial = target.with_suffix(".part")
    try:
        with urlopen(url, timeout=40) as response, partial.open("wb") as out:
            if not response.geturl().startswith("https://"):
                raise ValueError("Đường dẫn tải không hợp lệ.")
            digest = hashlib.sha256()
            written = 0
            while block := response.read(256 * 1024):
                written += len(block)
                if written > size:
                    raise ValueError("Sai kích thước bản tải.")
                digest.update(block)
                out.write(block)
        if written != size or digest.hexdigest() != expected:
            raise ValueError("Bản tải không khớp SHA-256. Hãy thử lại.")
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def launch(path, *args):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([str(path), *args], cwd=path.parent, env=env)


def install():
    # Executed from the verified update in the same directory as the old EXE.
    source = Path(sys.executable)
    if source.name != "Petit-Planet-Counter.update.exe":
        return
    destination = source.with_name(ASSET)
    pending = source.with_suffix(".new")
    backup = source.with_suffix(".bak")
    try:
        shutil.copyfile(source, pending)
        time.sleep(1)
        if destination.exists():
            shutil.copyfile(destination, backup)
        for attempt in range(100):
            try:
                os.replace(pending, destination)
                break
            except PermissionError:
                if attempt == 99:
                    raise
                time.sleep(0.2)
        try:
            launch(destination, "--updated")
        except OSError:
            if backup.is_file():
                os.replace(backup, destination)
            raise
    except OSError as error:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, str(error), "Lỗi cập nhật", 16)
    finally:
        pending.unlink(missing_ok=True)


def check(root, folder, close):
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    config = folder / "repository.txt"
    repo = REPOSITORY or (config.read_text(encoding="utf-8").strip() if config.exists() else "")
    if not repo:
        repo = simpledialog.askstring("Kênh cập nhật", "Nhập kho GitHub do tác giả cung cấp (chủ-kho/tên-kho).",
                                      parent=root)
        if not repo:
            return
        repo = repo.strip().removeprefix("https://github.com/").rstrip("/")
        if not valid_repo(repo):
            messagebox.showerror("Kênh cập nhật", "Tên kho không hợp lệ.", parent=root)
            return
    dialog = tk.Toplevel(root)
    dialog.transient(root)
    dialog.title("Kiểm tra cập nhật")
    dialog.grab_set()
    dialog.protocol("WM_DELETE_WINDOW", lambda: None)
    label = ttk.Label(dialog, padding=24, text=f"Đang kiểm tra {repo}…")
    label.pack()
    results = Queue()

    def worker(action):
        try:
            results.put(action())
        except Exception as error:
            results.put(error)

    def run(action, done):
        def poll():
            try:
                result = results.get_nowait()
            except Empty:
                dialog.after(100, poll)
                return
            try:
                if isinstance(result, Exception):
                    raise result
                done(result)
            except Exception as error:
                if dialog.winfo_exists():
                    dialog.destroy()
                messagebox.showerror("Cập nhật", f"Không thể cập nhật từ {repo}.\n{error}", parent=root)
        Thread(target=worker, args=(action,), daemon=True).start()
        dialog.after(100, poll)

    def offer(info):
        if not REPOSITORY:
            config.write_text(repo, encoding="utf-8")
        if isinstance(info, str):
            dialog.destroy()
            messagebox.showinfo("Cập nhật", info, parent=root)
            return
        if not info:
            dialog.destroy()
            messagebox.showinfo("Cập nhật", f"Đã dùng bản mới nhất của {repo}.", parent=root)
            return
        kind = "bản thử nghiệm" if info[4] else "bản dựng"
        if not messagebox.askyesno("Cập nhật", f"Tải và chạy {kind} {info[0]} từ {repo}? "
                                   "Ứng dụng sẽ mở lại sau khi cài.", parent=dialog):
            dialog.destroy()
            return
        label.configure(text="Đang tải và kiểm tra SHA-256…")
        frozen = getattr(sys, "frozen", False)
        directory = Path(sys.executable).parent if frozen else Path(__file__).parent / "dist"
        directory.mkdir(exist_ok=True)
        if frozen and Path(sys.executable).name != ASSET:
            raise ValueError(f"Hãy đặt lại tên tệp thành {ASSET}.")
        target = directory / "Petit-Planet-Counter.update.exe"

        def restart(_):
            launch(target, "--install")
            dialog.destroy()
            close()

        run(lambda: download(info, target), restart)

    run(lambda: latest(repo), offer)
