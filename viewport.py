"""Physical Win32 client pixels and the reference coordinates used by the HUD."""
import ctypes as c
from ctypes import wintypes
from dataclasses import dataclass
import os
from PIL import Image, ImageGrab


def dpi():
    u = c.windll.user32
    try:
        if u.SetProcessDpiAwarenessContext(c.c_void_p(-4)):
            return
        if u.SetThreadDpiAwarenessContext(c.c_void_p(-4)):
            return
    except AttributeError:
        pass
    u.SetProcessDPIAware()


def foreground():
    u = c.windll.user32
    u.GetForegroundWindow.restype = wintypes.HWND
    hwnd = u.GetForegroundWindow()
    pid = wintypes.DWORD()
    if hwnd:
        u.GetWindowThreadProcessId(wintypes.HWND(hwnd), c.byref(pid))
    if not pid.value or pid.value == os.getpid():
        raise OSError('Chuyển về game')
    return hwnd


def client(hwnd):
    u = c.windll.user32
    handle = wintypes.HWND(hwnd)
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if (u.IsIconic(handle) or not u.GetClientRect(handle,c.byref(rect))
            or not u.ClientToScreen(handle,c.byref(origin)) or min(rect.right,rect.bottom)<=0):
        raise OSError('Không đọc được vùng chơi')
    result = View(origin.x, origin.y, rect.right, rect.bottom)
    x,y,w,h = (u.GetSystemMetrics(k) for k in (76,77,78,79))
    if origin.x<x or origin.y<y or origin.x+rect.right>x+w or origin.y+rect.bottom>y+h:
        raise OSError('Đưa toàn bộ cửa sổ vào màn hình')
    return result


@dataclass(frozen=True)
class View:
    left: int
    top: int
    width: int
    height: int

    def grab(self):
        return ImageGrab.grab(bbox=(self.left,self.top,self.left+self.width,self.top+self.height),
                              all_screens=True)

    def transform(self, anchor):
        sy = self.height/1080
        if anchor == 'stretch':
            return 0, self.width/1920, sy
        offset = (self.width-1920*sy)*{'left':0,'center':.5,'right':1}[anchor]
        return offset,sy,sy

    def point(self,x,y,anchor='right'):
        offset,sx,sy = self.transform(anchor)
        px,py = round(offset+x*sx),round(y*sy)
        if not (0 <= px < self.width and 0 <= py < self.height):
            raise OSError('Điểm thao tác nằm ngoài game')
        return self.left+px,self.top+py

    def region(self,im,anchor,x=0,y=0,w=1920,h=1080):
        offset,sx,sy = self.transform(anchor)
        box = (round(offset+x*sx),round(y*sy),round(offset+(x+w)*sx),round((y+h)*sy))
        if box == (0,0,im.width,im.height) and im.size == (w,h):
            return im
        return im.crop(box).resize((w,h),Image.Resampling.BICUBIC)
