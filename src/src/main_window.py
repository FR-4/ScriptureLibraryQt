#Author: FR-4 <frivera4@byu.edu>
#License: GPL-3.0
"""
Main window implementation with PySide6.
Features:
- Native Qt-based desktop system theming (light/dark, system colors, fonts, icons)
- Responsive grid reflow on resize and after window mapping
- X11 and Wayland independent kinetic touch and mouse-drag scrolling
- Persistent, always-visible scrollbars
- On-demand book/leaf downloads and cached chapter navigation
- Native palette-colored rich-text reader with the system serif font
- Thumbnail caching and D-Bus sync notifications
"""
import os
import time
import urllib.parse
from typing import Dict, List, Optional, Tuple
from PySide6.QtCore import Qt, QThread, Signal, QSize, QEvent, QTimer, QObject, QUrl
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QPushButton, QToolButton, QLabel, QLineEdit, QScrollArea, QFrame,
    QProgressBar, QStackedLayout, QListWidget, QListWidgetItem,
    QScroller, QScrollerProperties, QTextBrowser, QSizePolicy
)
from scraper import Scraper
from notifications import send_notification

def get_app_icon() -> QIcon:
    """Find the app icon from the current theme, local assets, or system paths."""
    icon = QIcon.fromTheme("scripturelibrary")
    if not icon.isNull():
        return icon
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        os.path.join(base, "assets", "scripturelibrary.svg"),
        os.path.join(base, "assets", "scripturelibrary.png"),
        "/usr/share/icons/hicolor/scalable/apps/scripturelibrary.svg",
        "/usr/share/icons/hicolor/256x256/apps/scripturelibrary.png",
        "/usr/share/pixmaps/scripturelibrary.svg",
        "/usr/share/pixmaps/scripturelibrary.png",
        "/usr/share/scripturelibrary/assets/scripturelibrary.svg",
        "/usr/share/scripturelibrary/assets/scripturelibrary.png",
    ]
    for path in candidates:
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return QIcon.fromTheme("book", QIcon.fromTheme("applications-other"))

def setup_kinetic_scrolling(scroll_widget: QWidget):
    """Enable Qt kinetic scrolling without binding behavior to X11 or Wayland."""
    viewport = scroll_widget.viewport() if hasattr(scroll_widget, "viewport") else scroll_widget
    scroller = QScroller.scroller(viewport)
    QScroller.grabGesture(viewport, QScroller.LeftMouseButtonGesture)
    props = scroller.scrollerProperties()
    props.setScrollMetric(QScrollerProperties.MousePressEventDelay, 0.12)
    props.setScrollMetric(QScrollerProperties.DragStartDistance, 0.003)
    props.setScrollMetric(QScrollerProperties.DecelerationFactor, 0.25)
    #props.setScrollMetric(QScrollerProperties.OvershootPolicy, QScrollerProperties.OvershootWhenScrollable)
    scroller.setScrollerProperties(props)

class SyncWorker(QThread):
    progress = Signal(str, int, int)
    finished_tree = Signal(dict)
    failed = Signal(str)

    def __init__(self, scraper: Scraper):
        super().__init__()
        self.scraper = scraper

    def run(self):
        try:
            tree = self.scraper.sync_tree(
                progress_callback=lambda msg, cur, total: self.progress.emit(msg, cur, total)
            )
            count = 0
            def count_nodes(node):
                nonlocal count
                count += 1
                for child in node.get("children", []):
                    count_nodes(child)
            count_nodes(tree)
            send_notification("Scripture Library Sync Complete", f"Updated library tree and thumbnails ({count} items indexed).")
            self.finished_tree.emit(tree)
        except Exception as exc:
            send_notification("Scripture Library Sync Failed", f"Synchronization error: {exc}")
            self.failed.emit(str(exc))

class ContentWorker(QThread):
    progress = Signal(str, int, int)
    completed = Signal(dict)
    failed = Signal(str)

    def __init__(self, scraper: Scraper, path: str, title: str):
        super().__init__()
        self.scraper, self.path, self.title = scraper, path, title

    def run(self):
        try:
            meta = self.scraper.scrape_book(
                self.path, self.title,
                progress_callback=lambda msg, cur, total: self.progress.emit(msg, cur, total)
            )
            if meta.get("downloaded"):
                self.completed.emit(meta)
            else:
                self.failed.emit("No readable content or chapters were found for this item.")
        except Exception as exc:
            self.failed.emit(str(exc))

