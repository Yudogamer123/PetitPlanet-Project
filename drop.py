"""Optional, foreground-only Windows input for explicitly marked inventory slots."""
import base64
import ctypes as c
from ctypes import wintypes
import time
import zlib
import numpy as np
from PIL import ImageTk
import viewport
from drop_masks import MASKS

patterns = {}
for name, (shape, encoded) in MASKS.items():
    bits = np.frombuffer(zlib.decompress(base64.b64decode(encoded)), dtype=np.uint8)
    patterns[name] = np.unpackbits(bits)[:np.prod(shape)].reshape(shape).astype(bool)

centers = [(round(1380 + 105*j + (25,12,5,1,0,0,2,6)[i]), 151+103*i+2*j)
           for i in range(8) for j in range(4)]


class Stop(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Stop(message)


def match(gray, name, x, y, dx=6, dy=5):
    mask = patterns[name]
    h, w = mask.shape
    part = gray[y-dy:y+h+dy, x-dx:x+w+dx]
    if name == 'bag':
        part = part <= 135
    else:
        part = part > (202 if name == 'hud' else 175)
    windows = np.lib.stride_tricks.sliding_window_view(part, mask.shape)
    return np.count_nonzero(windows != mask, axis=(-2,-1)).min() < mask.sum()*.32


def full(gray):
    # Locate the entire warning by sparse foreground/background votes, then
    # compare the complete text. Its vertical position may change.
    mask = patterns['full']
    h, w = mask.shape
    field = gray > 176
    H, W = field.shape
    if H < h or W < w:
        return False
    votes = np.zeros((H-h+1,W-w+1), np.uint8)
    for bit in (True,False):
        yy,xx = np.where(mask == bit)
        for k in np.linspace(0,len(xx)-1,14,dtype=int):
            y,x = yy[k],xx[k]
            votes += field[y:y+votes.shape[0], x:x+votes.shape[1]] == bit
    for y,x in zip(*np.where(votes >= 24)):
        if np.count_nonzero(field[y:y+h,x:x+w] != mask) < mask.sum()*.33:
            return True
    return False


def bag(g):
    return match(g,'bag',1374,24)


def place(g):
    return match(g,'place',1120,695,12,12) and match(g,'show',1117,782,12,12)


def stack(g):
    return match(g,'confirm',1097,811,12,10) and match(g,'cancel',1102,910,12,10)


def tile(frame, i):
    x,y = centers[i]
    return frame.crop((x-46,y-46,x+46,y+46))


def same(frame, before, i):
    def sample(img):
        return np.asarray(tile(img,i),dtype=np.int16)[10:82,10:82]
    delta = np.abs(sample(frame)-sample(before))
    return delta.mean() < 8 and (delta.max(axis=2)>50).mean() < .045


def selected(g,i):
    x,y = centers[i]
    # Light selection halo around an occupied slot.
    yy,xx = np.where(g[y-59:y+60,x-59:x+60]>239)
    if len(xx)<600:
        return False
    for a in range(-6,7,2):
        for b in range(-6,7,2):
            r = (xx-59-a)**2+(yy-59-b)**2
            if np.count_nonzero((r>=45**2)&(r<=51**2))>920:
                return True
    return False


class Controls:
    def __init__(self):
        self.u = c.windll.user32
        self.u.GetForegroundWindow.restype = c.c_void_p
        self.hwnd = self.u.GetForegroundWindow()
        self.pid = self.owner()
        self.u.GetAsyncKeyState(0x77)
        self.view = viewport.client(self.hwnd)
        self.anchor = None

    def check_view(self):
        require(viewport.client(self.hwnd) == self.view,
                'Cửa sổ đã di chuyển hoặc đổi kích thước. Chọn lại các ô.')

    def owner(self):
        pid = wintypes.DWORD()
        if self.hwnd:
            self.u.GetWindowThreadProcessId(wintypes.HWND(self.hwnd), c.byref(pid))
        return pid.value

    def focused(self):
        return bool(self.hwnd and self.pid and self.hwnd == self.u.GetForegroundWindow()
                    and self.owner() == self.pid)

    def restore(self):
        # Ask Windows once, while the confirmation panel still owns focus.
        # If refused, wait for the user. Never switch focus during a drop.
        require(self.pid and self.owner() == self.pid, 'Cửa sổ game đã đóng. Hãy mở lại kho.')
        if not self.focused():
            self.u.SetForegroundWindow(wintypes.HWND(self.hwnd))

    def ready(self):
        return self.focused() and not any(
            self.u.GetAsyncKeyState(k)&0x8000 for k in (1,2,16,17,18,91,92))

    def guard(self):
        require(not (self.u.GetAsyncKeyState(0x77)&0x8001), 'Đã dừng bằng F8.')
        require(self.focused(), 'Game mất tiêu điểm khi đang chạy. Đã dừng để tránh bấm nhầm.')
        require(not any(self.u.GetAsyncKeyState(k)&0x8000 for k in (16,17,18,91,92)),
                'Đang giữ phím bổ trợ.')

    def wait(self, seconds):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            self.guard()
            time.sleep(.02)
        self.guard()

    def frame(self):
        self.guard()
        self.check_view()
        raw = self.view.grab()
        self.raw = raw
        if self.anchor is None:
            for anchor in ('right','stretch','center'):
                im = self.view.region(raw,anchor)
                if bag(np.asarray(im.convert('L'))):
                    self.anchor = anchor
                    break
            require(self.anchor, 'Không nhận ra mục Sinh Vật. Kiểm tra bố cục và độ phân giải.')
        im = self.view.region(raw,self.anchor)
        self.check_view()
        self.guard()
        return im,np.asarray(im.convert('L'))

    def point(self,x,y):
        self.guard()
        self.check_view()
        x,y = self.view.point(x,y,self.anchor)
        require(self.u.SetCursorPos(x,y),'Không đặt được con trỏ.')

        return x,y

    def click(self,x,y):
        x,y = self.point(x,y)
        self.wait(.10)
        self.check_view()
        cursor = wintypes.POINT()
        require(self.u.GetCursorPos(c.byref(cursor)) and abs(cursor.x-x)<=3 and abs(cursor.y-y)<=3,
                'Con trỏ chưa đến đúng vị trí. Kiểm tra chế độ cửa sổ và chuột trong game.')
        self.guard()
        self.u.mouse_event(2,0,0,0,0)
        try:
            self.wait(.055)
        finally:
            self.u.mouse_event(4,0,0,0,0)
        self.point(780,500)
        self.wait(.32)

    def key(self,key,seconds):
        self.guard()
        self.u.keybd_event(key,0,0,0)
        try:
            self.wait(seconds)
        finally:
            self.u.keybd_event(key,0,2,0)


def open_direction(frame):
    """Rank short corridors on the purple pavement in the supplied clip."""
    if frame.size != (1920,1080):
        return None
    rgb = np.asarray(frame.convert("RGB"))[::4,::4].astype(np.int16)
    r,g,b = rgb.transpose(2,0,1)
    floor = ((r >= 52) & (r <= 165) & (g >= 42) & (g <= 170)
             & (r-g >= -14) & (r-g <= 32) & (b-r >= 2)
             & (b-r <= 60) & (b-g >= 5) & (b-g <= 60))
    # Penalise saturated blue, green and orange crates, grass and UI.
    obstacle = (g-r > 18) | (b-r > 63) | (r-g > 38)
    regions = {'A':(455,570,825,815), 'D':(1095,570,1465,815),
               'W':(823,222,1097,405), 'S':(823,805,1097,1020)}
    scores = {}
    for key,(x,y,x2,y2) in regions.items():
        roi = np.s_[y//4:y2//4,x//4:x2//4]
        tiles = floor[roi]
        blocks = [block.mean() for row in np.array_split(tiles,3)
                  for block in np.array_split(row,3,axis=1)]
        clutter = obstacle[roi].mean()
        if tiles.mean() < .86 or min(blocks)<.63 or clutter>.034:
            continue
        texture = np.abs(np.diff(rgb[roi],axis=1)).mean()
        scores[key] = tiles.mean()+.4*min(blocks)-clutter*3-texture*.014
    return max(scores,key=scores.get) if scores else None


def relocate(io, direction):
    require(direction in ('W','A','S','D','auto'),'Hết chỗ. Hãy di chuyển rồi chọn lại.')
    require(bag(io.frame()[1]),'Không thấy kho để đóng.')
    io.click(1834,45)
    io.wait(.65)
    def world():
        g=io.frame()[1]
        return not bag(g) and match(g,'hud',1807,93,6,6)
    require(world(),'Không thấy nút Ba Lô. Đã dừng trước khi di chuyển.')
    if direction == 'auto':
        io.frame()
        direction = open_direction(io.view.region(io.raw,'center'))
        require(direction, 'Không thấy khoảng đường đủ trống. Hãy di chuyển thủ công.')
        require(world(), 'Giao diện thay đổi trước khi di chuyển.')
    io.key(ord(direction),.85)
    io.wait(.35)
    require(world(),'Màn hình thay đổi sau khi di chuyển.')
    io.key(ord('E'),.08)
    io.wait(1)
    im,g=io.frame()
    if not bag(g):
        # Require the inventory close mark and the beige sidebar before switching.
        require(g[30:60,1818:1850].min()<110 and g[15:75,1800:1865].mean()>150
                and g[240:760,1875:1890].mean()>190,'Không nhận ra ba lô.')
        io.click(1834,496)
        io.wait(.55)
    require(bag(io.frame()[1]),'Không mở được mục Sinh Vật.')


def drop_one(io, original, i):
    im,g=io.frame()
    require(bag(g) and same(im,original,i),'Ô đã thay đổi hoặc kho chưa mở.')
    if not (selected(g,i) and place(g)):
        io.click(*centers[i])
    io.wait(.35)
    im,g=io.frame()
    require(bag(g) and selected(g,i) and same(im,original,i) and place(g),
            'Không xác minh được ô đã chọn và nút Vứt.')
    io.click(1140,711)
    confirmed=False
    empty=0
    for _ in range(22):
        im,g=io.frame()
        if full(g):
            return False
        require(bag(g),'Đã rời mục Sinh Vật.')
        if not confirmed and stack(g):
            require(selected(g,i) and same(im,original,i),'Ô thay đổi trước khi xác nhận.')
            io.click(1120,830)
            confirmed=True
        elif not stack(g) and not place(g) and not same(im,original,i):
            empty+=1
            if empty>=2:
                return True
        else:
            empty=0
        io.wait(.095)
    raise Stop('Không xác minh được kết quả. Hãy kiểm tra kho.')


def execute(io, original, indices, direction, completed):
    moved=False
    for i in sorted(indices,reverse=True):
        if not drop_one(io,original,i):
            require(not moved,'Vẫn hết chỗ. Đã dừng sau một lần di chuyển.')
            io.wait(2)
            relocate(io,direction)
            moved=True
            require(drop_one(io,original,i),'Vẫn hết chỗ sau khi di chuyển.')
        completed.append(i)


def wait_for_game(root, io, run, warn):
    deadline = time.monotonic()+15
    def poll(stable_since=None):
        now = time.monotonic()
        if io.u.GetAsyncKeyState(0x77)&0x8001:
            root.deiconify()
            return
        if now >= deadline:
            root.deiconify()
            warn('Chưa trở lại cửa sổ game sau 15 giây. Lần sau dùng Alt+Tab về game rồi thả phím.')
            return
        if not io.ready():
            stable_since = None
        elif stable_since is None:
            stable_since = now
        elif now-stable_since >= .7:
            run()
            return
        root.after(50,poll,stable_since)
    root.after(100,poll)


def open_drop(root):
    import tkinter as tk
    from tkinter import messagebox, ttk
    if not messagebox.askokcancel('Vứt theo ô · Thử nghiệm',
            'Mở Ba Lô → Sinh Vật, cuộn lên đầu và đưa chuột ra ngoài lưới. '
            'Cửa sổ hoặc không viền, tiếng Việt. Giữ nguyên vị trí và kích thước game khi vứt.\n\n'
            'Sau khi bấm OK, chuyển về game trong 5 giây để chụp các ô. '
            'Chưa có thao tác vứt ở bước này.',parent=root):
        return
    root.withdraw()
    def snapshot():
        try:
            io=Controls()
            original,g=io.frame()
            require(bag(g) and not stack(g) and not full(g),'Hãy mở đúng mục Sinh Vật và đóng hộp chọn số lượng.')
        except Exception as error:
            root.deiconify()
            messagebox.showwarning('Vứt theo ô',str(error),parent=root)
            return
        root.deiconify()
        panel=tk.Toplevel(root)
        panel.title('Vứt theo ô · Thử nghiệm')
        panel.attributes('-topmost',True)
        panel.grab_set()
        panel.configure(bg='#f2f7f5',padx=14,pady=10)
        tk.Label(panel,text='Chọn từng ô muốn vứt',font=('Segoe UI',13,'bold'),
                 fg='#143b38',bg='#f2f7f5').pack()
        ttk.Label(panel,text='Vứt cả chồng, kể cả vật phẩm hiếm. F8 để dừng.').pack(pady=5)
        grid=tk.Frame(panel,bg='#f2f7f5')
        grid.pack()
        chosen=set()
        buttons=[]
        def mark(i):
            chosen.symmetric_difference_update({i})
            buttons[i].configure(bg='#087963' if i in chosen else '#e4e9e6',
                                 relief='sunken' if i in chosen else 'flat')
            start.configure(text=f'Vứt {len(chosen)} ô đã chọn',state='normal' if chosen else 'disabled')
        side=max(20,min(58,(panel.winfo_screenheight()-300)//8))
        for i in range(32):
            pic=ImageTk.PhotoImage(tile(original,i).resize((side,side)))
            b=tk.Button(grid,image=pic,relief='flat',bd=4,bg='#e4e9e6',command=lambda n=i:mark(n))
            b.image=pic
            b.grid(row=i//4,column=i%4,padx=2,pady=1)
            buttons.append(b)
        opts=('Dừng tại chỗ','Tự tìm chỗ','W · Tiến','A · Trái','S · Lùi','D · Phải')
        move=tk.StringVar(value=opts[0])
        row=ttk.Frame(panel)
        row.pack(pady=7)
        ttk.Label(row,text='Hết chỗ').pack(side='left',padx=6)
        ttk.Combobox(row,textvariable=move,values=opts,width=16,state='readonly').pack(side='left')
        def begin():
            direction=('', 'auto', 'W', 'A', 'S', 'D')[opts.index(move.get())]
            if not chosen or not messagebox.askyesno('Xác nhận vứt',
                    f'Vứt toàn bộ sinh vật trong {len(chosen)} ô đã chọn? Có thể mất vật phẩm.\n'
                    + (f'Hết chỗ sẽ thử đi {direction if direction != "auto" else "theo hướng trống"} trong 0,85 giây một lần.\n' if direction else '')
                    + 'App sẽ quay lại game. Nếu chưa thấy game, dùng Alt+Tab trong 15 giây. Sau đó thả phím và chuột. Giữ F8 để dừng.',
                    parent=panel,default='no',icon='warning'):
                return
            panel.grab_release()
            root.withdraw()
            try:
                io.restore()
            except Stop as error:
                panel.destroy()
                root.deiconify()
                messagebox.showwarning('Vứt theo ô',str(error),parent=root)
                return
            panel.destroy()
            def run():
                done=[]
                result='Đã xử lý các ô đã chọn.'
                try:
                    _, current = io.frame()
                    require(bag(current) and not stack(current) and not full(current),
                            'Đã trở về game nhưng chưa thấy kho Sinh Vật. Chưa bấm chuột.')
                    io.point(780,500)
                    io.wait(.3)
                    execute(io,original,chosen,direction,done)
                except Exception as error:
                    result=str(error)
                finally:
                    root.deiconify()
                messagebox.showinfo('Vứt theo ô',f'{result}\nÔ đã thay đổi: {len(done)}/{len(chosen)}. '
                                    'Quét lại kho để cập nhật tổng.',parent=root)
            wait_for_game(root,io,run,lambda reason: messagebox.showwarning(
                'Vứt theo ô', reason, parent=root))
        start=ttk.Button(panel,text='Chưa chọn ô',state='disabled',command=begin,style='Go.TButton')
        start.pack(fill='x')
    root.after(5000,snapshot)
