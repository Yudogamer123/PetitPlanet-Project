"""Petit Planet screen counter for Windows."""
from collections import Counter
import ctypes
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageTk, ImageDraw

import updates
import viewport

from hud import Hud
from groups import GROUPS, AUTO, identify
from rarity import TIERS, UNKNOWN, classify


# The catch toast slides in from the left. These offsets also cover small
# differences in the position of the notification between UI layouts.
TOAST_X, TOAST_Y = np.meshgrid(np.arange(75, 146, 5), np.arange(90, 181, 5))
TOAST_X = TOAST_X.ravel()
TOAST_Y = TOAST_Y.ravel()


def summed_area(mask):
    return np.pad(mask.cumsum(axis=0, dtype=np.int32).cumsum(axis=1, dtype=np.int32),
                  ((1, 0), (1, 0)))


def area_sum(integral, left, top, right, bottom):
    return (integral[bottom, right] - integral[top, right]
            - integral[bottom, left] + integral[top, left])


def has_name_line(rgb, holding):
    """Check the glyph strokes on a dark strip even if wings hide the badge."""
    # Look near the start of the name, well clear of the icon itself.
    red, green, blue = rgb[92:230, 113:213].transpose(2, 0, 1)
    bright = (green >= 187) & (red >= 190) & (blue >= 155)
    neutral = (red - blue < 65) & (green - blue < 55)
    dark = green <= 168
    if holding:
        # A screen dimmer can leave the same notification visible at 40%.
        # Only allow the lower threshold to extend a confirmed catch.
        dim = (green >= 77) & (red >= 76) & (blue >= 62)
        if green.max() < 145:
            bright = dim
            dark = green <= 65

    ink = bright & neutral
    if ink.sum() < 100:
        return False
    # Count repeated horizontal changes from background to lettering.
    rising = ink[:, 3:] & dark[:, :-3] & (green[:, 3:] - green[:, :-3] >= 36)
    dense_rows = rising.sum(axis=1) >= 5
    if dense_rows.sum() < 6:
        return False
    for top in range(10, len(ink) - 31, 2):
        if dense_rows[top:top + 22].sum() < 6:
            continue
        line = ink[top:top + 22]
        if not 100 <= line.sum() <= 1250 or line[:, :44].sum() < 40:
            continue
        # Space above and below distinguishes a name from textured scenery.
        if dark[top-10:top-3].mean() > 0.82 and dark[top+24:top+31].mean() > 0.82:
            return True
    return False


def has_notification(frame, holding=False):
    """Find the name strip or the combination of an icon and text."""
    rgb = np.asarray(frame, dtype=np.int16)
    if has_name_line(rgb, holding):
        return True
    red, green, blue = rgb.transpose(2, 0, 1)
    white = (red >= 196) & (green >= 190) & (blue >= 158)
    white &= (red - blue <= 66) & (green - blue <= 53)
    pale = (red >= 150) & (green >= 141) & (blue >= 110)
    pale &= (red - blue <= 72) & (green - blue <= 65)

    x, y = TOAST_X, TOAST_Y
    icon_area = summed_area(pale)
    ink = area_sum(summed_area(white), x, y, x + 54, y + 30)
    rim = area_sum(icon_area, x - 56, y - 7, x - 33, y + 3)
    lower = area_sum(icon_area, x - 56, y + 32, x - 33, y + 42)
    # Some insects cover the middle of the icon, so sample its sides too.
    icon_left = area_sum(icon_area, x - 72, y + 7, x - 62, y + 24)
    icon_right = area_sum(icon_area, x - 28, y + 7, x - 18, y + 24)
    sides = (icon_left >= 35) & (icon_right >= 35)
    candidates = (ink >= 65) & (ink <= 600)
    candidates &= (np.maximum(rim, lower) >= 76) | sides
    for column, row in zip(x[candidates], y[candidates]):
        letters = white[row:row + 30, column:column + 120]
        strokes = letters.sum(axis=0) >= 3
        starts = np.count_nonzero(strokes & ~np.r_[False, strokes[:-1]])
        if starts < 3 or letters.sum() < 95:
            continue
        # Require a line of text, and screen out bright scenery that fills
        # the region above or below the toast instead of forming glyphs.
        center = letters[5:25].sum()
        if center >= 0.65 * letters.sum():
            return True
    return False


