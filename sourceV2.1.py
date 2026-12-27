from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QUrl, QUrlQuery
from PyQt6.QtGui import QAction, QKeySequence, QShortcut
from PyQt6.QtWebEngineCore import (
    QWebEngineDownloadRequest,
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QStatusBar,
    QStyle,
    QTabWidget,
    QToolBar,
)

APP_NAME = "Ziac Force"
APP_ID = "ZiacForce"
HOME_URL = "https://www.google.com"

PROFILE_DIR = Path.home() / ".my_pyqt_browser"
CACHE_DIR = PROFILE_DIR / "cache"

MAX_TAB_TITLE_LENGTH = 25

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger(APP_NAME)


class CustomWebEnginePage(QWebEnginePage):
    def __init__(
        self,
        profile: QWebEngineProfile,
        parent=None,
    ) -> None:
        super().__init__(profile, parent)

        settings = self.settings()

        for attribute in (
            QWebEngineSettings.WebAttribute.JavascriptEnabled,
            QWebEngineSettings.WebAttribute.LocalStorageEnabled,
            QWebEngineSettings.WebAttribute.FullScreenSupportEnabled,
            QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled,
        ):
            settings.setAttribute(attribute, True)


class CustomWebEngineView(QWebEngineView):
    def __init__(
        self,
        main_window: CleanBrowser,
        profile: QWebEngineProfile,
    ) -> None:
        super().__init__()

        self.main_window = main_window
        self.is_loading = False
        self.load_progress_value = 0

        self.setPage(CustomWebEnginePage(profile, self))

        self.page().fullScreenRequested.connect(
            main_window.handle_fullscreen_request
        )

    def createWindow(
        self,
        _window_type: QWebEnginePage.WebWindowType,
    ) -> QWebEngineView:
        logger.info("Website requested a new window.")
        return self.main_window.add_new_tab()


