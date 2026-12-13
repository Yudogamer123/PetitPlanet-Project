import unittest
from unittest.mock import Mock, patch
import drop


class FocusTests(unittest.TestCase):
    def setUp(self):
        self.io = drop.Controls.__new__(drop.Controls)
        self.io.hwnd = 123
        self.io.pid = 999
        self.io.owner = Mock(return_value=999)
        self.io.u = Mock()
        self.io.view = drop.viewport.View(30,40,1280,720)
        self.io.anchor = 'right'
        self.io.check_view = Mock()
        self.io.u.GetAsyncKeyState.return_value = 0
        self.io.u.GetForegroundWindow.return_value = 456

    def simulate(self, switch=None):
        root, run, warn = Mock(), Mock(), Mock()
        timers = []
        root.after.side_effect = lambda ms, fn, *args: timers.append((ms,fn,args))
        with patch.object(drop.time,'monotonic',return_value=0) as clock:
            drop.wait_for_game(root,self.io,run,warn)
            while timers:
                ms,fn,args = timers.pop()
                clock.return_value += ms/1000
                if switch is not None and clock.return_value >= switch:
                    self.io.u.GetForegroundWindow.return_value = 123
                fn(*args)
        return run, warn

    def test_late_return(self):
        self.io.restore()
        self.io.u.SetForegroundWindow.assert_called_once()
        run,warn = self.simulate(8)
        run.assert_called_once()
        warn.assert_not_called()

    def test_timeout(self):
        run,warn = self.simulate()
        run.assert_not_called()
        warn.assert_called_once()
        self.io.u.mouse_event.assert_not_called()

    def test_stop(self):
        self.io.u.GetAsyncKeyState.return_value = 0x8000
        run,warn = self.simulate(0)
        run.assert_not_called()
        warn.assert_not_called()

    def test_changed_window(self):
        with self.assertRaises(drop.Stop):
            self.io.click(100,100)
        self.io.u.mouse_event.assert_not_called()
        self.io.u.SetForegroundWindow.assert_not_called()

    def test_reused_handle(self):
        self.io.owner.return_value = 888
        with self.assertRaises(drop.Stop):
            self.io.restore()
        self.io.u.SetForegroundWindow.assert_not_called()

    def test_cursor_miss(self):
        self.io.u.GetForegroundWindow.return_value = 123
        with self.assertRaises(drop.Stop):
            self.io.click(100,100)
        self.io.u.mouse_event.assert_not_called()
