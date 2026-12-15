"""Нативная рамка окна Windows поверх Qt.FramelessWindowHint.

Даёт безрамочному окну поведение «как у всех программ Windows»:
растягивание за края/углы нативным циклом ресайза (правильные курсоры,
плавность, Win11 Snap Layouts), Aero Snap при перетаскивании за заголовок
(`TitleBarDragHandle` уже использует `QWindow.startSystemMove`, который
запускает нативный цикл перемещения — Windows включает «прилипание» к
краям экрана для окон со стилем WS_THICKFRAME/WS_CAPTION) и корректный
максимум по рабочей области монитора.

Как это работает: окну возвращаются стили WS_THICKFRAME|WS_CAPTION|…,
а видимая часть рамки убирается перехватом WM_NCCALCSIZE (клиентская
область растягивается на всё окно). Клик по внешним пикселям превращается
в HTLEFT/HTTOP/… через WM_NCHITTEST — дальше Windows сама делает ресайз.

Перехват — через QAbstractNativeEventFilter на QApplication (а НЕ через
переопределение virtual-метода nativeEvent у виджета: тот путь на этой
связке PyQt6/Windows ронял процесс даже с пустым телом обработчика — см.
комментарий в MainWindow._maybe_start_edge_resize). Фильтр никогда не
бросает исключений наружу: всё тело обёрнуто в try/except, любое
непредвиденное — «не обработано» (окно просто ведёт себя как раньше).

Вне win32 (и в offscreen-тестах, где нет настоящего HWND) всё
возвращается как не применено — MainWindow остаётся на прежнем ручном
ресайзе с краёв (`_maybe_start_edge_resize`).
"""

import ctypes
import sys
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QAbstractNativeEventFilter
from PyQt6.QtWidgets import QApplication

GWL_STYLE = -16
WS_MAXIMIZEBOX = 0x00010000
WS_MINIMIZEBOX = 0x00020000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_CAPTION = 0x00C00000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
WM_SIZE = 0x0005

SIZE_RESTORED = 0
SIZE_MINIMIZED = 1
SIZE_MAXIMIZED = 2
SIZE_NAMES = {0: "restored", 1: "minimized", 2: "maximized", 3: "fullscreen_show", 4: "fullscreen"}

HTCLIENT = 1
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17

SM_CXSIZEFRAME = 32
SM_CXPADDEDBORDER = 92

user32 = ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None


class _MSG(ctypes.Structure):
    """Начало настоящей windows.MSG — больше полей не читаем, поэтому
    расхождение хвоста структуры безвредно."""

    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


def border_thickness(hwnd: int) -> int:
    """Толщина ресайз-рамки окна в пикселях (с учётом DPI монитора окна)."""
    get_dpi = getattr(user32, "GetDpiForWindow", None)
    metrics_for_dpi = getattr(user32, "GetSystemMetricsForDpi", None)
    if get_dpi is not None and metrics_for_dpi is not None:
        try:
            dpi = get_dpi(hwnd)
            if dpi:
                return metrics_for_dpi(SM_CXSIZEFRAME, dpi) + metrics_for_dpi(SM_CXPADDEDBORDER, dpi)
        except Exception:
            pass
    return user32.GetSystemMetrics(SM_CXSIZEFRAME) + user32.GetSystemMetrics(SM_CXPADDEDBORDER)


def _diag_log_window_rects() -> Path | None:
    """config/diag.log — диагностика геометрии окна (см. MainWindow._diag_log).
    Возвращает None, если папку настроек создать не удалось."""
    try:
        from src.ui.settings import SETTINGS_PATH

        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        return SETTINGS_PATH.parent / "diag.log"
    except Exception:
        return None


def diag_log(message: str) -> None:
    """Строка диагностики окна в config/diag.log. Любой сбой логгера не
    должен влиять на обработку нативных сообщений."""
    try:
        path = _diag_log_window_rects()
        if path is None:
            return
        with path.open("a", encoding="utf-8") as log:
            log.write(f"[{datetime.now():%H:%M:%S.%f}] {message}\n")
    except Exception:
        pass