class CleanBrowser(QMainWindow):
    def __init__(self) -> None:
        super().__init__()

        self.setWindowTitle(APP_NAME)
        self.resize(1280, 820)
        self.setMinimumSize(800, 500)

        self._was_maximized = False
        self._saved_geometry = None
        self.shortcuts: list[QShortcut] = []

        self.setup_profile()
        self.setup_interface()
        self.setup_shortcuts()
        self.new_tab()

    def setup_profile(self) -> None:
        try:
            PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            CACHE_DIR.mkdir(parents=True, exist_ok=True)

            self.profile = QWebEngineProfile("DefaultProfile", self)
            self.profile.setPersistentStoragePath(str(PROFILE_DIR))
            self.profile.setCachePath(str(CACHE_DIR))
            self.profile.setHttpCacheType(
                QWebEngineProfile.HttpCacheType.DiskHttpCache
            )
            self.profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies
            )
            self.profile.downloadRequested.connect(self.handle_download)

        except OSError as error:
            logger.exception("Profile initialization failed.")
            raise RuntimeError(
                f"Cannot initialize browser profile: {error}"
            ) from error

    def setup_interface(self) -> None:
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)

        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.current_tab_changed)
        self.tabs.tabBarDoubleClicked.connect(self.tab_double_clicked)

        self.setCentralWidget(self.tabs)

        self.navbar = QToolBar("Navigation")
        self.navbar.setMovable(False)
        self.addToolBar(self.navbar)

        style = self.style()

        actions = (
            (
                QStyle.StandardPixmap.SP_ArrowBack,
                "Back",
                self.go_back,
            ),
            (
                QStyle.StandardPixmap.SP_ArrowForward,
                "Forward",
                self.go_forward,
            ),
            (
                QStyle.StandardPixmap.SP_BrowserReload,
                "Reload",
                self.reload_or_stop,
            ),
            (
                QStyle.StandardPixmap.SP_DirHomeIcon,
                "Home",
                self.go_home,
            ),
        )

        self.back_action = None
        self.forward_action = None
        self.reload_action = None
        self.home_action = None

        for icon, text, callback in actions:
            action = QAction(style.standardIcon(icon), text, self)
            action.setToolTip(text)
            action.triggered.connect(callback)
            self.navbar.addAction(action)

            if text == "Back":
                self.back_action = action
            elif text == "Forward":
                self.forward_action = action
            elif text == "Reload":
                self.reload_action = action
            else:
                self.home_action = action

        self.navbar.addSeparator()

        self.url_bar = QLineEdit()
        self.url_bar.setPlaceholderText(
            "Search Google or enter a website address..."
        )
        self.url_bar.setClearButtonEnabled(True)
        self.url_bar.returnPressed.connect(self.navigate_to_url)
        self.navbar.addWidget(self.url_bar)

        self.new_tab_action = QAction("+", self)
        self.new_tab_action.setToolTip("New tab (Ctrl + T)")
        self.new_tab_action.triggered.connect(self.new_tab)
        self.navbar.addAction(self.new_tab_action)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(180)
        self.progress_bar.setFixedHeight(14)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()

        self.status_bar.addPermanentWidget(self.progress_bar)

    def setup_shortcuts(self) -> None:
        shortcuts = (
            ("Ctrl+T", self.new_tab),
            ("Ctrl+W", self.close_current_tab),
            ("Ctrl+L", self.focus_url_bar),
            ("Ctrl+R", self.reload_or_stop),
            ("F5", self.reload_or_stop),
            ("Alt+Left", self.go_back),
            ("Alt+Right", self.go_forward),
            ("Alt+Home", self.go_home),
            ("Ctrl+Tab", self.next_tab),
            ("Ctrl+PageDown", self.next_tab),
            ("Ctrl+Shift+Tab", self.previous_tab),
            ("Ctrl+PageUp", self.previous_tab),
            ("Esc", self.exit_fullscreen),
        )

        for key, callback in shortcuts:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)

        for index in range(8):
            shortcut = QShortcut(
                QKeySequence(f"Ctrl+{index + 1}"),
                self,
            )
            shortcut.activated.connect(
                lambda i=index: self.switch_to_tab(i)
            )
            self.shortcuts.append(shortcut)

        last_tab_shortcut = QShortcut(QKeySequence("Ctrl+9"), self)
        last_tab_shortcut.activated.connect(self.switch_to_last_tab)
        self.shortcuts.append(last_tab_shortcut)

    def current_browser(self) -> Optional[CustomWebEngineView]:
        browser = self.tabs.currentWidget()
        return browser if isinstance(browser, CustomWebEngineView) else None

    def new_tab(self) -> None:
        self.add_new_tab(
            QUrl(HOME_URL),
            "Google",
            focus_url=True,
        )

    def add_new_tab(
        self,
        url: Optional[QUrl] = None,
        title: str = "New Tab",
        focus_url: bool = False,
    ) -> CustomWebEngineView:
        browser = CustomWebEngineView(self, self.profile)

        index = self.tabs.addTab(browser, title)
        self.tabs.setCurrentIndex(index)

        browser.urlChanged.connect(
            lambda q, b=browser: self.update_url_bar(q, b)
        )
        browser.urlChanged.connect(
            lambda _q, b=browser: self.update_navigation_actions(b)
        )
        browser.titleChanged.connect(
            lambda t, b=browser: self.update_tab_title(t, b)
        )
        browser.loadStarted.connect(
            lambda b=browser: self.load_started(b)
        )
        browser.loadProgress.connect(
            lambda p, b=browser: self.load_progress(p, b)
        )
        browser.loadFinished.connect(
            lambda ok, b=browser: self.load_finished(ok, b)
        )
        browser.page().linkHovered.connect(
            self.status_bar.showMessage
        )

        if focus_url:
            self.focus_url_bar()

        if url is not None and not url.isEmpty() and url.isValid():
            browser.setUrl(url)

        self.update_navigation_actions(browser)

        return browser

    def close_current_tab(self) -> None:
        self.close_tab(self.tabs.currentIndex())

    def close_tab(self, index: int) -> None:
        if index < 0:
            return

        if self.tabs.count() == 1:
            browser = self.current_browser()
            if browser:
                browser.setUrl(QUrl(HOME_URL))
            return

        widget = self.tabs.widget(index)
        self.tabs.removeTab(index)

        if isinstance(widget, CustomWebEngineView):
            page = widget.page()
            if page is not None:
                page.deleteLater()
            widget.deleteLater()
        elif widget is not None:
            widget.deleteLater()

        self.update_navigation_actions()

    def next_tab(self) -> None:
        count = self.tabs.count()

        if count > 1:
            self.tabs.setCurrentIndex(
                (self.tabs.currentIndex() + 1) % count
            )

    def previous_tab(self) -> None:
        count = self.tabs.count()

        if count > 1:
            self.tabs.setCurrentIndex(
                (self.tabs.currentIndex() - 1) % count
            )

    def switch_to_tab(self, index: int) -> None:
        if 0 <= index < self.tabs.count():
            self.tabs.setCurrentIndex(index)

    def switch_to_last_tab(self) -> None:
        if self.tabs.count() > 0:
            self.tabs.setCurrentIndex(self.tabs.count() - 1)

    def tab_double_clicked(self, index: int) -> None:
        if index == -1:
            self.new_tab()

    def set_reload_button(self, loading: bool) -> None:
        if loading:
            icon = QStyle.StandardPixmap.SP_BrowserStop
            text = "Stop"
            tooltip = "Stop loading page"
        else:
            icon = QStyle.StandardPixmap.SP_BrowserReload
            text = "Reload"
            tooltip = "Reload page"

        self.reload_action.setIcon(self.style().standardIcon(icon))
        self.reload_action.setText(text)
        self.reload_action.setToolTip(tooltip)

    def update_navigation_actions(
        self,
        browser: Optional[CustomWebEngineView] = None,
    ) -> None:
        browser = browser or self.current_browser()

        if browser is None:
            self.back_action.setEnabled(False)
            self.forward_action.setEnabled(False)
            return

        history = browser.history()
        self.back_action.setEnabled(history.canGoBack())
        self.forward_action.setEnabled(history.canGoForward())

    def load_started(self, browser: CustomWebEngineView) -> None:
        browser.is_loading = True
        browser.load_progress_value = 0

        if browser == self.current_browser():
            self.progress_bar.setValue(0)
            self.progress_bar.show()
            self.set_reload_button(True)

        self.update_navigation_actions(browser)

    def load_progress(
        self,
        progress: int,
        browser: CustomWebEngineView,
    ) -> None:
        browser.load_progress_value = max(0, min(100, progress))

        if browser == self.current_browser():
            self.progress_bar.setValue(browser.load_progress_value)

    def load_finished(
        self,
        success: bool,
        browser: CustomWebEngineView,
    ) -> None:
        browser.is_loading = False
        browser.load_progress_value = 100

        if not success:
            logger.warning(
                "Page loading failed: %s",
                browser.url().toString(),
            )

        self.update_navigation_actions(browser)

        if browser != self.current_browser():
            return

        self.progress_bar.setValue(100)
        self.progress_bar.hide()
        self.set_reload_button(False)

        self.status_bar.showMessage(
            "Page loaded successfully."
            if success else "Unable to load this page.",
            3000 if success else 5000,
        )

    def reload_or_stop(self) -> None:
        browser = self.current_browser()

        if browser is None:
            return

        if browser.is_loading:
            browser.stop()
        else:
            browser.reload()

    def go_back(self) -> None:
        browser = self.current_browser()

        if browser and browser.history().canGoBack():
            browser.back()

    def go_forward(self) -> None:
        browser = self.current_browser()

        if browser and browser.history().canGoForward():
            browser.forward()

    def go_home(self) -> None:
        browser = self.current_browser()

        if browser:
            browser.setUrl(QUrl(HOME_URL))

    def focus_url_bar(self) -> None:
        self.url_bar.setFocus()
        self.url_bar.selectAll()

    def navigate_to_url(self) -> None:
        text = self.url_bar.text().strip()
        browser = self.current_browser()

        if not text or browser is None:
            return

        lowered_text = text.lower()
        is_localhost = (
            lowered_text == "localhost"
            or lowered_text.startswith("localhost:")
            or lowered_text.startswith("localhost/")
        )
        has_explicit_scheme = "://" in text
        has_trailing_slash = text.endswith("/")

        is_single_keyword = (
            not any(character.isspace() for character in text)
            and "." not in text
            and not is_localhost
            and not has_explicit_scheme
            and not has_trailing_slash
        )

        if any(character.isspace() for character in text) or is_single_keyword:
            url = QUrl("https://www.google.com/search")
            query = QUrlQuery()
            query.addQueryItem("q", text)
            url.setQuery(query)
        else:
            url = QUrl.fromUserInput(text)

        if not url.isValid() or not url.host():
            self.status_bar.showMessage(
                "Invalid website address.",
                5000,
            )
            return

        if url.scheme().lower() not in ("http", "https"):
            self.status_bar.showMessage(
                "Only HTTP and HTTPS addresses are supported.",
                5000,
            )
            return

        browser.setUrl(url)

    def update_url_bar(
        self,
        url: QUrl,
        browser: CustomWebEngineView,
    ) -> None:
        if browser != self.current_browser():
            return

        self.url_bar.setText(url.toString())
        self.url_bar.setCursorPosition(0)

    def update_tab_title(
        self,
        title: str,
        browser: CustomWebEngineView,
    ) -> None:
        index = self.tabs.indexOf(browser)

        if index < 0:
            return

        title = title.strip() or "Loading..."

        display_title = (
            title[:MAX_TAB_TITLE_LENGTH] + "..."
            if len(title) > MAX_TAB_TITLE_LENGTH
            else title
        )

        self.tabs.setTabText(index, display_title)
        self.tabs.setTabToolTip(index, title)

    def current_tab_changed(self, _index: int) -> None:
        browser = self.current_browser()

        if browser is None:
            self.progress_bar.hide()
            self.set_reload_button(False)
            self.update_navigation_actions()
            return

        self.update_url_bar(browser.url(), browser)
        self.update_navigation_actions(browser)

        if browser.is_loading:
            self.progress_bar.setValue(browser.load_progress_value)
            self.progress_bar.show()
            self.set_reload_button(True)
        else:
            self.progress_bar.hide()
            self.set_reload_button(False)

    def handle_fullscreen_request(self, request) -> None:
        try:
            if request.toggleOn():
                self._saved_geometry = self.saveGeometry()
                self._was_maximized = self.isMaximized()
                self.showFullScreen()
            else:
                if self._saved_geometry is not None:
                    self.restoreGeometry(self._saved_geometry)

                if self._was_maximized:
                    self.showMaximized()
                else:
                    self.showNormal()

                self._saved_geometry = None

            request.accept()

        except RuntimeError:
            logger.exception("Fullscreen request failed.")

            try:
                request.reject()
            except RuntimeError:
                logger.exception("Unable to reject fullscreen request.")

    def exit_fullscreen(self) -> None:
        if not self.isFullScreen():
            return

        browser = self.current_browser()
        if browser is not None:
            browser.triggerPageAction(
                QWebEnginePage.WebAction.ExitFullScreen
            )

        if self._saved_geometry is not None:
            self.restoreGeometry(self._saved_geometry)

        if self._was_maximized:
            self.showMaximized()
        else:
            self.showNormal()

        self._saved_geometry = None

    def handle_download(
        self,
        download: QWebEngineDownloadRequest,
    ) -> None:
        filename = download.downloadFileName() or "download"

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save File",
            filename,
            "All Files (*)",
        )

        if not path:
            download.cancel()
            self.status_bar.showMessage("Download cancelled.", 3000)
            return

        save_path = Path(path)

        download.setDownloadDirectory(str(save_path.parent))
        download.setDownloadFileName(save_path.name)

        def on_download_state_changed(state) -> None:
            try:
                if state == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                    self.status_bar.showMessage(
                        f"Download completed: {save_path.name}",
                        5000,
                    )
                elif state == QWebEngineDownloadRequest.DownloadState.DownloadInterrupted:
                    self.status_bar.showMessage(
                        f"Download interrupted: {save_path.name}",
                        5000,
                    )
            except RuntimeError:
                logger.warning(
                    "Download state changed after the browser window was closed."
                )

        download.stateChanged.connect(on_download_state_changed)
        download.accept()

        self.status_bar.showMessage(
            f"Downloading: {save_path.name}",
            5000,
        )

        logger.info("Download accepted: %s", save_path)

    def closeEvent(self, event) -> None:
        reply = QMessageBox.question(
            self,
            "Exit Browser",
            "Are you sure you want to quit?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply != QMessageBox.StandardButton.Yes:
            event.ignore()
            return

        for index in range(self.tabs.count() - 1, -1, -1):
            widget = self.tabs.widget(index)
            self.tabs.removeTab(index)

            if isinstance(widget, CustomWebEngineView):
                page = widget.page()
                if page is not None:
                    page.deleteLater()
                widget.deleteLater()
            elif widget is not None:
                widget.deleteLater()

        event.accept()
        logger.info("Browser closed.")


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ID)

    try:
        window = CleanBrowser()
        window.show()

        logger.info("Ziac Force started.")

        return app.exec()

    except Exception as error:
        logger.exception("Application startup failed.")

        QMessageBox.critical(
            None,
            "Startup Error",
            f"Unable to start Ziac Force:\n\n{error}",
        )

        return 1


if __name__ == "__main__":
    sys.exit(main())