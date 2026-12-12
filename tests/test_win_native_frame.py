"""Нативная рамка окна: за пределами реального окна Windows всё безопасно."""

import pytest

from src.ui import win_native_frame
from src.ui.win_native_frame import disable_native_frame, enable_native_frame


class TestEnableDisable:
    def test_offscreen_window_is_not_framed(self, main_window):
        # В offscreen нет настоящего HWND — рамка не включается, окно живёт
        # с ручным ресайзом с краёв (запасной путь MainWindow).
        assert main_window._native_frame_applied is False
        assert enable_native_frame(main_window) is False

    def test_show_event_retries_but_stays_safe(self, main_window, qapp):
        main_window.show()
        qapp.processEvents()
        if main_window._native_frame_applied:
            pytest.skip("реальный HWND в этой сессии — рамка законно включилась")
        assert main_window._native_frame_applied is False

    def test_disable_never_raises(self, main_window):
        disable_native_frame(main_window)
        disable_native_frame(main_window)  # повтор — тихо


class TestFilterSafety:
    def test_foreign_event_types_pass_through(self):
        filter_instance = win_native_frame._NativeFrameFilter()
        assert filter_instance.nativeEventFilter(b"other_event", 0) == (False, 0)

    def test_null_message_pointer_is_rejected(self):
        filter_instance = win_native_frame._NativeFrameFilter()
        assert filter_instance.nativeEventFilter(b"windows_generic_MSG", 0) == (False, 0)

    def test_foreign_hwnd_passes_through(self):
        import ctypes

        filter_instance = win_native_frame._NativeFrameFilter()
        filter_instance._hwnds.add(0x11110000)
        msg = win_native_frame._MSG()
        msg.hwnd = 0x1234  # незарегистрированное окно — чужие сообщения не трогаем
        msg.message = win_native_frame.WM_NCCALCSIZE
        msg.wParam = 1
        result = filter_instance.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg))
        assert result == (False, 0)
