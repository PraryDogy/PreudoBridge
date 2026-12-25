import os
from types import SimpleNamespace

from PyQt6.QtCore import QByteArray, Qt, QTimer, pyqtSignal
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QCheckBox, QGroupBox, QHBoxLayout, QLabel,
                             QVBoxLayout, QWidget)

from cfg import Static,Dynamic
from system.items import MainWinItem, SearchItem

from ._base_widgets import (BaseSignals, BtnNext, BtnSmall, GrayLabel,
                            UMainWidget, UTextEdit)


class WinSearchList(UMainWidget):
    title_text = "Поиск"
    search_place_text = "Место поиска:"
    descr_text = "Вставьте текст"
    ok_text = "Ок"
    cancel_text = "Отмена"
    search_place_limit = 50
    min_w = 400
    min_h = 500
    finished_ = pyqtSignal(list)

    def __init__(self, main_win_item: MainWinItem, search_item: SearchItem):
        super().__init__()
        self.set_always_on_top()
        self.set_close_only()
        self.central_layout.setContentsMargins(10, 5, 10, 5)
        self.setMinimumSize(self.min_w, self.min_h)
        self.setWindowTitle(self.title_text)

        self.main_win_item = main_win_item
        self.search_item = search_item

        self.create_first_row()
        self.create_input_text_edit()
        self.create_convert_btn()
        self.create_buttons()

        self.input_.setText(
            "\n".join(self.search_item.search_list.values())
        )
        self.adjustSize()
    
    def create_first_row(self):
        first_row = QGroupBox()
        first_lay = QVBoxLayout(first_row)
        first_lay.setContentsMargins(2, 5, 2, 5)
        first_lay.setSpacing(5)

        first_title = QLabel(WinSearchList.search_place_text)
        first_lay.addWidget(first_title)

        main_dir_label = QLabel(self.wrap_text(self.main_win_item.abs_current_dir))
        first_lay.addWidget(main_dir_label)

        self.central_layout.addWidget(first_row)

    def create_input_text_edit(self):
        container = QGroupBox()
        self.central_layout.addWidget(container)
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(2, 2, 2, 2)

        self.input_ = UTextEdit()
        self.input_.setPlaceholderText(
            "Введите текст (через запятую или с новой строки)"
        )
        container_layout.addWidget(self.input_)
        self.central_layout.addWidget(container)
    
    def create_convert_btn(self):
        btn = BtnNext("Преобразовать текст в список")
        btn.clicked.connect(self.convert_to_list)
        self.central_layout.addWidget(btn)

    def create_buttons(self):
        btns_wid = QWidget()
        btns_lay = QHBoxLayout(btns_wid)
        btns_lay.setContentsMargins(0, 0, 0, 0)
        btns_lay.setSpacing(10)

        btns_lay.addStretch()

        ok_btn = BtnSmall(WinSearchList.ok_text)
        ok_btn.clicked.connect(self.ok_cmd)
        btns_lay.addWidget(ok_btn)

        can_btn = BtnSmall(WinSearchList.cancel_text)
        can_btn.clicked.connect(self.deleteLater)
        btns_lay.addWidget(can_btn)

        btns_lay.addStretch()

        self.central_layout.addWidget(btns_wid)

    def convert_to_list(self):
        if "," in self.input_.toPlainText():
            lst = self.input_.toPlainText().split(",")
        else:
            lst = self.input_.toPlainText().split("\n")
        
        lst = [
            i.strip("\"\'\n ")
            for i in lst
            if i
        ]
        self.input_.setPlainText(
            "\n".join(lst)
        )

    def wrap_text(self, text: str):
        chunks = [
            text[i:i + WinSearchList.search_place_limit] 
            for i in range(0, len(text), WinSearchList.search_place_limit)
        ]
        return '\n'.join(chunks)

    def ok_cmd(self, *args):
        search_list = [i.strip() for i in self.input_.toPlainText().split("\n") if i]
        self.finished_.emit(search_list)
        self.deleteLater()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.deleteLater()