class _NativeFrameFilter(QAbstractNativeEventFilter):
    """Обрабатывает нативные сообщения ТОЛЬКО окон, зарегистрированных через
    `enable_native_frame` (чужие HWND — всплывающие доки, меню, диалоги —
    проходят мимо нетронутыми)."""

    def __init__(self) -> None:
        super().__init__()
        self._hwnds: set[int] = set()

    def nativeEventFilter(self, event_type, message):
        try:
            if bytes(event_type) != b"windows_generic_MSG":
                return False, 0
            address = int(message) if message else 0
            if not address:
                return False, 0  # нулевой указатель не разыменовываем (SEGV)
            msg = _MSG.from_address(address)
            hwnd = msg.hwnd or 0
            if hwnd not in self._hwnds:
                return False, 0
            if msg.message == WM_SIZE:
                # Диагностика максимизации: вид и размер нативного ресайза.
                # Нахлёст развёрнутого окна за края монитора (window =
                # monitor + overhang) компенсируется отступами контента на
                # стороне MainWindow.changeEvent — см. тамошний комментарий.
                w = msg.lParam & 0xFFFF
                h = (msg.lParam >> 16) & 0xFFFF
                diag_log(f"win_native WM_SIZE kind={SIZE_NAMES.get(msg.wParam, msg.wParam)} "
                         f"client={w}x{h} hwnd={hwnd:#x}")
                return False, 0
            if msg.message == WM_NCCALCSIZE and msg.wParam:
                return self._nccalcsize(hwnd, msg.lParam)
            if msg.message == WM_NCHITTEST:
                return self._nchittest(hwnd, msg.lParam)
        except Exception:
            # Из нативного колбэка исключение наружу выпустить нельзя —
            # PyQt считает это фатальным (0xC000041D). Любой сбой = «не
            # обработано», окно продолжает вести себя как раньше.
            return False, 0
        return False, 0

    @staticmethod
    def _nccalcsize(hwnd: int, l_param: int) -> tuple[bool, int]:
        """Убирает видимую рамку: клиентская область = ВСЁ окно, всегда
        (и в обычном режиме, и развёрнутом).

        Раньше здесь клиент развёрнутого окна поджимался на толщину рамки
        (компенсация нахлёста Windows за края монитора) — и именно это ломало
        разворот: у полупрозрачного окна (WA_TranslucentBackground) DWM-
        поверхность при таком переключении клиент/окно не пересоздаётся, и
        новый кадр рисовался в старую поверхность прежнего размера —
        интерфейс «застревал» в углу развёрнутого экрана (воспроизведено
        пробой на настоящем main.py; без поджатия всё корректно). Нахлёст
        теперь исключён в источнике — см. обработку WM_GETMINMAXINFO."""
        return True, 0

    @staticmethod
    def _nchittest(hwnd: int, l_param: int) -> tuple[bool, int]:
        """Клик в краевых пикселях окна = нативный ресайз (курсоры и сам
        цикл растягивания рисует Windows). Остальное — не обработано
        (клиентская область, как обычно, достаётся Qt)."""
        if user32.IsZoomed(hwnd):
            return False, 0  # развёрнутое окно не растягивают
        x = ctypes.c_short(l_param & 0xFFFF).value
        y = ctypes.c_short((l_param >> 16) & 0xFFFF).value
        pt = wintypes.POINT(x, y)
        if not user32.ScreenToClient(hwnd, ctypes.byref(pt)):
            return False, 0
        rc = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rc)):
            return False, 0
        border = border_thickness(hwnd)
        at_left = pt.x < border
        at_right = pt.x >= rc.right - border
        at_top = pt.y < border
        at_bottom = pt.y >= rc.bottom - border
        if at_top and at_left:
            return True, HTTOPLEFT
        if at_top and at_right:
            return True, HTTOPRIGHT
        if at_bottom and at_left:
            return True, HTBOTTOMLEFT
        if at_bottom and at_right:
            return True, HTBOTTOMRIGHT
        if at_left:
            return True, HTLEFT
        if at_right:
            return True, HTRIGHT
        if at_top:
            return True, HTTOP
        if at_bottom:
            return True, HTBOTTOM
        return False, 0


_filter: _NativeFrameFilter | None = None


def _installed_filter() -> _NativeFrameFilter:
    global _filter
    if _filter is None:
        _filter = _NativeFrameFilter()
        # installNativeEventFilter не владеет фильтром — держим ссылку
        # на уровне модуля, иначе Python-обёртку собрал бы сборщик мусора.
        app = QApplication.instance()
        if app is None:
            raise RuntimeError("QApplication должен существовать до enable_native_frame")
        app.installNativeEventFilter(_filter)
    return _filter


def enable_native_frame(window) -> bool:
    """Возвращает True, если окну возвращены нативные стили рамки (Windows,
    настоящий HWND). Повторный вызов для того же окна безопасен."""
    if user32 is None:
        return False
    try:
        hwnd = int(window.winId())
        if not hwnd or not user32.IsWindow(hwnd):
            return False  # offscreen/нет окна — ручной ресайз остаётся
        frame_filter = _installed_filter()
        frame_filter._hwnds.add(hwnd)  # фильтр обязан стоять ДО смены стилей
        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        user32.SetWindowLongW(
            hwnd, GWL_STYLE,
            style | WS_THICKFRAME | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX,
        )
        # FRAMECHANGED заставляет пересчитать не-клиентскую область прямо в
        # этом вызове (WM_NCCALCSIZE уйдёт в фильтр) — рамка не мигнёт.
        user32.SetWindowPos(
            hwnd, 0, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        return True
    except Exception:
        return False


def disable_native_frame(window) -> None:
    """Снимает окно с фильтра (закрытие окна) — сообщения его HWND больше
    не перехватываются."""
    if _filter is None or user32 is None:
        return
    try:
        _filter._hwnds.discard(int(window.winId()))
    except Exception:
        pass