class CardWidget(QFrame):
    clicked = Signal(dict)

    def __init__(self, item: dict, scraper: Scraper, parent=None):
        super().__init__(parent)
        self.item, self.scraper = item, scraper
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("ItemCard")
        self.setFixedSize(165, 215)
        self._press_pos = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.image_label = QLabel()
        self.image_label.setObjectName("CardImage")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setFixedHeight(125)
        self._load_thumbnail()
        layout.addWidget(self.image_label)
        self.title_label = QLabel(item.get("title", "Untitled"))
        self.title_label.setObjectName("CardTitle")
        self.title_label.setWordWrap(True)
        self.title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.title_label)

    def _load_thumbnail(self):
        thumb = self.scraper.resolve_thumbnail_path(self.item)
        if thumb and os.path.exists(thumb):
            pix = QPixmap(thumb)
            if not pix.isNull():
                self.image_label.setPixmap(pix.scaled(145, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                return
        icon = QIcon.fromTheme("folder" if self.item.get("children") else "book")
        self.image_label.setPixmap(icon.pixmap(56, 56))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position() if hasattr(event, "position") else event.pos()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._press_pos is not None:
            pos = event.position() if hasattr(event, "position") else event.pos()
            delta = pos - self._press_pos
            if delta.x() ** 2 + delta.y() ** 2 < 64:
                self.clicked.emit(self.item)
            self._press_pos = None
        super().mouseReleaseEvent(event)


class ReaderGestureFilter(QObject):
    """
    Event filter for touch and mouse drag gestures as well as keyboard navigation in the reader.
    - Right-to-left swipe / right arrow: navigate to next chapter/page
    - Left-to-right swipe / left arrow: navigate to previous chapter/page
    - Vertical gestures pass through unhindered for smooth kinetic scrolling
    """
    def __init__(self, on_next, on_prev, parent=None):
        super().__init__(parent)
        self.on_next = on_next
        self.on_prev = on_prev
        self._press_pos = None
        self._press_time = 0

    def eventFilter(self, watched, event):
        etype = event.type()

        # Touch events
        if etype == QEvent.TouchBegin:
            points = event.touchPoints() if hasattr(event, "touchPoints") else []
            if points:
                self._press_pos = points[0].pos()
                self._press_time = time.time()
        elif etype == QEvent.TouchEnd:
            points = event.touchPoints() if hasattr(event, "touchPoints") else []
            if points and self._press_pos is not None:
                end_pos = points[0].pos()
                dx = end_pos.x() - self._press_pos.x()
                dy = end_pos.y() - self._press_pos.y()
                dt = time.time() - self._press_time
                self._press_pos = None
                if dt < 0.9 and abs(dx) > 60 and abs(dx) > abs(dy) * 1.4:
                    if dx < 0:
                        self.on_next()
                        return True
                    else:
                        self.on_prev()
                        return True

        # Mouse press / release events (supports mouse drag swipe and touch emulation on X11/Wayland)
        elif etype == QEvent.MouseButtonPress:
            if event.button() == Qt.LeftButton:
                self._press_pos = event.position() if hasattr(event, "position") else event.pos()
                self._press_time = time.time()
        elif etype == QEvent.MouseButtonRelease:
            if event.button() == Qt.LeftButton and self._press_pos is not None:
                end_pos = event.position() if hasattr(event, "position") else event.pos()
                dx = end_pos.x() - self._press_pos.x()
                dy = end_pos.y() - self._press_pos.y()
                dt = time.time() - self._press_time
                self._press_pos = None
                if dt < 0.9 and abs(dx) > 70 and abs(dx) > abs(dy) * 1.4:
                    if dx < 0:
                        self.on_next()
                        return True
                    else:
                        self.on_prev()
                        return True

        # Keyboard Left / Right arrow keys
        elif etype == QEvent.KeyPress:
            if event.key() == Qt.Key_Right:
                self.on_next()
                return True
            elif event.key() == Qt.Key_Left:
                self.on_prev()
                return True

        return super().eventFilter(watched, event)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Scripture Library")
        self.resize(1080, 740)
        self.setMinimumSize(320, 420)
        self.setWindowIcon(get_app_icon())
        self.scraper = Scraper()
        self.history_stack: List[Dict] = []
        self.current_node: Optional[Dict] = None
        self.view_mode = "grid"
        self.current_cards: List[CardWidget] = []
        self.current_columns = 1
        self.init_ui()
        self.load_initial_data()

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(14, 10, 14, 10)
        main_layout.setSpacing(10)
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)
        self.breadcrumb_layout = QHBoxLayout()
        self.breadcrumb_layout.setSpacing(4)
        top_bar.addLayout(self.breadcrumb_layout)
        top_bar.addStretch()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter current view...")
        self.search_input.setMinimumWidth(80)
        self.search_input.setMaximumWidth(220)
        icon = QIcon.fromTheme("system-search")
        if not icon.isNull():
            self.search_input.addAction(icon, QLineEdit.LeadingPosition)
        self.search_input.textChanged.connect(self.apply_filter)
        top_bar.addWidget(self.search_input)
        self.toggle_view_btn = QPushButton("List View")
        self.toggle_view_btn.setObjectName("ViewToggleBtn")
        self.toggle_view_btn.setIcon(QIcon.fromTheme("view-list"))
        self.toggle_view_btn.clicked.connect(self.toggle_view)
        top_bar.addWidget(self.toggle_view_btn)
        self.sync_btn = QPushButton("Sync")
        self.sync_btn.setObjectName("PrimaryBtn")
        self.sync_btn.setIcon(QIcon.fromTheme("view-refresh"))
        self.sync_btn.clicked.connect(self.start_sync)
        top_bar.addWidget(self.sync_btn)
        main_layout.addLayout(top_bar)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(True)
        main_layout.addWidget(self.progress_bar)
        self.stacked_layout = QStackedLayout()

        self.grid_scroll = QScrollArea()
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.setObjectName("ContentScroll")
        self.grid_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.grid_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.grid_container = QWidget()
        self.cards_grid = QGridLayout(self.grid_container)
        self.cards_grid.setSpacing(16)
        self.cards_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.grid_scroll.setWidget(self.grid_container)
        setup_kinetic_scrolling(self.grid_scroll)
        self.stacked_layout.addWidget(self.grid_scroll)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("ContentList")
        self.list_widget.setIconSize(QSize(42, 42))
        self.list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_widget.itemClicked.connect(self.on_list_item_clicked)
        setup_kinetic_scrolling(self.list_widget)
        self.stacked_layout.addWidget(self.list_widget)

        self.leaf_scroll = QScrollArea()
        self.leaf_scroll.setWidgetResizable(True)
        self.leaf_scroll.setObjectName("LeafScroll")
        self.leaf_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.leaf_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.leaf_container = QWidget()
        self.leaf_layout = QVBoxLayout(self.leaf_container)
        self.leaf_layout.setAlignment(Qt.AlignCenter)
        self.leaf_scroll.setWidget(self.leaf_container)
        setup_kinetic_scrolling(self.leaf_scroll)
        self.stacked_layout.addWidget(self.leaf_scroll)

        self.reader_page = QWidget()
        reader_layout = QVBoxLayout(self.reader_page)
        reader_layout.setContentsMargins(6, 6, 6, 6)
        reader_layout.setSpacing(6)

        toolbar = QHBoxLayout()
        self.reader_back_btn = QPushButton("Back")
        self.reader_back_btn.setIcon(QIcon.fromTheme("go-previous"))
        self.reader_back_btn.clicked.connect(self.return_from_reader)
        toolbar.addWidget(self.reader_back_btn)

        self.reader_title_lbl = QLabel()
        self.reader_title_lbl.setStyleSheet("font-weight: bold; font-size: 15px;")
        self.reader_title_lbl.setAlignment(Qt.AlignCenter)
        toolbar.addWidget(self.reader_title_lbl, 1)

        reader_layout.addLayout(toolbar)

        # Side navigation arrows with centered reader
        reader_row = QHBoxLayout()
        reader_row.setContentsMargins(0, 0, 0, 0)
        reader_row.setSpacing(6)

        self.reader_prev_btn = QToolButton()
        self.reader_prev_btn.setObjectName("ReaderNavBtn")
        self.reader_prev_btn.setIcon(QIcon.fromTheme("go-previous", QIcon.fromTheme("arrow-left")))
        self.reader_prev_btn.setToolTip("Previous Chapter / Page (Left Arrow or Swipe Right)")
        self.reader_prev_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.reader_prev_btn.setCursor(Qt.PointingHandCursor)
        self.reader_prev_btn.clicked.connect(self.go_to_previous_chapter)

        self.reader = QTextBrowser()
        self.reader.setOpenExternalLinks(False)
        self.reader.setOpenLinks(False)
        self.reader.setFrameShape(QFrame.NoFrame)
        self.reader.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.reader.anchorClicked.connect(self.on_reader_link_clicked)
        setup_kinetic_scrolling(self.reader)

        self.reader_next_btn = QToolButton()
        self.reader_next_btn.setObjectName("ReaderNavBtn")
        self.reader_next_btn.setIcon(QIcon.fromTheme("go-next", QIcon.fromTheme("arrow-right")))
        self.reader_next_btn.setToolTip("Next Chapter / Page (Right Arrow or Swipe Left)")
        self.reader_next_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.reader_next_btn.setCursor(Qt.PointingHandCursor)
        self.reader_next_btn.clicked.connect(self.go_to_next_chapter)

        reader_row.addWidget(self.reader_prev_btn)
        reader_row.addWidget(self.reader, 1)
        reader_row.addWidget(self.reader_next_btn)
        reader_layout.addLayout(reader_row, 1)

        # Setup gesture and swipe filter
        self.gesture_filter = ReaderGestureFilter(self.go_to_next_chapter, self.go_to_previous_chapter, self)
        self.reader.installEventFilter(self.gesture_filter)
        self.reader.viewport().installEventFilter(self.gesture_filter)

        self.stacked_layout.addWidget(self.reader_page)
        main_layout.addLayout(self.stacked_layout)

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange):
            self.update()
        super().changeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if self.view_mode == "grid" and self.stacked_layout.currentIndex() == 0:
            QTimer.singleShot(0, self.reflow_grid_cards)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.view_mode == "grid" and self.stacked_layout.currentIndex() == 0:
            self.reflow_grid_cards()

    def reflow_grid_cards(self):
        if not self.current_cards:
            return
        viewport_width = self.grid_scroll.viewport().width()
        window_width = self.centralWidget().width() if self.centralWidget() else self.width()
        expected = max(181, window_width - 50)
        available = expected if viewport_width < 200 or viewport_width < expected * 0.6 else viewport_width
        columns = max(1, available // 181)
        self.cards_grid.setAlignment(Qt.AlignHCenter | Qt.AlignTop if columns == 1 else Qt.AlignTop | Qt.AlignLeft)
        for index, card in enumerate(self.current_cards):
            self.cards_grid.addWidget(card, index // columns, index % columns)
        self.current_columns = columns

    def load_initial_data(self):
        cached = self.scraper.load_cache()
        if cached:
            self.current_node = cached
            self.history_stack = [cached]
            self.render_current_view()
        else:
            self.render_empty_state("No local library tree found. Click 'Sync' above to sync.")

    def render_empty_state(self, message: str):
        self.clear_views()
        label = QLabel(message)
        label.setAlignment(Qt.AlignCenter)
        self.cards_grid.addWidget(label, 0, 0)
        self.stacked_layout.setCurrentIndex(0)

    def render_current_view(self):
        if not self.current_node:
            return
        self.update_breadcrumbs()
        self.clear_views()
        children = self.current_node.get("children", [])
        term = self.search_input.text().strip().lower()
        if term:
            children = [child for child in children if term in child.get("title", "").lower()]
        if not children:
            self.render_empty_state("No items found in this section.")
            return
        self.current_cards = []
        for child in children:
            card = CardWidget(child, self.scraper)
            card.clicked.connect(self.on_node_selected)
            self.current_cards.append(card)
        self.reflow_grid_cards()
        for child in children:
            thumb = self.scraper.resolve_thumbnail_path(child)
            if thumb and os.path.exists(thumb):
                pix = QPixmap(thumb)
                item_icon = QIcon(pix.scaled(42, 42, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                item_icon = QIcon.fromTheme("folder" if child.get("children") else "book")
            row = QListWidgetItem(item_icon, child.get("title", "Untitled"))
            row.setData(Qt.UserRole, child)
            self.list_widget.addItem(row)
        self.stacked_layout.setCurrentIndex(1 if self.view_mode == "list" else 0)

    def clear_views(self):
        while self.cards_grid.count():
            entry = self.cards_grid.takeAt(0)
            widget = entry.widget()
            if widget:
                widget.deleteLater()
        self.current_cards = []
        self.list_widget.clear()

    def update_breadcrumbs(self):
        while self.breadcrumb_layout.count():
            entry = self.breadcrumb_layout.takeAt(0)
            widget = entry.widget()
            if widget:
                widget.deleteLater()
        for index, node in enumerate(self.history_stack):
            button = QPushButton(node.get("title", "Root"))
            button.setObjectName("BreadcrumbBtn")
            if index == 0:
                home = QIcon.fromTheme("go-home")
                if not home.isNull():
                    button.setIcon(home)
            button.clicked.connect(lambda _, i=index: self.navigate_to_history(i))
            self.breadcrumb_layout.addWidget(button)
            if index < len(self.history_stack) - 1:
                sep = QLabel("›")
                sep.setObjectName("BreadcrumbSep")
                self.breadcrumb_layout.addWidget(sep)

    def navigate_to_history(self, index: int):
        self.history_stack = self.history_stack[:index + 1]
        self.current_node = self.history_stack[-1]
        self.search_input.clear()
        if self.current_node.get("children"):
            self.render_current_view()
        elif self.current_node.get("content_file"):
            self._attach_content_root(self.current_node, self._content_root_for_history(index))
            self.open_reader(self.current_node)
        else:
            self.show_leaf_info(self.current_node)

    def _content_root_for_history(self, index: int) -> str:
        for node in reversed(self.history_stack[:index + 1]):
            if node.get("_content_root"):
                return node["_content_root"]
            if node.get("downloaded") and node.get("path"):
                return node["path"]
        return self.current_node.get("path", "") if self.current_node else ""

    def on_node_selected(self, item: dict):
        self.history_stack.append(item)
        self.current_node = item
        self.search_input.clear()
        if item.get("content_file") and item.get("_content_root"):
            self.open_reader(item)
            return
        if item.get("children"):
            self.render_current_view()
            return
        if self.scraper.is_book_downloaded(item.get("path", "")):
            meta = self.scraper.load_book_meta(item.get("path", ""))
            if meta:
                merged = dict(item)
                merged.update(meta)
                self._attach_content_root(merged, item.get("path", ""))
                self.history_stack[-1] = merged
                self.current_node = merged
                if merged.get("is_single_page") and merged.get("content_file"):
                    self.open_reader(merged)
                elif merged.get("children"):
                    self.render_current_view()
                else:
                    self.show_leaf_info(merged)
            else:
                self.update_breadcrumbs()
                self.show_leaf_info(item)
        else:
            self.update_breadcrumbs()
            self.show_leaf_info(item)

    def on_list_item_clicked(self, row: QListWidgetItem):
        item = row.data(Qt.UserRole)
        if item:
            self.on_node_selected(item)

    def show_leaf_info(self, item: dict):
        while self.leaf_layout.count():
            entry = self.leaf_layout.takeAt(0)
            widget = entry.widget()
            if widget:
                widget.deleteLater()
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setAlignment(Qt.AlignCenter)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)
        title = QLabel(item.get("title", "Book/Item"))
        title.setStyleSheet("font-size: 22px; font-weight: bold;")
        title.setAlignment(Qt.AlignCenter)
        title.setWordWrap(True)
        layout.addWidget(title)
        notice = QLabel("This content is not downloaded. Download content?")
        notice.setAlignment(Qt.AlignCenter)
        notice.setWordWrap(True)
        layout.addWidget(notice)
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setIcon(QIcon.fromTheme("dialog-cancel"))
        cancel.clicked.connect(self.cancel_download_prompt)
        yes = QPushButton("Yes")
        yes.setObjectName("PrimaryBtn")
        yes.setIcon(QIcon.fromTheme("download"))
        yes.clicked.connect(lambda: self.start_content_download(item))
        row.addWidget(cancel)
        row.addWidget(yes)
        row.addStretch()
        layout.addLayout(row)
        self.leaf_layout.addWidget(box)
        self.stacked_layout.setCurrentIndex(2)
        self.update_breadcrumbs()

    def cancel_download_prompt(self):
        if hasattr(self, "pending_target") and self.pending_target:
            self.pending_target = None
            if hasattr(self, "previous_reader_state") and self.previous_reader_state:
                prev_state = self.previous_reader_state
                self.previous_reader_state = None
                self.history_stack = prev_state["history"]
                self.current_node = self.history_stack[-1] if self.history_stack else None
                self.update_breadcrumbs()
                self.open_reader(prev_state["item"])
                return
        if len(self.history_stack) > 1:
            self.history_stack.pop()
        self.current_node = self.history_stack[-1] if self.history_stack else None
        self.render_current_view()

    def start_content_download(self, item: dict):
        self.sync_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat(f"Preparing {item.get('title', 'content')}...")
        self.content_worker = ContentWorker(self.scraper, item.get("path", ""), item.get("title", "Content"))
        self.content_worker.progress.connect(self.on_sync_progress)
        self.content_worker.completed.connect(lambda meta: self.on_content_downloaded(item, meta))
        self.content_worker.failed.connect(self.on_content_download_failed)
        self.content_worker.start()

    def _attach_content_root(self, node: dict, root_path: str):
        if node.get("content_file"):
            node["_content_root"] = root_path
        for child in node.get("children", []):
            self._attach_content_root(child, root_path)

    def on_content_downloaded(self, original_item: dict, meta: dict):
        self.progress_bar.setVisible(False)
        self.sync_btn.setEnabled(True)
        self._attach_content_root(meta, original_item.get("path", ""))
        merged = dict(original_item)
        merged.update(meta)
        self.history_stack[-1] = merged
        self.current_node = merged
        self.update_breadcrumbs()

        if hasattr(self, "pending_target") and self.pending_target:
            pt = self.pending_target
            self.pending_target = None
            target_p = pt.get("target_path", "").split("?")[0].strip("/")
            target_a = pt.get("target_anchor", "")
            all_pages = self.scraper.get_reading_pages(merged)
            matched_page = None
            for p in all_pages:
                if p.get("path", "").split("?")[0].strip("/") == target_p:
                    matched_page = p
                    break
            if matched_page:
                self.open_reader(matched_page, anchor_id=target_a)
                return
            elif all_pages:
                self.open_reader(all_pages[0], anchor_id=target_a)
                return

        if merged.get("is_single_page") and merged.get("content_file"):
            merged["_content_root"] = merged.get("path", "")
            self.open_reader(merged)
        elif merged.get("children"):
            self.render_current_view()
        else:
            self.show_leaf_info(merged)

    def on_content_download_failed(self, message: str):
        self.progress_bar.setVisible(False)
        self.sync_btn.setEnabled(True)
        while self.leaf_layout.count():
            entry = self.leaf_layout.takeAt(0)
            widget = entry.widget()
            if widget:
                widget.deleteLater()
        label = QLabel(f"Could not download this content.\\n{message}")
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignCenter)
        retry = QPushButton("Try again")
        retry.clicked.connect(lambda: self.start_content_download(self.current_node or {}))
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.cancel_download_prompt)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(retry)
        row.addWidget(cancel)
        row.addStretch()
        self.leaf_layout.addWidget(label)
        self.leaf_layout.addLayout(row)
        self.stacked_layout.setCurrentIndex(2)

    def open_reader(self, item: dict, anchor_id: str = ""):
        root_path = item.get("_content_root") or self._content_root_for_history(len(self.history_stack) - 1)
        html = self.scraper.load_content_html(root_path, item.get("content_file", ""))
        if not html:
            self.show_leaf_info(item)
            return

        # Load reading sequence for current book/volume
        meta = self.scraper.load_book_meta(root_path) if root_path else None
        if meta:
            self.current_book_pages = self.scraper.get_reading_pages(meta)
            for p in self.current_book_pages:
                if not p.get("_content_root"):
                    p["_content_root"] = root_path
        else:
            self.current_book_pages = [item]

        # Locate current item in pages
        target_file = item.get("content_file", "")
        target_path = item.get("path", "").split("?")[0].strip("/")
        idx = -1
        for i, page in enumerate(self.current_book_pages):
            p_file = page.get("content_file", "")
            p_path = page.get("path", "").split("?")[0].strip("/")
            if (target_file and p_file == target_file) or (target_path and p_path == target_path):
                idx = i
                break
        if idx == -1:
            self.current_book_pages.append(item)
            idx = len(self.current_book_pages) - 1

        self.current_page_index = idx
        self.current_reader_item = self.current_book_pages[idx]

        # Enable or dim side navigation arrows at boundaries
        has_prev = self.current_page_index > 0
        has_next = self.current_page_index < len(self.current_book_pages) - 1
        self.reader_prev_btn.setEnabled(has_prev)
        self.reader_next_btn.setEnabled(has_next)

        # Set title
        self.reader_title_lbl.setText(self.current_reader_item.get("title", ""))

        self.reader.document().setDefaultStyleSheet(
            "body { font-family: serif; font-size: 1.05em; line-height: 1.6; } "
            ".content-header { margin-bottom: 1.8em; } "
            ".book-title { font-size: 1.75em; font-weight: bold; margin-bottom: 0.3em; } "
            ".subtitle { font-size: 1.1em; font-weight: normal; margin-bottom: 0.4em; } "
            ".intro { font-size: 0.95em; line-height: 1.5; margin-bottom: 0.8em; } "
            ".title-number { font-size: 1.35em; font-weight: bold; margin-top: 0.8em; margin-bottom: 0.3em; } "
            ".study-summary { font-size: 0.95em; line-height: 1.5; margin-bottom: 1.4em; } "
            ".header-meta { font-size: 0.95em; margin-bottom: 0.5em; } "
            ".content-body p { margin-bottom: 0.7em; line-height: 1.6; } "
            ".verse { margin-bottom: 0.6em; line-height: 1.6; } "
            ".verse-number { font-weight: bold; margin-right: 0.25em; } "
            "sup.marker { font-size: 0.75em; vertical-align: super; } "
            "a { color: palette(link); text-decoration: none; } "
            "a:hover { text-decoration: underline; } "
            "a.study-note-ref { text-decoration: none; font-weight: normal; } "
            "a.study-note-ref sup.marker { color: palette(link); font-weight: bold; } "
            "span.footnote-marker { font-weight: bold; margin-right: 0.3em; } "
            ".content-footnotes { font-size: 0.82em; margin-top: 2em; border-top: 1px solid #888888; padding-top: 1em; }"
        )
        self.reader.setHtml(html)
        self.stacked_layout.setCurrentIndex(3)

        if anchor_id:
            self._scroll_to_target_anchor(anchor_id)
        else:
            self.reader.verticalScrollBar().setValue(0)

    def return_from_reader(self):
        if len(self.history_stack) > 1:
            self.history_stack.pop()
        self.current_node = self.history_stack[-1] if self.history_stack else None
        if self.current_node and self.current_node.get("children"):
            self.render_current_view()
        else:
            self.show_leaf_info(self.current_node or {})

    def go_to_previous_chapter(self):
        if hasattr(self, "current_page_index") and self.current_page_index > 0:
            prev_item = self.current_book_pages[self.current_page_index - 1]
            self.open_reader(prev_item)

    def go_to_next_chapter(self):
        if hasattr(self, "current_page_index") and self.current_page_index < len(self.current_book_pages) - 1:
            next_item = self.current_book_pages[self.current_page_index + 1]
            self.open_reader(next_item)

    def _scroll_to_target_anchor(self, anchor_id: str):
        if not anchor_id:
            return
        clean_id = anchor_id.lstrip("#")

        def do_scroll():
            self.reader.scrollToAnchor(clean_id)
            if "-" in clean_id:
                first_part = clean_id.split("-")[0]
                self.reader.scrollToAnchor(first_part)

        do_scroll()
        QTimer.singleShot(40, do_scroll)
        QTimer.singleShot(120, do_scroll)

    def on_reader_link_clicked(self, url):
        url_str = url.toString() if hasattr(url, "toString") else str(url)
        if not url_str:
            return

        parsed = urllib.parse.urlparse(url_str)
        path = parsed.path
        fragment = parsed.fragment
        query_params = urllib.parse.parse_qs(parsed.query)
        target_anchor = fragment or (query_params.get("id", [""])[0])

        current_path = ""
        if hasattr(self, "current_reader_item") and self.current_reader_item:
            current_path = self.current_reader_item.get("path", "").split("?")[0].strip("/")

        clean_target_path = path.split("?")[0].strip("/")

        # Intra-page anchor (e.g. #note2_a or same page URL with anchor)
        if not clean_target_path or clean_target_path == current_path:
            if target_anchor:
                self._scroll_to_target_anchor(target_anchor)
            return

        # Target is on another chapter or page
        self.navigate_to_reference(path, target_anchor)

    def navigate_to_reference(self, target_path: str, target_anchor: str = ""):
        # Save current reader state so Cancel can return here
        if hasattr(self, "current_reader_item") and self.current_reader_item:
            self.previous_reader_state = {
                "item": self.current_reader_item,
                "history": list(self.history_stack)
            }

        clean_target = target_path.split("?")[0].strip("/")

        # 1. Check if the target is in the currently active book pages list
        if hasattr(self, "current_book_pages") and self.current_book_pages:
            for page in self.current_book_pages:
                if page.get("path", "").split("?")[0].strip("/") == clean_target:
                    self.open_reader(page, anchor_id=target_anchor)
                    return

        # 2. Check if the target is in any other downloaded book
        found = self.scraper.find_downloaded_chapter(target_path)
        if found:
            book_meta, chapter_item = found
            chapter_item["_content_root"] = book_meta.get("path", "")
            self._attach_content_root(book_meta, book_meta.get("path", ""))
            self.history_stack.append(chapter_item)
            self.current_node = chapter_item
            self.update_breadcrumbs()
            self.open_reader(chapter_item, anchor_id=target_anchor)
            return

        # 3. Not downloaded yet: find the corresponding book node in the library tree
        tree_result = self.scraper.find_book_node_for_path(target_path, self.tree_data)
        if tree_result:
            leaf_node, ancestry = tree_result
            self.pending_target = {
                "target_path": target_path,
                "target_anchor": target_anchor
            }
            if ancestry:
                self.history_stack = ancestry
            else:
                self.history_stack.append(leaf_node)
            self.current_node = leaf_node
            self.update_breadcrumbs()
            self.show_leaf_info(leaf_node)
        else:
            # Fallback: construct a leaf item from target_path
            clean_slug = self.scraper.get_book_slug(target_path)
            title = clean_slug.replace("_", " ").title()
            synthetic_leaf = {
                "title": title,
                "path": target_path + "?lang=eng" if "?" not in target_path else target_path,
                "children": []
            }
            self.pending_target = {
                "target_path": target_path,
                "target_anchor": target_anchor
            }
            self.history_stack.append(synthetic_leaf)
            self.current_node = synthetic_leaf
            self.update_breadcrumbs()
            self.show_leaf_info(synthetic_leaf)

    def toggle_view(self):
        if self.view_mode == "grid":
            self.view_mode = "list"
            self.toggle_view_btn.setText("Grid View")
            self.toggle_view_btn.setIcon(QIcon.fromTheme("view-grid", QIcon.fromTheme("view-list")))
            if self.stacked_layout.currentIndex() in (0, 1):
                self.stacked_layout.setCurrentIndex(1)
        else:
            self.view_mode = "grid"
            self.toggle_view_btn.setText("List View")
            self.toggle_view_btn.setIcon(QIcon.fromTheme("view-list"))
            if self.stacked_layout.currentIndex() in (0, 1):
                self.stacked_layout.setCurrentIndex(0)
                self.reflow_grid_cards()

    def apply_filter(self, text: str):
        self.render_current_view()

    def start_sync(self):
        self.sync_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Initializing synchronization...")
        self.worker = SyncWorker(self.scraper)
        self.worker.progress.connect(self.on_sync_progress)
        self.worker.finished_tree.connect(self.on_sync_finished)
        self.worker.failed.connect(self.on_sync_failed)
        self.worker.start()

    def on_sync_progress(self, message: str, current: int, total: int):
        if total > 0:
            pct = int(current / total * 100)
            self.progress_bar.setValue(pct)
            self.progress_bar.setFormat(f"{message} ({pct}%)")
        else:
            self.progress_bar.setFormat(message)

    def on_sync_finished(self, tree: dict):
        self.sync_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.current_node = tree
        self.history_stack = [tree]
        self.render_current_view()

    def on_sync_failed(self, error_msg: str):
        self.sync_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.render_empty_state(f"Sync error occurred: {error_msg}")
