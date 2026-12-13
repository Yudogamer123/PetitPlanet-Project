"""Scan a visible four-column page of the creature inventory."""
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageTk
import viewport

from groups import GROUPS, identify
from rarity import TIERS, UNKNOWN, classify, group_counts, summary

ASSETS = Path(__file__).parent / "digits.png"


def masks(rgb):
    red, green, blue = rgb.astype(np.int16).transpose(2, 0, 1)
    # Digits have warm brown ink. Dark purple shells can have the same
    # luminance but lack the red/blue difference and cream surround.
    dark = (red < 150) & (green < 125) & (blue < 103)
    dark &= (red - blue >= 29) & (green - blue >= 10) & (red > green)
    pale = (red > 175) & (green > 164) & (blue > 120)
    pale &= (red - green < 38) & (green - blue < 85)
    return dark, pale


def load_digits():
    """Rows contain ten centered bitmaps, including zero for the units place."""
    with Image.open(ASSETS) as image:
        atlas = np.asarray(image.convert("L")) > 127
    shapes = atlas.reshape(-1, 14, 10, 12).transpose(0, 2, 1, 3)
    # Exclude outer padding so neighboring digits do not obscure each other.
    ink = shapes[:, :, :, 1:-1].reshape(-1, 140).astype(np.float32)
    return ink, ink.sum(axis=1)


def read_quantity(dark, pale, templates):
    ink, sizes = templates
    roi = np.s_[51:90, 43:92]
    windows = np.lib.stride_tricks.sliding_window_view(dark[roi], (14, 10))
    height, width = windows.shape[:2]
    samples = windows.reshape(-1, 140).astype(np.float32)
    # Only inspect positions with digit-sized ink and a light border.
    density = samples.sum(axis=1)
    border = np.lib.stride_tricks.sliding_window_view(pale[roi], (14, 10))
    edge = border[:, :, [0, -1], :].sum(axis=(2, 3))
    candidates = np.flatnonzero((density >= 17) & (density <= 102) & (edge.ravel() >= 3))
    if not candidates.size:
        return 1
    samples = samples[candidates]
    overlap = np.einsum("ij,kj->ik", samples, ink)
    scores = 2 * overlap / (density[candidates, None] + sizes)
    scores[:, :10] *= 1.035
    scores = scores.reshape(len(candidates), -1, 10).max(axis=1)
    # A leading zero is never valid. A second digit must share the baseline.
    grid = np.zeros((height, width, 10), dtype=np.float32)
    grid.reshape(-1, 10)[candidates] = scores
    # The rightmost digit is close to the bottom-right of a slot.
    # Both digits must be aligned and end against a light background.
    eligible = np.arange(width)[None, :] >= 17
    units = grid.max(axis=2) * eligible
    tens = grid[:, :, 1:].max(axis=2)
    best_pair = 0
    result = 1
    for spacing in range(8, 14):
        for shift in (-1, 0, 1):
            left = tens[max(0, -shift):height-max(0, shift), :-spacing]
            right = units[max(0, shift):height-max(0, -shift), spacing:]
            valid = (left >= 0.70) & (right >= 0.70)
            if not valid.any():
                continue
            combined = np.where(valid, left + right, 0)
            y, x = np.unravel_index(combined.argmax(), combined.shape)
            score = combined[y, x] - 0.015 * abs(spacing - 10) - 0.02 * abs(shift)
            if score > best_pair:
                best_pair = score
                first = 1 + int(grid[y + max(0, -shift), x, 1:].argmax())
                second = int(grid[y + max(0, shift), x + spacing].argmax())
                result = first * 10 + second
    if best_pair:
        return result
    single = grid[:, 17:, 1:].max(axis=(0, 1))
    return int(single.argmax()) + 1 if single.max() >= 0.715 else 1


def inspect_slot(image, center, pitch, templates):
    x, y = center
    scale = pitch / 104
    box = tuple(round(n) for n in (x - 46 * scale, y - 46 * scale,
                                   x + 46 * scale, y + 46 * scale))
    tile = image.crop(box).resize((92, 92), Image.Resampling.LANCZOS)
    rgb = np.asarray(tile)
    dark, pale = masks(rgb)
    if dark[20:70, 20:70].sum() < 25 and rgb[20:70, 20:70].std(axis=(0, 1)).max() < 18:
        return tile, 0

    return tile, read_quantity(dark, pale, templates)


