import os

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QCloseEvent, QKeyEvent, QPalette,
                         QResizeEvent)
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QSplitter,
                             QTabWidget, QVBoxLayout, QWidget)

from cfg import JsonData, Static, Themes
from system.items import (ClipboardItemGlob, DataItem, ImgViewItem,
                          MainWinItem, NameUrlItem, SearchItem, SortItem)
from system.multiprocess import BaseProcessWorker
from system.paletes import UPallete
from system.shared_utils import ImgUtils
from system.tasks import FileRemover, RevealFiles, UThreadPool
from system.utils import Utils

from ._base_widgets import UMainWindow, USep
from .bar_macos import BarMacos
from .bar_path import BarPath
from .bar_sort import BarSort
from .bar_top import BarTop
from .grid import Grid
from .grid_search import GridSearch
from .grid_standart import GridStandart
from .menu_favs import MenuFavs
from .menu_filters import MenuFilters
from .menu_tree import MenuTree
from .table_view import TableView
from .win_collage import WinCollage
from .win_copy_files import WinCopyFiles
from .win_go_to import WinGoTo
from .win_img_convert import WinImgConvert
from .win_img_view import WinImgView
from .win_info import WinInfo, WinInfoFav
from .win_remove_files import WinRemoveFiles
from .win_rename import WinRename
from .win_servers import WinServers
from .win_settings import WinSettings
from .win_warn import WinWarn

# Ссылки на открытые диалоги: без них Python удалит окно, пока оно видно
_open_dialogs: set = set()


def _keep_alive(win):
    _open_dialogs.add(win)
    win.destroyed.connect(lambda *_: _open_dialogs.discard(win))
    return win


class TreeFavsWid(QTabWidget):
    def __init__(self):
        super().__init__()
        self.tabBarClicked.connect(self.tab_cmd)

    def tab_cmd(self, index: int):
        self.setCurrentIndex(index)


class ScrollUpBtn(QSvgWidget):
    clicked = pyqtSignal()
    icon_path = os.path.join(Static.internal_images_dir, "up.svg")
    icon_size = 40

    def __init__(self):
        super().__init__()
        self.load(self.icon_path)
        self.setFixedSize(self.icon_size, self.icon_size)
        
    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        return super().mouseReleaseEvent(ev)
    

class NoPathWin(WinWarn):
    def __init__(self):
        text = (
            "Такой папки не существует."
            "\nВозможно не подключен сетевой диск."
        )
        super().__init__(text)
        self.setFixedWidth(300)


