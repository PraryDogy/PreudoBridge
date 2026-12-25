import os

from PyQt6.QtCore import (QDateTime, QDir, QItemSelectionModel, QMimeData,
                          QModelIndex, Qt, QTimer, QUrl, pyqtSignal)
from PyQt6.QtGui import (QContextMenuEvent, QDrag, QDragEnterEvent,
                         QDragMoveEvent, QDropEvent, QImage, QKeyEvent,
                         QPixmap)
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QLabel,
                             QSplitter, QTableView, QTableWidget)

from cfg import Dynamic, JsonData, Static
from system.items import (ClipboardItemGlob, DataItem, ImgViewItem,
                          MainWinItem, NameUrlItem, TotalCountItem)
from system.shared_utils import ImgUtils
from system.utils import Utils

from ._base_widgets import BaseSignals, UFileSystemModel, UMenu
from .actions import Actions, Menus


class MyFileSystemModel(UFileSystemModel):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cut_rows = set()

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        # 1. Сначала обрабатываем текст заголовков
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            headers = ["Имя", "Размер", "Тип", "Дата изменения"]
            if 0 <= section < len(headers):
                return headers[section]

        # 2. Добавляем перехват выравнивания: центрируем текст по горизонтали и вертикали
        if role == Qt.ItemDataRole.TextAlignmentRole and orientation == Qt.Orientation.Horizontal:
            return Qt.AlignmentFlag.AlignVCenter

        # 3. Для всех остальных случаев вызываем базовый класс
        return super().headerData(section, orientation, role)

    def flags(self, index):
        f = super().flags(index)
        if self.filePath(index) in self.cut_rows:
            return f & ~Qt.ItemFlag.ItemIsEnabled
        return f

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            col = index.column()
            if col == 1:  # Размер
                size = self.size(index)
                if size == 0 and self.isDir(index):
                    return ""
                elif size < 1024:
                    return f"{size} байт"
                elif size < 1024**2:
                    return f"{size/1024:.1f} КБ"
                elif size < 1024**3:
                    return f"{size/1024**2:.1f} МБ"
                else:
                    return f"{size/1024**3:.1f} ГБ"
            elif col == 2:  # Тип
                path = self.filePath(index)
                if self.isDir(index):
                    return "Папка"
                else:
                    ext = os.path.splitext(path)[1].lower()
                    if ext:
                        return f"Файл {ext[1:].upper()}"
                    return "Файл"
            elif col == 3:  # Дата
                dt = self.lastModified(index)
                if isinstance(dt, QDateTime):
                    return dt.toString("dd.MM.yyyy HH:mm")
        return super().data(index, role)