def scan_grid(image, corners, rows):
    top_left, top_right, bottom_left, bottom_right = np.array(corners[:4], dtype=float)
    pitch = np.linalg.norm(top_right - top_left) / 3
    if pitch < 22:
        raise ValueError("Bốn cột phải có đủ khoảng cách giữa các tâm ô.")
    templates = load_digits()
    cells = []
    for row in range(rows):
        fraction = row / max(1, rows - 1)
        left = (1 - fraction) * top_left + fraction * bottom_left
        right = (1 - fraction) * top_right + fraction * bottom_right
        if len(corners) == 6:
            middle_fraction = (rows // 2) / (rows - 1)
            weight = fraction * (1 - fraction) / (middle_fraction * (1 - middle_fraction))
            middle_left, middle_right = np.array(corners[4:], dtype=float)
            left += weight * (middle_left - ((1 - middle_fraction) * top_left + middle_fraction * bottom_left))
            right += weight * (middle_right - ((1 - middle_fraction) * top_right + middle_fraction * bottom_right))
        for center in np.linspace(left, right, 4):
            cells.append(inspect_slot(image, center, pitch, templates))
    return cells


def open_inventory(root, save_snapshot):
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    existing = getattr(root, "inventory_window", None)
    if existing is not None and existing.winfo_exists():
        existing.deiconify()
        existing.lift()
        return
    window = tk.Toplevel(root)
    root.inventory_window = window
    window.title("Petit Planet · Trong kho")
    window.geometry(f"720x{min(820, root.winfo_screenheight()-90)}")
    window.minsize(540, 510)
    window.configure(bg="#f2f7f5")
    window.attributes("-topmost", True)
    tk.Label(window, text="Kiểm kê sinh vật", font=("Segoe UI", 15, "bold"), bg="#143b38",
             fg="white", anchor="w", padx=16, pady=9).pack(fill="x")
    toolbar = ttk.Frame(window, padding=8)
    toolbar.pack(fill="x")
    body = ttk.Frame(window, padding=8)

    hint = tk.StringVar(value="Mở kho ở trang sinh vật, rồi chụp hoặc chọn ảnh.")
    ttk.Label(window, textvariable=hint, wraplength=640, padding=(12, 3)).pack(fill="x")

    accumulated = Counter()
    by_group = Counter()
    footer = ttk.Frame(window, padding=(8, 0, 8, 8))
    footer.pack(fill="x")
    totals = ttk.Label(footer, font=("Segoe UI", 9))
    totals.pack(side="left")
    body.pack(fill="both", expand=True)

    def groups_text(counts):
        return "   ·   ".join(f"{name} {counts[name]}" for name in GROUPS)

    def refresh_footer():
        totals.configure(text=f"Đã cộng {sum(accumulated.values())} con\n{summary(accumulated)}\n{groups_text(by_group)}")

    def reset():
        accumulated.clear()
        by_group.clear()
        refresh_footer()
        clear()
        hint.set("Mở ảnh hoặc chụp lại kho để bắt đầu lượt quét mới.")

    ttk.Button(footer, text="Quét lại từ đầu", command=reset).pack(side="right")
    refresh_footer()

    def clear():
        window.unbind("<MouseWheel>")
        for child in body.winfo_children():
            child.destroy()

    def review(cells):
        clear()
        hint.set("Kiểm tra số lượng, màu và nhóm dưới từng hình. Ô trống tính 0.")
        header = ttk.Label(body, text="", font=("Segoe UI", 16, "bold"))
        header.pack(pady=4)
        breakdown = ttk.Label(body, font=("Segoe UI", 10, "bold"))
        breakdown.pack()
        categories = ttk.Label(body)
        categories.pack()
        add_button = ttk.Button(body, text="Cộng phần này và lưu kho", style="Go.TButton")
        add_button.pack(pady=4)
        canvas = tk.Canvas(body, highlightthickness=0, bg="#f2f7f5")
        scroll = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        table = ttk.Frame(canvas)
        table_id = canvas.create_window((0, 0), window=table, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(table_id, width=e.width))
        for column in range(4):
            table.columnconfigure(column, weight=1, uniform="items")
        def wheel(event):
            if canvas.winfo_exists() and table.winfo_height() > canvas.winfo_height():
                canvas.yview_scroll(-int(event.delta / 120), "units")
        window.bind("<MouseWheel>", wheel)
        table.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        values = []
        tiers = []
        groups = []
        choices = []

        added = False

        def get_quantities():
            quantities = [int(value.get()) for value in values]
            if min(quantities) < 0 or max(quantities) > 99:
                raise ValueError
            return quantities

        def get_counts():
            return group_counts(zip((tier.get() for tier in tiers), get_quantities()))

        def get_groups():
            return group_counts(zip((group.get() for group in groups), get_quantities()))

        def add():
            nonlocal added
            if not messagebox.askokcancel("Cộng phần đã quét",
                    "Lưu tổng các phần của lần quét này thay cho số kho cũ? Chỉ cộng các hàng chưa quét.",
                    parent=window):
                return
            next_counts = accumulated.copy()
            next_counts.update(get_counts())
            next_groups = by_group.copy()
            next_groups.update(get_groups())
            if not save_snapshot(next_counts, next_groups):
                return
            accumulated.update(get_counts())
            by_group.update(get_groups())
            refresh_footer()
            added = True
            add_button.state(["disabled"])
            add_button.configure(text="Đã cộng phần này")
            for choice in choices:
                choice.state(["disabled"])
            for entry in entries:
                entry.state(["readonly"])

        add_button.configure(command=add)
        entries = []

        def update(*_):
            try:
                quantities = get_quantities()
            except ValueError:
                add_button.state(["disabled"])
                breakdown.configure(text="")
                categories.configure(text="")
                header.configure(text="Nhập 1–99 cho ô có sinh vật, 0 cho ô trống")
                return
            if not added:
                add_button.state(["!disabled"])
            breakdown.configure(text=summary(get_counts()))
            categories.configure(text=groups_text(get_groups()))
            header.configure(text=f"Trong khung: {sum(quantities)} con · {sum(n > 0 for n in quantities)} ô")

        for index, (tile, quantity) in enumerate(cells):
            group = tk.Frame(table, bg="white", padx=4, pady=7)
            group.grid(row=index // 4, column=index % 4, sticky="ew", padx=3, pady=4)
            photo = ImageTk.PhotoImage(tile)
            preview = ttk.Label(group, image=photo)
            preview.image = photo
            preview.pack()
            # Keep a magnified view of the original lower-right corner beside the count.
            line = tk.Frame(group, bg="white")
            line.pack(pady=4)
            crop = tile.crop((53, 53, 92, 87)).resize((72, 60), Image.Resampling.LANCZOS)
            zoom = ImageTk.PhotoImage(crop)
            badge = tk.Label(line, image=zoom, bg="white", bd=0)
            badge.image = zoom
            badge.pack(side="left", padx=(0, 4))
            value = tk.StringVar(value=str(quantity))
            values.append(value)
            value.trace_add("write", update)
            entry = ttk.Entry(line, textvariable=value, width=3, justify="center", font=("Segoe UI", 11, "bold"))
            entry.pack(side="left")
            entries.append(entry)
            tier = tk.StringVar(value=classify(tile) if quantity else UNKNOWN)
            tiers.append(tier)
            tier.trace_add("write", update)
            choice = ttk.Combobox(group, textvariable=tier, values=TIERS, state="readonly", width=10)
            choice.pack(fill="x", pady=2)
            choices.append(choice)
            species = tk.StringVar(value=identify(tile) if quantity else UNKNOWN)
            groups.append(species)
            species.trace_add("write", update)
            selector = ttk.Combobox(group, textvariable=species, values=GROUPS, state="readonly", width=12)
            selector.pack(fill="x")
            choices.append(selector)
        update()

    def select(image):
        rows = simpledialog.askinteger("Số hàng", "Có bao nhiêu hàng nhìn thấy đầy đủ?",
                                       minvalue=1, maxvalue=30, parent=window)
        if rows is None:
            return
        clear()
        display = image.copy()
        window.update_idletasks()
        display.thumbnail((max(260, body.winfo_width()-20), max(160, body.winfo_height()-20)),
                          Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(display)
        canvas = tk.Canvas(body, width=display.width, height=display.height, highlightthickness=0)
        canvas.pack()
        canvas.create_image(0, 0, image=photo, anchor="nw")
        canvas.photo = photo
        points = []
        order = ["ô đầu hàng trên", "ô cuối hàng trên", "ô đầu hàng dưới", "ô cuối hàng dưới",
                 f"ô đầu hàng {rows // 2 + 1}", f"ô cuối hàng {rows // 2 + 1}"]
        hint.set(f"Bấm vào tâm {order[0]}.")

        def mark(event):
            points.append((event.x * image.width / display.width,
                           event.y * image.height / display.height))
            canvas.create_oval(event.x-4, event.y-4, event.x+4, event.y+4,
                               outline="#00FFFF", width=2, tags="marker")
            required = {1: 2, 2: 4}.get(rows, 6)
            if len(points) < required:
                hint.set(f"Bấm vào tâm {order[len(points)]}.")
                return
            corners = points * 2 if rows == 1 else points
            try:
                review(scan_grid(image, corners, rows))
            except ValueError as error:
                messagebox.showerror("Vị trí ô chưa hợp lệ", str(error), parent=window)
                points.clear()
                canvas.delete("marker")
                hint.set(f"Bấm vào tâm {order[0]}.")

        canvas.bind("<Button-1>", mark)

    def load():
        path = filedialog.askopenfilename(parent=window, filetypes=[("Ảnh", "*.png *.jpg *.jpeg *.bmp")])
        if path:
            try:
                with Image.open(path) as image:
                    select(image.convert("RGB"))
            except OSError as error:
                messagebox.showerror("Không mở được ảnh", str(error), parent=window)

    def capture():
        window.withdraw()
        root.withdraw()

        def finish():
            try:
                image = viewport.client(viewport.foreground()).grab().convert("RGB")
            except OSError as error:
                image = None
                message = str(error)
            root.deiconify()
            window.deiconify()
            window.lift()
            if image is not None:
                select(image)
            else:
                messagebox.showerror("Không chụp được màn hình", message, parent=window)

        root.after(2200, finish)

    ttk.Button(toolbar, text="Chụp sau 2 giây", style="Go.TButton", command=capture).pack(side="left", padx=4)
    ttk.Button(toolbar, text="Mở ảnh kho", command=load).pack(side="left", padx=4)