class BarTopBtn(QWidget):
    clicked = pyqtSignal()
    svg_size = 30
    widget_width = 60

    def __init__(self, filename: str):
        super().__init__()
        self.setFixedWidth(self.widget_width)
        # self.setStyleSheet("background: red")
        self.normal_svg_data = None
        self.solid_svg_data = None

        self.v_lay = QVBoxLayout(self)
        self.v_lay.setContentsMargins(0, 0, 0, 0)
        self.v_lay.setSpacing(1)
        self.v_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.svg_btn = QSvgWidget()
        self.svg_btn.setFixedSize(self.svg_size, self.svg_size)
        self.v_lay.addWidget(self.svg_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        self.lbl = GrayLabel("")
        self.v_lay.addWidget(self.lbl, alignment=Qt.AlignmentFlag.AlignCenter)

        self.load_svg_data(filename)
        self.set_normal_style()

    def load_svg_data(self, filename: str):
        normal_path = os.path.join(
            Static.internal_images_dir,
            filename + ".svg"
        )
        solid_path = os.path.join(
            Static.internal_images_dir,
            filename + "_selected.svg"
        )
        with open(normal_path, "rb") as f:
            self.normal_svg_data = QByteArray(f.read())
        with open(solid_path, "rb") as f:
            self.solid_svg_data = QByteArray(f.read())

    def set_solid_style(self):
        self.svg_btn.load(self.solid_svg_data)

    def set_normal_style(self):
        self.svg_btn.load(self.normal_svg_data)
    
    def mouseReleaseEvent(self, a0):
        self.clicked.emit()
        return super().mouseReleaseEvent(a0)
    
    def enterEvent(self, event):
        self.set_solid_style()
        return super().enterEvent(event)
    
    def leaveEvent(self, a0):
        self.set_normal_style()
        return super().leaveEvent(a0)


class BackBtn(BarTopBtn):
    def __init__(self):
        super().__init__("back")
        self.lbl.setText("Назад")


class ForwardBtn(BarTopBtn):
    def __init__(self):
        super().__init__("forward")
        self.lbl.setText("Вперед")


class LevelUpBtn(BarTopBtn):
    def __init__(self):
        super().__init__("level_up")
        self.lbl.setText("Наверх")


class SearchHereBtn(BarTopBtn):
    def __init__(self):
        super().__init__("filter")
        self.lbl.setText("Фильтр")


class SettingsBtn(BarTopBtn):
    def __init__(self):
        super().__init__("settings")
        self.lbl.setText("Настройки")


class SearchBtn(BarTopBtn):
    def __init__(self):
        super().__init__("magnifier")
        self.lbl.setText("Поиск")


class ViewBtn(BarTopBtn):
    def __init__(self, view_mode: int):
        super().__init__("list_view" if view_mode == 1 else "grid_view")
        self.lbl.setText("Список" if view_mode == 1 else "Сетка")

    def set_view(self, mode: int):
        # иконка и подпись показывают текущий режим
        self.load_svg_data("list_view" if mode == 1 else "grid_view")
        self.lbl.setText("Список" if mode == 1 else "Сетка")
        self.set_solid_style()


class SearchResetBtn(BarTopBtn):
    def __init__(self):
        super().__init__("settings")  # временно, иконку поменяете сами
        self.lbl.setText("Сброс")


class BarTop(QWidget):
    load_search_grid = pyqtSignal()
    search_here = pyqtSignal(list)
    search_reset = pyqtSignal()
    history_items_limit = 100

    def __init__(self, main_win_item: MainWinItem, search_item: SearchItem):
        super().__init__()

        self.base_signals = BaseSignals()
        self.main_win_item = main_win_item
        self.search_item = search_item
        self.history_items: list[str] = []
        self.current_index = -1
        self.search_here_words: list[str] = []

        self.main_lay = QHBoxLayout(self)
        self.main_lay.setContentsMargins(0, 0, 5, 5)
        self.main_lay.setSpacing(0)

        small_ww = 45
        # боковые зоны одинаковой ширины: центр всегда по середине панели
        side_ww = small_ww * 3

        # левая зона: навигация, прижата к левому краю
        left_wid = QWidget()
        left_wid.setMinimumWidth(side_ww)
        left_lay = QHBoxLayout(left_wid)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(0)
        left_lay.setAlignment(Qt.AlignmentFlag.AlignLeft)

        back = BackBtn()
        back.setFixedWidth(small_ww)
        back.clicked.connect(lambda: self.navigate_cmd(-1))
        left_lay.addWidget(back)

        next = ForwardBtn()
        next.setFixedWidth(small_ww)
        next.clicked.connect(lambda: self.navigate_cmd(1))
        left_lay.addWidget(next)

        level_up_btn = LevelUpBtn()
        level_up_btn.setFixedWidth(small_ww)
        level_up_btn.clicked.connect(self.base_signals.level_up.emit)
        left_lay.addWidget(level_up_btn)

        # центральная зона: поиск, по центру панели
        center_wid = QWidget()
        center_lay = QHBoxLayout(center_wid)
        center_lay.setContentsMargins(0, 0, 0, 0)
        center_lay.setSpacing(0)

        self.search_btn = SearchBtn()
        self.search_btn.clicked.connect(self.open_search_win)
        center_lay.addWidget(self.search_btn)

        self.search_here_btn = SearchHereBtn()
        self.search_here_btn.clicked.connect(self.open_search_here_win)
        center_lay.addWidget(self.search_here_btn)

        view_ww = 53
        self.change_view_btn = ViewBtn(self.main_win_item.view_mode)
        self.change_view_btn.setFixedWidth(view_ww)
        self.change_view_btn.clicked.connect(
            lambda: self.base_signals.change_view.emit(1 - self.main_win_item.view_mode)
        )
        center_lay.addWidget(self.change_view_btn)

        self.sett_btn = SettingsBtn()
        self.sett_btn.clicked.connect(self.base_signals.settings.emit)
        center_lay.addWidget(self.sett_btn)

        # правая зона: сброс поиска, видна только при активном поиске
        right_wid = QWidget()
        right_wid.setMinimumWidth(side_ww)
        right_lay = QHBoxLayout(right_wid)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)
        right_lay.setAlignment(Qt.AlignmentFlag.AlignRight)

        self.reset_btn = SearchResetBtn()
        self.reset_btn.clicked.connect(self.search_reset.emit)
        self.reset_btn.setVisible(False)
        right_lay.addWidget(self.reset_btn)

        # боковые зоны растягиваются одинаково, центральная не растягивается
        self.main_lay.addWidget(left_wid, stretch=1)
        self.main_lay.addWidget(center_wid, stretch=0)
        self.main_lay.addWidget(right_wid, stretch=1)

    def update_reset_btn(self):
        # кнопка сброса видна, если есть поиск по всем папкам или «искать здесь»
        active = bool(self.search_item.search_list) or bool(self.search_here_words)
        self.reset_btn.setVisible(active)

    def open_search_win(self):
        # поиск по всем папкам: окно ввода, затем рекурсивный поиск (GridSearch)
        def fin(search_list: list[str]):
            self.search_item.search_list.clear()
            self.search_item.search_list.update(
                {i.lower(): i for i in search_list}
            )
            self.update_reset_btn()
            QTimer.singleShot(1000, self.load_search_grid.emit)

        self.search_win = WinSearchList(self.main_win_item, self.search_item)
        self.search_win.finished_.connect(fin)
        self.search_win.show()
        self.search_win.center(self.window())

    def clear_search(self):
        # вызывается при перезагрузке сетки: поиск по всем папкам и «искать здесь» сбрасываются
        self.search_item.search_list.clear()
        self.search_here_words = []
        self.update_reset_btn()

    def open_search_here_win(self):
        # WinSearchList читает из search_item только search_list, поэтому передаём свой объект
        here_item = SimpleNamespace(
            search_list={w.lower(): w for w in self.search_here_words}
        )
        self.search_here_win = WinSearchList(self.main_win_item, here_item)
        self.search_here_win.finished_.connect(self.apply_search_here)
        self.search_here_win.show()
        self.search_here_win.center(self.window())

    def apply_search_here(self, words: list[str]):
        # фильтр тот же, что в MenuFilters: Dynamic.word_filters применяется в Grid.passes_filter
        self.search_here_words = words
        self.update_reset_btn()
        self.search_here.emit(words)

    def history_item(self, dir: str):
        """
        Добавляет новый путь в историю навигации:

        - Если текущий индекс не на последнем элементе истории, значит пользователь
        отклонился от ветки (перешёл назад и открыл новую папку). В этом случае
        удаляются все элементы после текущего положения: текущий индекс меняется
        в функции navigate_cmd
        - Ограничиваем размер истории 100 элементами.
        - Добавляем новый путь в конец истории.
        - Устанавливаем текущий индекс на последний элемент истории, который был добавлен.

        Пример:
        1. История: ["A", "B", "C"]
        - Текущий индекс: 2 (на "C")
        2. Пользователь нажал "назад", теперь текущий индекс на "B" (индекс 1).
        3. Пользователь открыл новую папку "B2".
        - Так как текущий индекс не на конце истории, мы обрезаем "C", и новая история:
            ["A", "B"]
        4. Добавляем "B2" в конец истории.
        - Новая история: ["A", "B", "B2"]
        - Текущий индекс теперь указывает на "B2" (индекс 2).
        
        Это позволяет предотвратить сохранение старых путей, если пользователь изменил
        направление навигации (например, вернулся назад и затем открыл новую папку).
        """

        if dir == os.sep:
            return

        # Проверяем, отклонился ли пользователь от текущей ветки истории:
        # Если текущий индекс не на последнем элементе списка,
        # значит пользователь перешёл назад и открыл новую папку,
        # поэтому нужно удалить все элементы, которые шли после текущего положения.
        if self.current_index < len(self.history_items) - 1:
            # Убираем все элементы после текущего индекса, чтобы не сохранялись
            # старые пути, если пользователь изменил направление навигации.
            self.history_items = self.history_items[:self.current_index + 1]

        if len(self.history_items) > BarTop.history_items_limit:
            self.history_items.pop(0)
            self.current_index -= 1

        self.history_items.append(dir)
        self.current_index = len(self.history_items) - 1

    def navigate_cmd(self, offset: int):
        """
        Перемещается по истории директорий, изменяя текущую позицию:

        - Параметр `offset` определяет направление навигации:
            - `offset = -1` — переход на один элемент назад в истории.
            - `offset = 1` — переход на один элемент вперёд в истории.
        - Проверяет, что новый индекс находится в допустимом диапазоне истории:
            - Индекс должен быть в пределах от 0 до длины истории минус 1.
        - Если переход возможен, обновляет текущий индекс и эмиттирует сигнал с новым путём для загрузки.
        
        Пример работы:
        - Если мы находимся в директории "B" (индекс 1), и вызван `navigate_cmd(-1)`, то мы перемещаемся в "A" (индекс 0).
        - Если вызван `navigate_cmd(1)`, то мы возвращаемся в "B" (индекс 1), если было возможно двигаться вперёд.
    """

        new_index = self.current_index + offset
        if 0 <= new_index < len(self.history_items):
            self.current_index = new_index
            new_main_dir = self.history_items[self.current_index]
            self.base_signals.load_st_grid.emit(new_main_dir)