class WinMain(UMainWindow):
    resize_ms = 100
    grid_index = 3
    min_width_ = 800
    min_height_ = 500
    left_menu_w = 240
    base_dir = os.path.expanduser("~/Downloads")
    splitter_handle_width = 12
    folders_text = "Папки"
    favs_text = "Избранное"
    scroll_up_width_offset = 70
    scroll_up_height_offset = 110
    first_load = True
    # все открытые окна WinMain: иначе закрытые остаются в памяти
    open_windows: list = []
    list_text = "Список"
    grid_text = "Сетка"
    search_text = "Собираю информацию"
    search_fin_text = "Поиск завершен"

    def __init__(self, dir: str = base_dir):
        super().__init__()
        self.setMinimumSize(WinMain.min_width_, WinMain.min_height_)
        self.resize(Static.base_ww, Static.base_hh)
    
        self.search_item = SearchItem(
            search_list=dict(),
            missed_files=dict(),
            root_dir=str(),
            queue=None,
            engine=None,
            fs_id=str(),
            rel_parent=str(),
            db_items=dict(),
            new_items=list()
        )
        sort_item = SortItem(
            item_type=SortItem.filename,
            reversed=False
        )

        self.main_win_item = MainWinItem(
            urls_to_select=list(),
            go_to_widget=str(),
            abs_current_dir=dir,
            view_mode=0,
            fs_id=str(),
            rel_parent=str(),
            sort_item=sort_item
        )
        self.main_win_item.set_current_dir(dir)

        if WinMain.first_load:
            self.change_theme()
            WinMain.first_load = False

        self.resize_timer = QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self.resize_timer_timeout)

        # --- Меню и панель ---
        self.bar_macos = BarMacos()
        self.bar_macos.new_win.connect(
            lambda: self.new_main_win_open(self.base_dir)
        )
        self.bar_macos.servers_win.connect(self.servers_win_open)
        self.bar_macos.settings_win.connect(self.settings_win_open)
        self.bar_macos.go_to_win.connect(self.go_to_win)
        self.setMenuBar(self.bar_macos)

        # --- Основной layout ---
        main_lay = QHBoxLayout(self.centralWidget())
        main_lay.setContentsMargins(5, 0, 5, 0)
        main_lay.setSpacing(0)

        # --- Левый виджет ---
        left_side_widget = QSplitter()
        left_side_widget.setHandleWidth(WinMain.splitter_handle_width)
        left_side_widget.setOrientation(Qt.Orientation.Vertical)
        left_side_widget.setContentsMargins(0, 0, 0, 5)

        tree_favs_wid = TreeFavsWid()

        self.menu_tree = MenuTree(self.main_win_item)
        tree_favs_wid.addTab(self.menu_tree, WinMain.folders_text)

        self.menu_favs = MenuFavs(self.main_win_item)
        tree_favs_wid.addTab(self.menu_favs, WinMain.favs_text)
        left_side_widget.addWidget(tree_favs_wid)

        tree_favs_wid.setCurrentIndex(1)

        self.menu_filters = MenuFilters()
        left_side_widget.addWidget(self.menu_filters)
        left_side_widget.setSizes([
            self.min_height_ - 120,
            120
        ])

        # --- Правый виджет ---
        right_side_widget = QWidget()
        self.right_side_layout = QVBoxLayout(right_side_widget)
        self.right_side_layout.setContentsMargins(0, 0, 0, 0)
        self.right_side_layout.setSpacing(0)

        self.bar_top = BarTop(self.main_win_item, self.search_item)
        self.bar_top.history_item(dir)
        self.right_side_layout.addWidget(self.bar_top)
        self.right_side_layout.addWidget(USep())

        self.grid = Grid(self.main_win_item)
        self.right_side_layout.addWidget(self.grid)
        self.grid_index = self.right_side_layout.indexOf(self.grid)
        self.right_side_layout.addWidget(USep())

        self.bar_path = BarPath(self.main_win_item)
        self.right_side_layout.addWidget(self.bar_path)
        self.right_side_layout.addWidget(USep())

        self.bar_sort = BarSort(self.main_win_item)
        self.right_side_layout.addWidget(self.bar_sort)

        self.main_splitter = QSplitter()
        self.main_splitter.setHandleWidth(WinMain.splitter_handle_width)
        self.main_splitter.addWidget(left_side_widget)
        self.main_splitter.addWidget(right_side_widget)
        self.main_splitter.setSizes([
            WinMain.left_menu_w,
             self.width() - WinMain.left_menu_w
        ])
        self.main_splitter.setContentsMargins(0, 5, 0, 0)
        main_lay.addWidget(self.main_splitter)

        # --- ScrollUp кнопка ---
        self.scroll_up = ScrollUpBtn()
        self.scroll_up.setParent(self)
        self.scroll_up.clicked.connect(
            lambda: self.grid.verticalScrollBar().setValue(0)
        )

        self.setup_signals()
        self.load_st_grid(dir)

    def setup_signals(self):
        """
        Сигналы подключаются после инициации всех виджетов
        Без лямбды не сработают, потому что self.grid динамически меняется
        """
        self.main_splitter.splitterMoved.connect(
            lambda: self.resize_timer.start(WinMain.resize_ms)
        )

        self.menu_tree.base_signals.history_item.connect(self.bar_top.history_item)
        self.menu_tree.base_signals.load_st_grid.connect(self.load_st_grid)
        self.menu_tree.base_signals.new_main_win.connect(self.new_main_win_open)
        self.menu_tree.base_signals.new_fav.connect(self.new_fav)
        self.menu_tree.base_signals.remove_fav.connect(self.remove_fav)
        self.menu_tree.base_signals.reveal_urls.connect(self.reveal_urls)
        self.menu_tree.base_signals.copy_urls.connect(self.copy_urls)
        self.menu_tree.base_signals.copy_names.connect(self.copy_names)

        self.menu_favs.base_signals.history_item.connect(self.bar_top.history_item)
        self.menu_favs.base_signals.load_st_grid.connect(self.load_st_grid)
        self.menu_favs.base_signals.new_main_win.connect(self.new_main_win_open)
        self.menu_favs.base_signals.new_fav.connect(self.new_fav)
        self.menu_favs.base_signals.remove_fav.connect(self.remove_fav)
        self.menu_favs.base_signals.reveal_urls.connect(self.reveal_urls)
        self.menu_favs.base_signals.copy_urls.connect(self.copy_urls)
        self.menu_favs.base_signals.copy_names.connect(self.copy_names)
        self.menu_favs.rename_fav.connect(self.rename_fav)
        self.menu_favs.get_info_fav.connect(self.info_fav_win_open)

        self.menu_filters.filter_grid.connect(
            lambda: self.grid.filter()
        )
        self.menu_filters.base_signals.rearrange_grid.connect(
            lambda: self.grid.rearrange()
        )

        self.bar_top.load_search_grid.connect(self.load_search_grid)
        self.bar_top.base_signals.level_up.connect(self.level_up)
        self.bar_top.base_signals.load_st_grid.connect(self.load_st_grid)
        self.bar_top.base_signals.new_main_win.connect(self.new_main_win_open)
        self.bar_top.base_signals.settings.connect(self.settings_win_open)
        self.bar_top.search_here.connect(self.search_here_cmd)
        self.bar_top.base_signals.change_view.connect(self.change_view_cmd)

        self.bar_path.base_signals.history_item.connect(self.bar_top.history_item)
        self.bar_path.base_signals.load_st_grid.connect(self.load_st_grid)
        self.bar_path.base_signals.info.connect(self.info_win_open)
        self.bar_path.base_signals.new_fav.connect(self.new_fav)
        self.bar_path.base_signals.remove_fav.connect(self.remove_fav)
        self.bar_path.base_signals.new_main_win.connect(self.new_main_win_open)
        self.bar_path.base_signals.reveal_urls.connect(self.reveal_urls)
        self.bar_path.base_signals.copy_names.connect(self.copy_names)
        self.bar_path.base_signals.copy_urls.connect(self.copy_urls)
        self.bar_path.base_signals.img_view.connect(self.img_view_win_open)

        self.bar_sort.go_to_win_open.connect(
            self.go_to_toggle
        )
        self.bar_sort.sort_grid.connect(
            lambda: self.grid.sort()
        )
        self.bar_sort.base_signals.resize_grid.connect(
            lambda: self.grid.resize_thumbs()
        )
        self.bar_sort.base_signals.rearrange_grid.connect(
            lambda: self.grid.rearrange()
        )

    def change_theme(self):
        app: QApplication = QApplication.instance()
        if JsonData.theme == Themes.macos:
            app.setPalette(QPalette())
            app.setStyle("macos")
        elif JsonData.theme == Themes.dark:
            app.setPalette(UPallete.dark())
            app.setStyle("macos")
        else:
            app.setPalette(UPallete.light())
            app.setStyle("macos")
        
        if not WinMain.first_load:
            self.grid.reload_rubber()

    def img_view_win_open(self, item: ImgViewItem):

        self.img_view_win = _keep_alive(WinImgView(item))
        self.img_view_win.move_to_wid.connect(
            lambda item: self.grid.select_single_thumb(item)
        )
        self.img_view_win.base_signals.info.connect(self.info_win_open)
        self.img_view_win.base_signals.open_in_app.connect(self.open_in_app)
        self.img_view_win.base_signals.reveal_urls.connect(self.reveal_urls)
        self.img_view_win.base_signals.copy_urls.connect(self.copy_urls)
        self.img_view_win.base_signals.copy_names.connect(self.copy_names)
        if WinImgView.ww == 0:
            self.img_view_win.resize(Static.base_ww, Static.base_hh)
            self.img_view_win.center(self.window())
        else:
            self.img_view_win.resize(WinImgView.ww, WinImgView.hh)
            self.img_view_win.move(WinImgView.xx, WinImgView.yy)
        self.img_view_win.show()

    def go_to_win(self):
        self.go_win = _keep_alive(WinGoTo())
        self.go_win.closed.connect(self.go_to_cmd)
        self.go_win.center(self)
        self.go_win.show()

    def go_to_toggle(self):
        if JsonData.go_to_now:
            self.go_to_cmd(Utils.read_from_clipboard())
        else:
            self.go_to_win()

    def go_to_cmd(self, user_path: str):

        def finalize(path: str):
            if os.path.isdir(path):
                self.load_st_grid(path)
            elif path.endswith(ImgUtils.ext_all):
                self.main_win_item.go_to_widget = path
                self.load_st_grid(os.path.dirname(path))

        if os.path.exists(user_path):
            finalize(user_path)
            return

        fixed_path = self.main_win_item.fix_network_path(user_path)
        if fixed_path:
            finalize(fixed_path)
        else:
            self.no_path_win = _keep_alive(NoPathWin())
            QTimer.singleShot(100, lambda: (
                self.no_path_win.center(self.window()),
                self.no_path_win.show()
            ))

    def img_convert_win_open(self, urls: list[str]):
        self.convert_win = _keep_alive(WinImgConvert(urls))
        self.convert_win.center(self.window())
        self.convert_win.show()

    def settings_win_open(self, *args):
        self.sett_win = _keep_alive(WinSettings())
        self.sett_win.show_texts_sig.connect(
            lambda: self.bar_top.toggle_texts()
        )
        self.sett_win.theme_changed.connect(
            lambda: QTimer.singleShot(100, self.change_theme)
        )
        self.sett_win.center(self)
        self.sett_win.show()

    def level_up(self):
        new_main_dir = os.path.dirname(self.main_win_item.abs_current_dir)
        if new_main_dir != os.sep:
            self.bar_top.history_item(new_main_dir)
            self.main_win_item.go_to_widget = self.main_win_item.abs_current_dir
            self.load_st_grid(new_main_dir)

    def resize_timer_timeout(self):
        self.grid.resize_thumbs()
        self.grid.rearrange_if_needed()

    def new_main_win_open(self, path: str, offset: int = 20):
        new_win = WinMain(path)
        WinMain.open_windows.append(new_win)
        x, y = self.window().x(), self.window().y()
        new_win.move(x + offset, y + offset)
        new_win.show()

    def setup_grid_signals(self):
        self.grid.base_signals.new_fav.connect(self.new_fav)
        self.grid.base_signals.remove_fav.connect(self.remove_fav)
        self.grid.base_signals.load_st_grid.connect(self.load_st_grid)
        self.grid.base_signals.new_main_win.connect(self.new_main_win_open)
        self.grid.base_signals.level_up.connect(self.level_up)
        self.grid.base_signals.history_item.connect(self.bar_top.history_item)
        self.grid.base_signals.change_view.connect(self.change_view_cmd)
        self.grid.base_signals.info.connect(self.info_win_open)
        self.grid.base_signals.img_view.connect(self.img_view_win_open)
        self.grid.base_signals.reveal_urls.connect(self.reveal_urls)
        self.grid.base_signals.copy_urls.connect(self.copy_urls)
        self.grid.base_signals.copy_names.connect(self.copy_names)
        self.grid.base_signals.open_in_app.connect(self.open_in_app)
        self.grid.base_signals.remove_urls.connect(self.remove_urls)
        self.grid.base_signals.new_folder.connect(self.new_folder)

        self.bar_top.search_reset.connect(self.reset_search_cmd)

        self.grid.rename_file.connect(self.rename_file)
        self.grid.menu_sort_update.connect(self.bar_sort.sort_menu_update)
        self.grid.total_count_update.connect(self.bar_sort.sort_frame.set_total_text)
        self.grid.bar_path_update.connect(self.bar_path.update)
        self.grid.move_slider.connect(self.bar_sort.move_slider)
        self.grid.go_to_widget.connect(self.go_to_cmd)
        self.grid.paste_files.connect(self.paste_files)
        self.grid.img_convert_win.connect(self.img_convert_win_open)
        self.grid.collage.connect(self.win_collage_open)

        self.grid.verticalScrollBar().valueChanged.connect(self.scroll_up_toggle)

    def load_search_grid(self):
        self.grid.grid_wid.hide()
        self.detach_grid()
        self.grid = GridSearch(
            main_win_item=self.main_win_item,
            search_item=self.search_item,
            parent=self
        )
        self.setup_grid_signals()
        self.grid.search_finished.connect(
            lambda: self.setWindowTitle(self.search_fin_text)
        )
        self.grid.title_text.connect(
            lambda text: self.setWindowTitle(text)
        )
        self.right_side_layout.insertWidget(self.grid_index, self.grid)
        self.setWindowTitle(self.search_text)
        self.scroll_up.hide()
        self.menu_filters.set_disabled(True)
        QTimer.singleShot(100, self.grid.setFocus)

    def win_collage_open(self, data_items: list[DataItem]):
        self.win_collage = _keep_alive(WinCollage(data_items))
        self.win_collage.center(self)
        self.win_collage.show()

    def info_fav_win_open(self, name_url_item: NameUrlItem):
        self.win_info = _keep_alive(WinInfoFav(name_url_item))
        self.win_info.copy_text.connect(
            lambda text: Utils.write_to_clipboard(text)
        )
        self.win_info.base_signals.reveal_urls.connect(
            lambda urls: self.reveal_urls(urls)
        )
        self.win_info.center(self)
        self.win_info.show()

    def info_win_open(self, urls: list[str]):
        self.win_info = _keep_alive(WinInfo(urls))
        self.win_info.copy_text.connect(
            lambda text: Utils.write_to_clipboard(text)
        )
        self.win_info.base_signals.reveal_urls.connect(
            lambda urls: self.reveal_urls(urls)
        )
        self.win_info.center(self.window())
        self.win_info.show()
        
    def paste_files(self):
        ClipboardItemGlob.dst_dir = self.main_win_item.abs_current_dir
        self.win_copy = _keep_alive(WinCopyFiles())
        self.win_copy.center(self.window())
        self.win_copy.show()
        QTimer.singleShot(300, self.win_copy.raise_)

    def disable_wids(self, value: bool):
        self.bar_sort.sort_frame.setDisabled(value)
        self.bar_sort.slider.setDisabled(value)
        self.menu_filters.set_disabled(value)

    def copy_urls(self, urls: list[str]):
        Utils.write_to_clipboard("\n".join(urls))

    def reveal_urls(self, urls: list[str]):
        UThreadPool.start(RevealFiles(urls))

    def copy_names(self, urls: list[str]):
        names = []
        for i in urls:
            basename = os.path.basename(i)
            if os.path.isdir(i):
                names.append(basename)
            else:
                names.append(os.path.splitext(basename)[0])
        Utils.write_to_clipboard("\n".join(names))

    def rename_fav(self, fav_item: NameUrlItem):
        
        def finished(text: str):
            fav_item.name = text
            self.menu_favs.rename_fav_finalize(fav_item)

        self.rename_win = _keep_alive(WinRename(fav_item.name))
        self.rename_win.finished_.connect(lambda text: finished(text))
        self.rename_win.center(self.window())
        self.rename_win.show()

    def new_fav(self, fav_item: NameUrlItem):
        
        def finished(text: str):
            fav_item.name = text
            self.menu_favs.add_fav_cmd(fav_item)

        if fav_item.url not in JsonData.favs:
            self.rename_win = _keep_alive(WinRename(fav_item.name))
            self.rename_win.finished_.connect(lambda text: finished(text))
            self.rename_win.center(self.window())
            self.rename_win.show()
        else:
            self.warn_win = _keep_alive(WinWarn("Уже есть в избранном"))
            self.warn_win.center(self.window())
            self.warn_win.show()

    def show_warn(self, text: str):
        self.warn_win = _keep_alive(WinWarn(text))
        self.warn_win.center(self.window())
        self.warn_win.show()

    def rename_file(self, item: NameUrlItem):
        
        def finished(text: str):
            text = text.strip()
            if not text:
                return
            if os.sep in text or text in (".", ".."):
                self.show_warn("Имя не может содержать / и быть . или ..")
                return
            new_url = os.path.join(os.path.dirname(item.url), text)
            # samefile: смена регистра (photo -> Photo) на macOS не конфликт
            if os.path.exists(new_url) and not os.path.samefile(item.url, new_url):
                self.show_warn("Файл с таким именем уже существует")
                return
            try:
                os.rename(item.url, new_url)
            except OSError as e:
                self.show_warn(f"Не удалось переименовать: {e.strerror}")

        self.rename_win = _keep_alive(WinRename(item.name))
        self.rename_win.finished_.connect(lambda text: finished(text))
        self.rename_win.center(self.window())
        self.rename_win.show()

    def new_folder(self):

        def fin(name: str):
            name = name.strip()
            if not name:
                return
            if os.sep in name or name in (".", ".."):
                self.show_warn("Имя не может содержать / и быть . или ..")
                return
            root = os.path.join(self.main_win_item.abs_current_dir, name)
            try:
                os.mkdir(root)
            except FileExistsError:
                self.show_warn("Папка с таким именем уже существует")
            except OSError as e:
                self.show_warn(f"Не удалось создать папку: {e.strerror}")

        self.rename_win = _keep_alive(WinRename("Новая папка"))
        self.rename_win.center(self.window())
        self.rename_win.finished_.connect(lambda name: fin(name))
        self.rename_win.show()

    def detach_grid(self):
        """Убирает текущую сетку из layout и удаляет ее; запоминает место вставки."""
        self.grid_index = self.right_side_layout.indexOf(self.grid)
        self.right_side_layout.removeWidget(self.grid)
        self.grid.deleteLater()

    def search_here_cmd(self, words: list):
        # текст попадает в поле фильтров, дальше те же действия, что у кнопки «Применить»
        self.menu_filters.line_edit.setPlainText(", ".join(words))
        self.menu_filters.filter_grid.emit()
        self.menu_filters.base_signals.rearrange_grid.emit()

    def reset_search_cmd(self):

        self.bar_top.clear_search()
        self.menu_filters.clear_filters()
        
        # из сетки поиска возвращаемся на обычную сетку, там всё сбрасывается при загрузке
        if isinstance(self.grid, GridSearch):
            self.load_st_grid(self.main_win_item.abs_current_dir)
            return
        # обычная сетка: сбрасываем фильтр «искать здесь» без перезагрузки
        self.bar_top.clear_search()
        self.menu_filters.clear_filters()
        self.grid.filter()
        self.grid.rearrange()


    def load_st_grid(self, path: str):

        def prepare_grid(navigated: bool = False):
            self.bar_top.clear_search()
            self.search_item.search_list.clear()
            self.scroll_up.hide()
            self.menu_filters.clear_filters()
            self.detach_grid()
            if navigated:
                # выделение старой папки не переносим в новую (но при перезагрузке оставляем)
                self.main_win_item.urls_to_select = []

            self.setWindowTitle(os.path.basename(path) or path)
            self.menu_favs.select_fav(path)
            self.menu_tree.expand_path(path)

        def load_grid():
            if self.main_win_item.view_mode == 0:
                self.grid = GridStandart(self.main_win_item)
                classes = (TableView, Grid)
                self.disable_wids(False)

            else:
                self.grid = TableView(self.main_win_item)
                classes = (Grid, TableView)
                self.disable_wids(True)

            Utils.fill_missing_methods(*classes)
            self.setup_grid_signals()
            self.right_side_layout.insertWidget(self.grid_index, self.grid)

            QTimer.singleShot(100, self.grid.setFocus)

        def show_no_path_win():
            self.no_path_win.center(self.window())
            self.no_path_win.show()

        previous_dir = self.main_win_item.abs_current_dir
        if self.main_win_item.set_current_dir(path):
            prepare_grid(navigated=previous_dir != self.main_win_item.abs_current_dir)
            load_grid()
        else:
            self.no_path_win = _keep_alive(NoPathWin())
            QTimer.singleShot(100, show_no_path_win)

    def change_view_cmd(self, mode: int | None = None):
        """mode: 0 — плитка, 1 — список; None — переключить."""
        if mode is None:
            mode = 1 - self.main_win_item.view_mode
        if mode == self.main_win_item.view_mode:
            return
        self.main_win_item.view_mode = mode
        self.load_st_grid(self.main_win_item.abs_current_dir)

    def open_in_app(self, data: tuple[list[str], str]):
        urls, app_path = data
        for i in urls:
            Utils.open_in_app(path=i, app_path=app_path)

    def remove_urls(self, urls: list[str]):

        def finished():
            self.remove_task = FileRemover(
                main_dir=self.main_win_item.abs_current_dir,
                urls=urls
            )
            UThreadPool.start(self.remove_task)

        self.rem_win = _keep_alive(WinRemoveFiles(urls))
        self.rem_win.ok_clicked.connect(self.rem_win.deleteLater)
        self.rem_win.ok_clicked.connect(finished)
        self.rem_win.center(self.window())
        self.rem_win.show()

    def remove_fav(self, url: str):

        def finished():
            self.menu_favs.remove_fav_finalize(url)

        self.rem_win = _keep_alive(WinRemoveFiles([url, ]))
        self.rem_win.ok_clicked.connect(self.rem_win.deleteLater)
        self.rem_win.ok_clicked.connect(finished)
        self.rem_win.center(self.window())
        self.rem_win.show()


    def servers_win_open(self):
        self.servers_win = _keep_alive(WinServers())
        self.servers_win.center(self)
        self.servers_win.show()

    def scroll_up_toggle(self, value: int):
        if value == 0:
            self.scroll_up.hide()
        else:
            self.scroll_up.show()

    def on_exit(self):
        BaseProcessWorker.stop_all()
        JsonData.write_json_data()
        os._exit(0)
    
    def resizeEvent(self, a0: QResizeEvent | None) -> None:
        self.scroll_up.move(
            self.width() - WinMain.scroll_up_width_offset,
            self.height() - WinMain.scroll_up_height_offset
        )
        self.resize_timer.stop()
        self.resize_timer.start(WinMain.resize_ms)

    def closeEvent(self, a0: QCloseEvent | None) -> None:
        if len(UMainWindow.window_list) > 1:
            if self in WinMain.open_windows:
                WinMain.open_windows.remove(self)
            self.detach_grid()
            self.deleteLater()
        else:
            self.hide()
            a0.ignore()

    def keyPressEvent(self, a0: QKeyEvent | None) -> None:  
        if a0.modifiers() == Qt.KeyboardModifier.ControlModifier:

            if a0.key() == Qt.Key.Key_F:
                self.bar_top.search_wid.setFocus()
                self.bar_top.search_wid.selectAll()

            elif a0.key() == Qt.Key.Key_W:
                self.close()
        
            # elif a0.key() == Qt.Key.Key_1:
            #     self.change_view_cmd(0)

            # elif a0.key() == Qt.Key.Key_2:
            #     self.change_view_cmd(1)

            elif a0.key() == Qt.Key.Key_N:
                self.new_main_win_open(self.base_dir)
            
            elif a0.key() == Qt.Key.Key_K:
                self.servers_win_open()
        
        elif a0.key() == Qt.Key.Key_Escape:
            if self.isFullScreen():
                self.showNormal()
                self.raise_()

        return super().keyPressEvent(a0)
