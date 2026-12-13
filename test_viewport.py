import sys
import unittest
from unittest.mock import patch
from PIL import Image
from viewport import View, client
from drop import Controls, Stop


class ViewTests(unittest.TestCase):
    def test_sizes(self):
        for w,h in [(3840,2160),(3200,1800),(3072,1728),(2560,1440),(2048,1536),
                    (1920,1080),(1280,720),(1366,768),(800,600),(3440,1440)]:
            for x,y in ((0,0),(54,89),(-3900,30)):
                v=View(x,y,w,h)
                self.assertEqual(v.point(960,540,'center'),(x+w//2,y+h//2))
                px,py=v.point(1834,45)
                self.assertAlmostEqual(px,x+w-86*h/1080,delta=.51)
                self.assertAlmostEqual(py,y+45*h/1080,delta=.51)
                self.assertEqual(v.point(0,0,'left'),(x,y))

    def test_capture_click_alignment(self):
        v=View(-1600,80,1024,768)
        im=Image.new('RGB',(1024,768))
        x,y=v.point(1140,711)
        im.paste('white',(x-v.left-3,y-v.top-3,x-v.left+3,y-v.top+3))
        self.assertGreater(v.region(im,'right').getpixel((1140,711))[0],220)
        with self.assertRaises(OSError):
            v.point(0,10)

    def test_stop_after_resize_or_move(self):
        io=Controls.__new__(Controls)
        io.hwnd=22
        io.view=View(10,10,1280,720)
        for v in (View(10,10,1600,900),View(20,10,1280,720)):
            with patch('viewport.client',return_value=v),self.assertRaises(Stop):
                io.check_view()

    @unittest.skipUnless(sys.platform=='win32','Windows client area')
    def test_windows_borders(self):
        import tkinter as tk
        import ctypes
        from ctypes import wintypes
        import viewport
        viewport.dpi()
        u=ctypes.windll.user32
        u.GetAncestor.restype=wintypes.HWND
        root=tk.Tk()
        try:
            for borderless in (False,True):
                root.withdraw()
                root.overrideredirect(borderless)
                root.geometry('480x270+50+70')
                root.deiconify()
                root.update()
                handle=u.GetAncestor(wintypes.HWND(root.winfo_id()),2)
                v=client(handle)
                self.assertEqual((v.left,v.top),(root.winfo_rootx(),root.winfo_rooty()))
                self.assertEqual((v.width,v.height),(480,270))
        finally:
            root.destroy()