class CatchDetector:
    def __init__(self):
        self.visible_since = None
        self.last_visible = None
        self.counted = False

    def update(self, visible, now):
        if not visible:
            self.visible_since = None
            if self.last_visible is not None and now - self.last_visible >= 0.35:
                self.counted = False
            return False

        self.last_visible = now
        if self.visible_since is None:
            self.visible_since = now
        if not self.counted and now - self.visible_since >= 0.055:
            self.counted = True
            return True
        return False


class CatchTracker:
    """One decision per notification after the icon has slid into position."""

    def __init__(self):
        self.hud = Hud()
        self.equipped = UNKNOWN
        self.detector = CatchDetector()
        self.pending = False
        self.votes = Counter()
        self.types = Counter()
        self.group = UNKNOWN

    def observe(self, frame, now, tool, prompt):
        current = self.hud.observe(tool, prompt, now)
        visible = has_notification(frame, self.detector.counted)
        if self.detector.update(visible, now):
            # Latch the decision for the entire notification, even if the
            # prompt disappears or the player switches tools mid-animation.
            self.pending = self.detector.visible_since - self.hud.last_pickup > 0.75
            self.equipped = current
        if not self.pending:
            return None
        if visible:
            age = now - self.detector.visible_since
            if age >= 0.18:
                icon = Image.fromarray(np.asarray(frame)[119:179, 37:97].astype(np.uint8))
                group = identify(icon)
                if group != UNKNOWN:
                    self.types[group] += 1
                tier = classify(frame, toast=True)
                if tier != UNKNOWN:
                    self.votes[tier] += 1
            if age < 0.65 and (max(self.votes.values(), default=0) < 3 or
                               max(self.types.values(), default=0) < 2):
                return None
        return self.finish()

    def finish(self):
        if not self.pending:
            return None
        self.pending = False
        tier = UNKNOWN
        if self.votes:
            winner, score = self.votes.most_common(1)[0]
            if score >= 2 and score * 2 > sum(self.votes.values()):
                tier = winner
        self.group = UNKNOWN
        if self.types:
            group, votes = self.types.most_common(1)[0]
            if votes >= 2 and votes * 2 > sum(self.types.values()):
                self.group = group
        if self.equipped != UNKNOWN:
            self.group = self.equipped
        self.types.clear()
        self.votes.clear()
        return tier


def load_counts(folder):
    path = folder / "rarities.json"
    if not path.exists():
        legacy = folder / "total.txt"
        total = int(legacy.read_text(encoding="utf-8")) if legacy.exists() else 0
        return Counter({UNKNOWN: max(0, total)})
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != set(TIERS):
        raise ValueError("Dữ liệu độ hiếm không hợp lệ.")
    if any(type(n) is not int or n < 0 for n in data.values()):
        raise ValueError("Số lượng đã lưu không hợp lệ.")
    return Counter(data)


# Keep this version until the user explicitly requests a version change.
VERSION = "1.0"
TITLE = f"Petit-Planet-Counter v{VERSION}"
DIMS = (TIERS, GROUPS)


def pair(tiers, groups):
    result = [{key: counts[key] for key in keys}
              for counts, keys in zip((tiers, groups), DIMS)]
    if any(type(n) is not int or n < 0 for axis in result for n in axis.values()):
        raise ValueError("Số lượng cần là số nguyên từ 0.")
    if sum(result[0].values()) != sum(result[1].values()):
        raise ValueError("Hai tổng chưa khớp.")
    return result


def load_state(folder):
    path = folder / "counter.json"
    if not path.exists():
        old = load_counts(folder)
        return {"schema": 1, "caught": pair(old, Counter({UNKNOWN: sum(old.values())})), "stock": None}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["schema"] != 1:
        raise ValueError("Phiên bản dữ liệu không tương thích.")
    pair(*data["caught"])
    if data["stock"] is not None:
        pair(*data["stock"])
    return data