class TableView(QTableView):
    col = 0
    order = Qt.SortOrder.AscendingOrder 
    sizes = [250, 100, 100, 150]

    rename_file = pyqtSignal(NameUrlItem)
    menu_sort_update = pyqtSignal()
    total_count_update = pyqtSignal(TotalCountItem)
    bar_path_update = pyqtSignal(str)
    move_slider = pyqtSignal(int)
    go_to_widget = pyqtSignal(str)
    paste_files = pyqtSignal()
    img_convert_win = pyqtSignal(list)
    collage = pyqtSignal(list)

    files_icon = Utils.scaled(
        qimage=QImage(os.path.join(Static.internal_images_dir, "files.png")),
        size=64
    )

    not_exists_text = "Такой папки не существует. \nВозможно не подключен сетевой диск."
    empty_text = "Нет файлов"

    def __init__(self, main_win_item: MainWinItem):
        super().__init__()

        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDropIndicatorShown(True)

        self.base_signals = BaseSignals()
        self.main_win_item = main_win_item
        self.url_to_index: dict[str, QModelIndex] = {}
        self.url_to_item: dict[str, DataItem] = {}
        self.main_win_item = main_win_item

        self.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.setSortingEnabled(True)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().sectionClicked.connect(self.save_sort_settings)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        self.doubleClicked.connect(self.double_clicked)

        self._model = MyFileSystemModel()
        if main_win_item.abs_current_dir is not None:
            self.setModel(self._model)
            self._model.setRootPath(self.main_win_item.abs_current_dir)
            self.setRootIndex(self._model.index(self.main_win_item.abs_current_dir))
        else:
            self.setModel(None)
            no_images = QLabel(self.not_exists_text, parent=self)
            no_images.setAlignment(Qt.AlignmentFlag.AlignCenter)
            no_images.move(
                (self.width() - no_images.width()) // 2,
                (self.height() - no_images.height()) // 2,
            )
            no_images.show()
            return
        
        self.setSortingEnabled(True)
        self.sortByColumn(TableView.col, TableView.order)
        for i in range(0, 4):
            self.setColumnWidth(i, TableView.sizes[i])
        self._model.directoryLoaded.connect(self.set_url_to_index_)

    def set_url_to_index_(self):
        root_index = self.rootIndex()
        row_count = self._model.rowCount(root_index)
    
        for row in range(row_count):
            index = self._model.index(row, 0, root_index)
            path = self._model.filePath(index)
            self.url_to_index[path] = index

            item = DataItem(path)
            item.set_properties()
            self.url_to_item[path] = item

        if self.main_win_item.go_to_widget:
            self.main_win_item.urls_to_select.append(
                self.main_win_item.go_to_widget
            )
            self.main_win_item.go_to_widget = ""
        for url in self.main_win_item.urls_to_select:
            if url in self.url_to_index:
                index = self.url_to_index.get(url)
                self.select_row(index)
        QTimer.singleShot(100, lambda: self.verticalScrollBar().setValue(0))

        self.setCurrentIndex(QModelIndex())
        self.bar_path_update.emit(self.main_win_item.abs_current_dir)

        if row_count == 0:
            self.no_files = QLabel(self.empty_text, parent=self)
            self.no_files.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.no_files.move(
                (self.width() - self.no_files.width()) // 2,
                (self.height() - self.no_files.height()) // 2,
            )
            self.no_files.show()

    def select_path(self, path: str):
        index = self._model.index(path, 0)
        self.select_row(index)

    def set_first_col_width(self):
        left_menu_w = self.window().findChild(QSplitter).sizes()[0]
        win_w = self.window().width()
        columns_w = sum(TableView.sizes[1:])
        new_w = win_w - left_menu_w - columns_w - 30
        self.setColumnWidth(0, new_w)

    def double_clicked(self, index):
        self.open_thumb(self.get_selected_urls())

    def open_thumb(self, urls: list[str]):
        url_to_data_item = {}
        if len(urls) == 1:
            if os.path.isdir(urls[0]):
                self.base_signals.history_item.emit(urls[0])
                self.base_signals.load_st_grid.emit(urls[0])
                return
            is_selection = False
            for url, _ in self.url_to_index.items():
                if url.endswith(ImgUtils.ext_all):
                    data_item = DataItem(url)
                    data_item.set_properties()
                    url_to_data_item[url] = data_item
        else:
            is_selection = False
            for url in self.get_selected_urls():
                if url.endswith(ImgUtils.ext_all):
                    data_item = DataItem(url)
                    data_item.set_properties()
                    url_to_data_item[url] = data_item
        if url_to_data_item:
            item = ImgViewItem(
                current_url=self.get_selected_urls()[0],
                url_to_data_item=url_to_data_item,
                is_selection=is_selection
            )
            self.base_signals.img_view.emit(item)

    def save_sort_settings(self, index):
        TableView.col = index
        TableView.order = self.horizontalHeader().sortIndicatorOrder()
        self.sortByColumn(TableView.col, TableView.order)

    def toggle_is_cut(self, value: bool):
        Dynamic.is_cut = value

    def open_win_info_cmd(self, src_list: list[str]):
        """
        Открыть окно информации о файле / папке
        """
        data_items = []
        for i in src_list:
            data_item = DataItem(i)
            data_item.set_properties()
            data_items.append(data_item)
        self.base_signals.info.emit(data_items)

    def get_selected_urls(self) -> list[str]:
        urls = []
        selection_model = self.selectionModel()
        selected_rows = selection_model.selectedRows()
        for index in selected_rows:
            file_path = self._model.filePath(index)  # Получаем путь по индексу
            urls.append(file_path)
        return urls

    def open_img_convert_win(self, urls: list[str]):
        urls = [i for i in urls if i.endswith(ImgUtils.ext_all)]
        self.img_convert_win.emit(urls)

    def setup_clipboard(self, urls: list[str], is_cut: bool):
        ClipboardItemGlob.src_dir = self.main_win_item.abs_current_dir
        ClipboardItemGlob.set_is_cut(is_cut)
        ClipboardItemGlob.src_urls.clear()
        for i in urls:
            ClipboardItemGlob.src_urls.append(i)

    def select_row(self, index: QModelIndex):
        self.setCurrentIndex(index)
        tags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        self.selectionModel().select(index, tags)

    def rename_file_cmd(self, filepath: str):
        item = NameUrlItem(
            name=os.path.basename(filepath),
            url=filepath
        )
        self.rename_file.emit(item)

    def folder_actions(self):
        name_path_item = NameUrlItem(
            name=os.path.basename(self.url_under_mouse),
            url=self.url_under_mouse
        )
        self.context_menu.add_action(
            action=self.context_actions.new_main_win,
            callback=lambda: self.base_signals.new_main_win.emit(self.url_under_mouse)
        )
        if self.url_under_mouse in JsonData.favs:
            self.context_menu.add_action(
                action=self.context_actions.fav_remove,
                callback=lambda: self.base_signals.remove_fav.emit(self.url_under_mouse)
            )
        else:
            self.context_menu.add_action(
                action=self.context_actions.fav_add,
                callback=lambda: self.base_signals.new_fav.emit(name_path_item)
            )

    def base_thumb_actions(self):
        self.context_menu.add_action(
            action=self.context_actions.open_thumb,
            callback=lambda: self.open_thumb(self.selected_urls)
        )
        if not self.url_under_mouse.endswith(ImgUtils.ext_all):
            self.folder_actions()
        else:
            self.context_menu.add_menu(
                menu=self.context_menus.open_in_app_menu,
                callback=lambda app_path: self.base_signals.open_in_app.emit((self.selected_urls, app_path))
            )
            self.context_menu.add_action(
                action=self.context_actions.convert_to_jpg,
                callback=lambda: self.open_img_convert_win(self.selected_urls)
            )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.win_info,
            callback=lambda: self.base_signals.info.emit(self.selected_urls)
        )
        self.context_menu.add_action(
            action=self.context_actions.rename,
            callback=lambda: self.rename_file_cmd(self.url_under_mouse)
        )
        self.context_menu.add_action(
            action=self.context_actions.reveal,
            callback=lambda: self.base_signals.reveal_urls.emit(self.selected_urls)
        )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.copy_path,
            callback=lambda: self.base_signals.copy_urls.emit(self.selected_urls)
        )
        self.context_menu.add_action(
            action=self.context_actions.copy_name,
            callback=lambda: self.base_signals.copy_names.emit(self.selected_urls)
        )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.cut_files,
            callback=lambda: self.setup_clipboard(self.selected_urls, True)
        )
        self.context_menu.add_action(
            action=self.context_actions.copy_files,
            callback=lambda: self.setup_clipboard(self.selected_urls, False)
        )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.remove_files,
            callback=lambda: self.base_signals.remove_urls.emit(self.selected_urls)
        )

    def base_grid_actions(self):
        self.context_menu.add_action(
            action=self.context_actions.new_folder,
            callback=lambda: self.base_signals.new_folder.emit()
        )
        if ClipboardItemGlob.src_dir:
            self.context_menu.add_action(
                action=self.context_actions.paste_files,
                callback=lambda: self.paste_files.emit()
            )
        self.context_menu.addSeparator()

        self.context_menu.add_action(
            action=self.context_actions.update_grid,
            callback=lambda: self.base_signals.load_st_grid.emit(self.main_win_item.abs_current_dir)
        )
        self.context_menu.add_menu(
            menu=self.context_menus.change_view,
            callback=lambda mode: self.base_signals.change_view.emit(mode)
        )
        self.context_menu.addSeparator()

        self.context_menu.add_action(
            action=self.context_actions.new_main_win,
            callback=lambda: self.base_signals.new_main_win.emit(self.main_win_item.abs_current_dir)
        )

        if self.main_win_item.abs_current_dir in JsonData.favs:
            self.context_menu.add_action(
                action=self.context_actions.fav_remove,
                callback=lambda: self.base_signals.remove_fav.emit(self.main_win_item.abs_current_dir)
            )
        else:
            item = NameUrlItem(
                name=os.path.basename(self.main_win_item.abs_current_dir),
                url=self.main_win_item.abs_current_dir
            )
            self.context_menu.add_action(
                action=self.context_actions.fav_add,
                callback=lambda: self.base_signals.new_fav.emit(item)
            )


        # if self.main_win_item.abs_current_dir in JsonData.favs:
        #     self.context_menu.add_action(
        #         action=self.context_actions.fav_remove,
        #         callback=lambda: self.fav_cmd(-1, self.main_win_item.abs_current_dir)
        #     )
        # else:
        #     self.context_menu.add_action(
        #         action=self.context_actions.fav_add,
        #         callback=lambda: self.fav_cmd(1, self.main_win_item.abs_current_dir)
        #     )

        
        self.context_menu.addSeparator()

        self.context_menu.add_action(
            action=self.context_actions.win_info,
            callback=lambda: self.base_signals.info.emit(self.selected_urls)
        )
        self.context_menu.add_action(
            action=self.context_actions.reveal,
            callback=lambda: self.base_signals.reveal_urls.emit(self.selected_urls)
        )
        self.context_menu.addSeparator()
        self.context_menu.add_action(
            action=self.context_actions.copy_path,
            callback=lambda: self.base_signals.copy_urls.emit(self.selected_urls)
            
        )
        self.context_menu.add_action(
            action=self.context_actions.copy_name,
            callback=lambda: self.base_signals.copy_names.emit(self.selected_urls)
        )

    def contextMenuEvent(self, event: QContextMenuEvent):
        # определяем выделена ли строка
        index = self.indexAt(event.pos())
        self.url_under_mouse = self._model.filePath(index)
        self.context_menu = UMenu()
        self.context_actions = Actions(self.context_menu)
        self.context_menus = Menus(self.context_menu, self.main_win_item)

        if index.isValid():
            self.selected_urls = self.get_selected_urls()
            # если выделены другие строка но кликнутая не выделена
            # то выделяем только ее
            if self.url_under_mouse not in self.selected_urls:
                self.selected_urls.clear()
                self.select_row(index)
                self.selected_urls = self.get_selected_urls()
            self.base_thumb_actions()

        else:
            self.selected_urls = [self.main_win_item.abs_current_dir, ]
            self.base_grid_actions()

        self.context_menu.show_under_mouse()

    def keyPressEvent(self, a0: QKeyEvent | None) -> None:
        if a0.modifiers() & Qt.KeyboardModifier.ControlModifier:

            if a0.key() == Qt.Key.Key_Up:
                self.base_signals.level_up.emit()

            elif a0.key() == Qt.Key.Key_Down:
                index = self.currentIndex()
                self.double_clicked(index)
                # return
            
            elif a0.key() == Qt.Key.Key_I:
                urls = self.get_selected_urls()
                if not urls:
                    urls = [self.main_win_item.abs_current_dir, ]
                self.open_win_info_cmd(urls)
                # return

            elif a0.key() == Qt.Key.Key_Backspace:
                urls = self.get_selected_urls()
                if urls:
                    self.base_signals.remove_urls.emit(urls)

            elif a0.key() == Qt.Key.Key_X:
                urls = self.get_selected_urls()
                if urls:
                    self.setup_clipboard(urls, True)

            elif a0.key() == Qt.Key.Key_C:
                urls = self.get_selected_urls()
                if urls:
                    self.setup_clipboard(urls, False)

            elif a0.key() == Qt.Key.Key_V:
                if ClipboardItemGlob.src_urls:
                    self.paste_files.emit()

        elif a0.key() in (Qt.Key.Key_Return, Qt.Key.Key_Space):
            if not a0.isAutoRepeat():
                index = self.currentIndex()
                self.double_clicked(index)
            # return

        return super().keyPressEvent(a0)

    def dragEnterEvent(self, a0: QDragEnterEvent):
        if a0.mimeData().hasUrls():
            a0.acceptProposedAction()
    
    def dragMoveEvent(self, event: QDragMoveEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, a0: QDropEvent):
        if not a0.mimeData().urls():
            return
        urls = [
            i.toLocalFile().rstrip(os.sep)
            for i in a0.mimeData().urls()
        ]
        src = os.path.dirname(urls[0])
        if src == self.main_win_item.abs_current_dir:
            print("нельзя копировать в себя через DropEvent")
            return
        else:
            ClipboardItemGlob.src_dir = src
            ClipboardItemGlob.src_urls = urls
            self.paste_files.emit()
        return super().dropEvent(a0)
    
    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.drag_start_position = e.pos()
        return super().mousePressEvent(e)
    
    def mouseMoveEvent(self, e):
        try:
            distance = (e.pos() - self.drag_start_position).manhattanLength()
        except AttributeError:
            return

        if distance < QApplication.startDragDistance():
            return
        
        urls = self.get_selected_urls()
        

        self.drag = QDrag(self)
        self.mime_data = QMimeData()

        img_ = QPixmap.fromImage(self.files_icon)
        self.drag.setPixmap(img_)
        
        urls = [
            QUrl.fromLocalFile(i)
            for i in urls
            ]

        if urls:
            self.mime_data.setUrls(urls)

            self.drag.setMimeData(self.mime_data)
            self.drag.exec(Qt.DropAction.CopyAction)
        return super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        index = self.indexAt(e.pos())
        if not index.isValid():
            self.clearSelection()
            self.setCurrentIndex(QModelIndex())
        super().mouseReleaseEvent(e)

    def deleteLater(self):
        urls = self.get_selected_urls()
        self.main_win_item.urls_to_select = urls
        return super().deleteLater()
    
    def close(self):
        urls = self.get_selected_urls()
        self.main_win_item.urls_to_select = urls
        return super().close()
    
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.model():
            total_width = self.viewport().width()
            other_width = sum(self.columnWidth(i) for i in range(1, self.model().columnCount()))
            self.setColumnWidth(0, total_width - other_width)
