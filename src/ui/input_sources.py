"""Модель ручных источников входных сигналов (вкладки «Ввод»).

Чистые классы данных без Qt: логика тиков (осцилляция, пульс, залипание)
отделена от виджетов, чтобы её можно было тестировать без GUI. Виджеты в
`number_input_widget` / `bool_input_widget` ссылаются на эти объекты и держат
свои подписи (несколько карточек могут открывать один и тот же канал — каждая
своя независимая «кнопка»).

Хоткей хранится строкой в PortableText-формате `QKeySequence` (например
`"A"`, `"Ctrl+P"`, `"Space"`); пустая строка — хоткея нет.
"""

BUTTON_TYPES = ("toggle", "push", "pulse")


class NumberSource:
    """Источник числового канала.

    Значение задаётся слайдером (грубо) или спинбоксом («точное значение»),
    либо генерируется само каждый тик, если включена осцилляция: значение
    ходит от min к max и обратно шагом `step` (пила).
    """

    def __init__(self, channel: int):
        self.channel = channel
        self.minimum = 0.0
        self.maximum = 100.0
        self.step = 1.0
        self.exact = False
        self.oscillate = False
        self.value = 0.0
        self.direction = 1
        self.widget = None  # ставит NumberInputWidget

    def advance(self) -> None:
        """Один тик осцилляции: сдвиг на `step` в текущем направлении,
        разворот на границах min/max."""
        if not self.oscillate:
            return
        value = self.value + self.direction * self.step
        if value >= self.maximum:
            self.value = self.maximum
            self.direction = -1
        elif value <= self.minimum:
            self.value = self.minimum
            self.direction = 1
        else:
            self.value = value


class BoolSource:
    """Источник булева канала.

    Поведение кнопки «Сигнал» (и дублирующего хоткея):
    - `toggle` — каждое нажатие переключает состояние (залипающая кнопка);
    - `push` — пока кнопка/клавиша зажата, сигнал активен;
    - `pulse` — одно нажатие даёт ровно один тик активности.
    """

    def __init__(self, channel: int):
        self.channel = channel
        self.button_type: str = "toggle"
        self.hotkey: str = ""
        self.state = False
        self.held = False
        self.pulse_ticks = 0
        self.widget = None  # ставит BoolInputWidget

    def on_pressed(self) -> None:
        if self.button_type == "toggle":
            self.state = not self.state
        elif self.button_type == "push":
            self.held = True
        elif self.button_type == "pulse":
            self.pulse_ticks = 1

    def on_released(self) -> None:
        if self.button_type == "push":
            self.held = False

    def current_value(self) -> bool:
        """Значение источника на текущий тик (вызывается один раз за тик)."""
        if self.button_type == "push":
            return self.held
        if self.button_type == "pulse":
            active = self.pulse_ticks > 0
            if active:
                self.pulse_ticks -= 1
            return active
        return self.state

    def is_active_visual(self) -> bool:
        """Должна ли кнопка светиться «активным» цветом (для виджета)."""
        if self.button_type == "toggle":
            return self.state
        if self.button_type == "push":
            return self.held
        return self.pulse_ticks > 0