def save_state(folder, data):
    tmp = folder / "counter.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(folder / "counter.json")


def reset_counts(folder, state):
    cleared = {key: pair(Counter(), Counter()) for key in ("caught", "stock")}
    save_state(folder, {**state, **cleared})
    state.update(cleared)


def run():
    import tkinter as tk
    from tkinter import ttk, messagebox
    from inventory import open_inventory

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CongDatNgo.PetitPlanetCounter")
    root = tk.Tk()
    icon = str(Path(__file__).with_name("planet.ico"))
    root.iconbitmap(default=icon)
    root.iconbitmap(icon)
    root.title(TITLE)
    root.attributes("-topmost", True)
    root.resizable(False, False)
    folder = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PetitPlanetCounter"
    try:
        folder.mkdir(exist_ok=True, parents=True)
        state = load_state(folder)
    except (OSError, ValueError, TypeError, KeyError) as error:
        messagebox.showerror(TITLE, f"Không đọc được dữ liệu. {error}", parent=root)
        root.destroy()
        return

    tracker = CatchTracker()
    active = False
    recent = []
    mode = tk.StringVar(value=AUTO)
    status = tk.StringVar(value="Đang tạm dừng")
    view = tk.StringVar(value="caught")
    ink, mint, bg = "#143b38", "#087963", "#f2f7f5"
    muted = "#4c6d68"
    root.configure(bg=bg)
    root.option_add("*Font", "{Segoe UI} 10")
    style = ttk.Style()
    style.theme_use("clam")
    style.configure("TButton", foreground=ink, background="#deebe6", borderwidth=0,
                    padding=(9, 7), font=("Segoe UI", 10, "bold"))
    style.map("TButton", background=[("active", "#c8e1d7")])
    style.configure("Go.TButton", foreground="white", background=mint)
    style.map("Go.TButton", background=[("active", "#095548")])
    style.configure("TFrame", background=bg)
    style.configure("TLabel", foreground=ink, background=bg)
    style.configure("TCombobox", padding=4, arrowsize=13)
    style.map("TCombobox", fieldbackground=[("readonly", "white")],
              foreground=[("readonly", ink)])
    style.configure("TEntry", padding=4, fieldbackground="white", foreground=ink)

    heading = tk.Frame(root, bg=ink, padx=14, pady=10)
    heading.pack(fill="x")
    avatar = Image.open(icon).convert("RGBA").resize((38, 38), Image.Resampling.LANCZOS)
    mask = Image.new("L", avatar.size)
    ImageDraw.Draw(mask).ellipse((0, 0, 37, 37), fill=255)
    avatar.putalpha(mask)
    photo = ImageTk.PhotoImage(avatar)
    tk.Label(heading, image=photo, bg=ink).pack(side="left")
    tk.Label(heading, text="Petit Planet", font=("Segoe UI", 14, "bold"),
             bg=ink, fg="white").pack(side="left", padx=(8, 4))
    tk.Label(heading, text="v" + VERSION, font=("Segoe UI", 9),
             bg=ink, fg="#abdace").pack(side="left")

    body = tk.Frame(root, bg=bg, padx=14, pady=12)
    body.pack(fill="x")
    strip = tk.Frame(body, bg=bg)
    strip.pack(fill="x")
    cards = {}
    for col, (key, label) in enumerate([("caught", "Đã bắt"), ("stock", "Trong kho")]):
        strip.columnconfigure(col, weight=1, uniform="cards")
        card = tk.Frame(strip, cursor="hand2", padx=10, pady=7)
        card.grid(row=0, column=col, sticky="ew", padx=2)
        title = tk.Label(card, text=label, font=("Segoe UI", 10, "bold"))
        title.pack()
        amount = tk.Label(card, width=8, font=("Segoe UI", 22, "bold"))
        amount.pack()
        for widget in (title, card, amount):
            widget.bind("<Button-1>", lambda event, k=key: select(k))
        cards[key] = (card, title, amount)

    def select(key):
        view.set(key)
        refresh()

    detail = tk.Frame(body, bg="white", padx=8, pady=8)
    detail.pack(fill="x", pady=(8, 0))
    note = tk.Label(detail, bg="white", fg=muted, font=("Segoe UI", 9, "bold"))
    note.pack(anchor="w", padx=3, pady=(0, 4))
    rows = []
    for i, keys in enumerate(DIMS):
        row = tk.Frame(detail, bg="white")
        row.pack(fill="x", pady=2)
        fields = {}
        for col, name in enumerate(keys):
            row.columnconfigure(col, weight=1, uniform="units")
            color = ["#f0f3f3", "#f2eaff", "#fff0c5", "#f5f5f5"][col] if i == 0 else "white"
            block = tk.Frame(row, bg=color, pady=3)
            block.grid(row=0, column=col, padx=2, sticky="ew")
            tk.Label(block, text=name, fg=muted, bg=color, font=("Segoe UI", 9)).pack()
            field = tk.Label(block, bg=color, fg=ink, font=("Segoe UI", 12, "bold"))
            field.pack()
            fields[name] = field
        rows.append(fields)

    def refresh():
        for key, (card, title, amount) in cards.items():
            value = sum(state[key][0].values()) if state[key] else "—"
            selected = view.get() == key
            color = mint if selected else "#deebe6"
            card.configure(bg=color)
            title.configure(bg=color, fg="white" if selected else muted)
            amount.configure(text=value, bg=color, fg="white" if selected else ink)
        data = state[view.get()]
        for axis, fields in enumerate(rows):
            for key, field in fields.items():
                field.configure(text=data[axis][key] if data else "—")
        note.configure(text="Đã bắt  /  Tất cả phiên" if view.get() == "caught" else
                       ("Trong kho  /  Lần quét gần nhất" if data else "Chọn Quét kho để cập nhật"))

    def commit(key, data):
        nonlocal active
        try:
            save_state(folder, {**state, key: data})
        except OSError as error:
            active = False
            toggle_button.configure(text="Bắt đầu")
            status.set("Lỗi lưu")
            messagebox.showerror(TITLE, str(error), parent=root)
            return False
        state[key] = data
        refresh()
        return True

    def save_stock(tiers, groups):
        if commit("stock", pair(tiers, groups)):
            select("stock")
            return True
        return False

    def change(tier, group, amount):
        updated = [axis.copy() for axis in state["caught"]]
        updated[0][tier] += amount
        updated[1][group] += amount
        if commit("caught", updated):
            if amount > 0:
                recent.append((tier, group))
            elif recent:
                recent.pop()
            select("caught")
            status.set(f"{amount:+d} · {group} · {tier}" if active else "Đang tạm dừng")

    def record(tier):
        change(tier, tracker.group if mode.get() == AUTO else mode.get(), 1)

    target = None
    def toggle():
        nonlocal active, target
        target = None
        active = not active
        if not active:
            pending = tracker.finish()
            if pending is not None:
                record(pending)
        tracker.detector.visible_since = None
        toggle_button.configure(text="Tạm dừng" if active else "Bắt đầu")
        status.set("Đang theo dõi" if active else "Đang tạm dừng")
        if active:
            tracker.hud = Hud()
            select("caught")

    def edit():
        resume = active
        if resume:
            toggle()
        select("caught")
        dialog = tk.Toplevel(root)
        dialog.title("Chỉnh số đã bắt")
        dialog.transient(root)
        panel = ttk.Frame(dialog, padding=14)
        panel.pack()
        total = tk.StringVar(value=str(sum(state["caught"][0].values())))
        ttk.Label(panel, text="Tổng đã bắt").grid(row=0, column=0)
        ttk.Entry(panel, textvariable=total, width=10).grid(row=0, column=1)
        fields = []
        for i, keys in enumerate(DIMS):
            block = ttk.Frame(panel, padding=8)
            block.grid(row=1, column=i)
            inputs = {}
            for row, key in enumerate(keys[:-1]):
                ttk.Label(block, text=key).grid(row=row, column=0, sticky="w")
                var = tk.StringVar(value=str(state["caught"][i][key]))
                ttk.Entry(block, textvariable=var, width=7).grid(row=row, column=1, pady=3)
                inputs[key] = var
            fields.append(inputs)
        ttk.Label(panel, text="Phần còn lại được ghi vào Chưa rõ.").grid(row=2, columnspan=2)

        def apply():
            try:
                updated = []
                for inputs in fields:
                    axis = {k: int(v.get()) for k, v in inputs.items()}
                    axis[UNKNOWN] = int(total.get()) - sum(axis.values())
                    updated.append(axis)
                result = pair(*updated)
            except ValueError:
                messagebox.showerror(TITLE, "Nhập số nguyên từ 0. Tổng từng cột phải bằng hoặc nhỏ hơn tổng đã bắt.", parent=dialog)
                return
            if commit("caught", result):
                recent.clear()
                dialog.destroy()

        ttk.Button(panel, text="Lưu", command=apply, style="Go.TButton").grid(row=3, columnspan=2, pady=6)
        dialog.grab_set()
        root.wait_window(dialog)
        if resume:
            toggle()

    def subtract():
        if recent:
            change(*recent[-1], -1)
        elif all(axis[UNKNOWN] for axis in state["caught"]):
            change(UNKNOWN, UNKNOWN, -1)
        elif sum(state["caught"][0].values()):
            edit()

    def manual():
        change(UNKNOWN, UNKNOWN if mode.get() == AUTO else mode.get(), 1)

    def scan():
        if active:
            toggle()
        select("stock")
        open_inventory(root, save_stock)

    status_line = tk.Label(body, textvariable=status, bg=bg, fg=mint,
                           font=("Segoe UI", 10, "bold"))
    status_line.pack(pady=(8, 0))
    actions = ttk.Frame(body)
    actions.pack(fill="x", pady=(8, 4))
    toggle_button = ttk.Button(actions, text="Bắt đầu", command=toggle, style="Go.TButton")
    toggle_button.pack(side="left", expand=True, fill="x", padx=2)
    ttk.Button(actions, text="Quét kho", command=scan).pack(side="left", expand=True, fill="x", padx=2)
    bar = ttk.Frame(body)
    bar.pack(fill="x", pady=4)
    ttk.Label(bar, text="Nhóm khi bắt").pack(side="left")
    ttk.Combobox(bar, values=(AUTO, *GROUPS[:-1]), textvariable=mode,
                 state="readonly", width=15).pack(side="right")
    adjust = ttk.Frame(body)
    adjust.pack(fill="x")
    for label, fn, width in [("−1", subtract, 4), ("+1", manual, 4), ("Chỉnh số đã bắt", edit, 15)]:
        ttk.Button(adjust, text=label, command=fn, width=width).pack(side="left", padx=2, fill="x", expand=True)
    def reset_all():
        nonlocal tracker, active
        running, active = active, False
        if not messagebox.askyesno("Đặt lại toàn bộ",
                "Đưa số đã bắt, số trong kho và mọi nhóm, độ hiếm về 0?\n"
                "Phiên đếm sẽ dừng và cửa sổ quét kho sẽ đóng. "
                "Bạn không thể hoàn tác thao tác này.",
                parent=root, default="no", icon="warning"):
            active = running
            return
        try:
            reset_counts(folder, state)
        except OSError as error:
            messagebox.showerror(TITLE, f"Không thể đặt lại. {error}", parent=root)
            active = running
            return
        window = getattr(root, "inventory_window", None)
        if window is not None and window.winfo_exists():
            window.destroy()
        recent.clear()
        tracker = CatchTracker()
        toggle_button.configure(text="Bắt đầu")
        select("caught")
        status.set("Đã đặt về 0 · Bấm Bắt đầu để đếm")

    tk.Button(body, text="Đặt lại tất cả về 0", command=reset_all, cursor="hand2",
              font=("Segoe UI", 10, "bold"), fg="#923729", bg="#fbe9e4",
              relief="flat", bd=0, pady=5).pack(fill="x", padx=2, pady=(6, 0))
    def drop_dialog():
        from drop import open_drop
        if active:
            toggle()
        win = getattr(root, "inventory_window", None)
        if win is not None and win.winfo_exists():
            messagebox.showinfo(TITLE, "Đóng cửa sổ quét kho trước khi vứt.", parent=root)
            return
        open_drop(root)

    ttk.Button(body, text="Vứt theo ô · Thử nghiệm", command=drop_dialog).pack(
        fill="x", padx=2, pady=(5, 0))
    footer = tk.Frame(body, bg=bg)
    footer.pack(fill="x", pady=(8, 0))
    tk.Label(footer, text=f"Bản dựng {updates.BUILD}", bg=bg, fg=muted,
             font=("Segoe UI", 9)).pack(side="left")

    def check_update():
        if active:
            toggle()
        try:
            updates.check(root, folder, close)
        except (ValueError, OSError) as error:
            messagebox.showerror("Cập nhật", str(error), parent=root)

    tk.Button(footer, text="Kiểm tra cập nhật ↗", command=check_update, cursor="hand2",
              font=("Segoe UI", 9, "underline"), fg=mint, bg=bg,
              relief="flat", bd=0).pack(side="right")

    def compact():
        if detail.winfo_ismapped():
            detail.pack_forget()
            bar.pack_forget()
            adjust.pack_forget()
            footer.pack_forget()
            size_button.config(text="Mở rộng")
        else:
            detail.pack(before=status_line, fill="x", pady=(8, 0))
            bar.pack(fill="x", pady=4)
            adjust.pack(fill="x")
            footer.pack(fill="x", pady=(8, 0))
            size_button.config(text="Thu gọn")

    size_button = tk.Button(heading, text="Thu gọn", command=compact, relief="flat",
                            fg="white", bg="#285651", bd=0, padx=8, pady=4,
                            font=("Segoe UI", 9), cursor="hand2")
    size_button.pack(side="right")
    refresh()

    def close():
        if active:
            toggle()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    user32 = ctypes.windll.user32
    width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    root.update_idletasks()
    if root.winfo_reqheight() > height-70:
        root.tk.call('tk','scaling',max(.8,root.tk.call('tk','scaling')*(height-90)/root.winfo_reqheight()))
        root.update_idletasks()
    root.geometry(f"+{max(0, width-root.winfo_reqwidth()-28)}+{max(0,min(95,height-root.winfo_reqheight()-60))}")

    def poll():
        nonlocal target
        if active:
            try:
                hwnd = viewport.foreground()
                if target and hwnd != target:
                    raise OSError('Quay lại cửa sổ game')
                viewbox = viewport.client(hwnd)
                target = hwnd
                with viewbox.grab() as screen:
                    frame = viewbox.region(screen,'left',0,470,500,260)
                    tool = viewbox.region(screen,'right',1762,794,128,128)
                    prompt = viewbox.region(screen,'center',1240,590,400,180)
                if status.get().startswith('Chờ ·'):
                    status.set(f'Đang theo dõi · {viewbox.width} × {viewbox.height}')
                tier = tracker.observe(frame, time.monotonic(), tool, prompt)
                if tier is not None:
                    record(tier)
            except OSError as error:
                status.set("Chờ · " + str(error)[:35])
        root.after(65, poll)

    if sys.argv[1:] == ["--smoke-test"]:
        import drop
        from groups import references
        from inventory import load_digits
        references()
        load_digits()
        root.update()
        compact()
        root.update()
        compact()
        scan()
        root.update()
        root.destroy()
        return
    root.after(65, poll)
    root.mainloop()


if __name__ == "__main__":
    if sys.platform != "win32":
        sys.exit("Hãy chạy trên Windows.")
    if getattr(sys, "frozen", False) and sys.argv[1:2] == ["--install"]:
        updates.install()
        sys.exit(0)
    viewport.dpi()
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\PetitPlanetCounter")
    if ctypes.windll.kernel32.GetLastError() == 183:
        ctypes.windll.user32.MessageBoxW(None, "Bộ đếm đang mở.", TITLE, 0)
        sys.exit(0)
    run()
