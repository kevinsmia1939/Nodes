import json
import os

import FreeCAD as App
from fnmatch import fnmatch

from qtpy.QtGui import QIcon, QKeySequence
from qtpy.QtWidgets import (
    QAction, QApplication, QDockWidget, QFileDialog, QGraphicsProxyWidget, QLineEdit, QMdiArea, QMenu,
    QMessageBox, QPlainTextEdit, QTextEdit, QWidget,
)
from qtpy.QtCore import QEvent, Qt
from functools import partial

from nodeeditor.node_editor_window import NodeEditorWindow
from nodeeditor.node_edge import Edge
from nodeeditor.utils import dumpException, pp
from nodeeditor.node_edge_validators import (  # Enabling edge validators
    edge_cannot_connect_two_outputs_or_two_inputs,
    edge_cannot_create_data_cycle,
    edge_cannot_connect_input_and_output_of_same_node,
)

from core.nodes_base_node import FCNSocket
from core.nodes_sub_window import FCNSubWindow
from core.nodes_drag_listbox import QDMDragListbox
from core.nodes_conf import NodesStore
from core.nodes_graph_history import graph_path, recent_graphs, remember_graph


Edge.registerEdgeValidator(edge_cannot_connect_two_outputs_or_two_inputs)
Edge.registerEdgeValidator(edge_cannot_connect_input_and_output_of_same_node)
Edge.registerEdgeValidator(edge_cannot_create_data_cycle)


DEBUG = False


class FCNWindow(NodeEditorWindow):
    name_company: str
    name_product: str
    empty_icon: QIcon
    mdi_area: QMdiArea
    act_close: QAction
    act_close_all: QAction
    act_tile: QAction
    act_cascade: QAction
    act_next: QAction
    act_previous: QAction
    act_separator: QAction
    act_about: QAction
    window_menu: QMenu
    help_menu: QMenu
    nodes_list_widget: QDMDragListbox
    # nodes_dock: QDockWidget

    # noinspection PyUnresolvedReferences
    def initUI(self):
        self.graph_shortcuts = {}
        self.name_company = 'j8sr0230'
        self.name_product = 'Nodes'
        self.empty_icon = QIcon(".")

        NodesStore.refresh_nodes_list()

        if DEBUG:
            print("Registered nodes:")
            pp(NodesStore.nodes)

        self.mdi_area = QMdiArea()
        self.mdi_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.mdi_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.mdi_area.setViewMode(QMdiArea.TabbedView)
        self.mdi_area.setDocumentMode(True)
        self.mdi_area.setTabsClosable(True)
        self.mdi_area.setTabsMovable(True)
        self.setCentralWidget(self.mdi_area)
        self.mdi_area.subWindowActivated.connect(self.update_menus)

        # self.create_nodes_dock()
        self.createActions()
        self.createMenus()
        self.create_tool_bars()
        self.createStatusBar()
        self.update_menus()
        self.readSettings()
        self.setWindowTitle("Nodes")

    def show_in_freecad(self, main_window):
        mdi_area = main_window.centralWidget()
        if not isinstance(mdi_area, QMdiArea):
            mdi_area = main_window.findChild(QMdiArea)
        if mdi_area is None:
            self.show()
            return

        tab = next((window for window in mdi_area.subWindowList()
                    if window.widget() is self), None)
        if tab is None:
            self.menuBar().setNativeMenuBar(False)
            for action in self.findChildren(QAction):
                shortcut = action.shortcut()
                if not shortcut.isEmpty():
                    action.setShortcutContext(Qt.WidgetWithChildrenShortcut)
                    self.graph_shortcuts[shortcut.toString(QKeySequence.PortableText)] = action
            QApplication.instance().installEventFilter(self)
            tab = mdi_area.addSubWindow(self)
            tab.setWindowTitle("Nodes")
            tab.setWindowIcon(self.windowIcon())
            tab.setAttribute(Qt.WA_DeleteOnClose, False)
        self.show()
        tab.showMaximized()
        mdi_area.setActiveSubWindow(tab)

    def eventFilter(self, watched, event):
        # Resolve graph shortcuts before the host window handles the same keys.
        if (event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress)
                and isinstance(watched, QWidget)
                and (watched is self or self.isAncestorOf(watched))):
            if hasattr(event, "keyCombination"):
                key = QKeySequence(event.keyCombination())
            else:
                key = QKeySequence(event.key() | int(event.modifiers()))
            action = self.graph_shortcuts.get(key.toString(QKeySequence.PortableText))
            if action is not None and action.isEnabled():
                text_actions = (self.actCut, self.actCopy, self.actPaste, self.actDelete,
                                self.actUndo, self.actRedo)
                field = self.focused_text_editor(watched) if action in text_actions else None
                if field is not None:
                    if event.type() == QEvent.ShortcutOverride:
                        event.accept()
                        return True
                    if action is self.actPaste:
                        field.paste()
                        event.accept()
                        return True
                else:
                    event.accept()
                    if event.type() == QEvent.KeyPress:
                        action.trigger()
                    return True
        return super().eventFilter(watched, event)

    def focused_text_editor(self, watched=None):
        text_widgets = (QLineEdit, QPlainTextEdit, QTextEdit)
        if isinstance(watched, text_widgets):
            return watched
        editor = self.getCurrentNodeEditorWidget()
        if editor is not None:
            focus = editor.scene.grScene.focusItem()
            if isinstance(focus, QGraphicsProxyWidget):
                widget = focus.widget()
                field = widget.focusWidget() if widget is not None else None
                if isinstance(field, text_widgets):
                    return field
        return None

    def closeEvent(self, event):
        self.mdi_area.closeAllSubWindows()
        if any(window.isVisible() for window in self.mdi_area.subWindowList()):
            event.ignore()
        else:
            if self.isWindow():
                self.writeSettings()
            event.accept()

    def createActions(self):
        super().createActions()
        self.act_close = QAction("Close", self, statusTip="Close the active window",
                                 triggered=self.mdi_area.closeActiveSubWindow)
        self.act_close_all = QAction("Close All", self, statusTip="Close all the windows",
                                     triggered=self.mdi_area.closeAllSubWindows)
        self.act_tile = QAction("Tile", self, statusTip="Tile the windows",
                                triggered=self.mdi_area.tileSubWindows)
        self.act_cascade = QAction("Cascade", self, statusTip="Cascade the windows",
                                   triggered=self.mdi_area.cascadeSubWindows)
        self.act_next = QAction("Next", self, shortcut=QKeySequence.NextChild,
                                statusTip="Move the focus to the next window",
                                triggered=self.mdi_area.activateNextSubWindow)
        self.act_previous = QAction("Previous", self, shortcut=QKeySequence.PreviousChild,
                                    statusTip="Move the focus to the previous window",
                                    triggered=self.mdi_area.activatePreviousSubWindow)
        self.act_separator = QAction(self)
        self.act_separator.setSeparator(True)
        self.act_about = QAction("About", self, statusTip="Show the application's About box", triggered=self.about)

    def getCurrentNodeEditorWidget(self):
        """ we're returning NodeEditorWidget here... """
        active_sub_window = self.mdi_area.activeSubWindow()
        if active_sub_window:
            return active_sub_window.widget()
        return None

    def onFileNew(self):
        try:
            sub_wnd = self.create_mdi_child()
            sub_wnd.widget().fileNew()
            sub_wnd.show()
        except Exception as e:
            dumpException(e)

    def onFileOpen(self):
        filenames, _ = QFileDialog.getOpenFileNames(
            self, "Open graph from file", self.getFileDialogDirectory(), self.getFileDialogFilter())
        for filename in filenames:
            self.open_graph(filename)

    def open_graph(self, filename):
        filename = graph_path(filename)
        document = App.ActiveDocument
        for tab in self.mdi_area.subWindowList():
            editor = tab.widget()
            if editor.filename == filename and editor.graph_document == document:
                self.mdi_area.setActiveSubWindow(tab)
                remember_graph(filename, document)
                return True

        editor = FCNSubWindow()
        try:
            loaded = editor.fileLoad(filename)
        except (OSError, ValueError, RuntimeError) as exc:
            App.Console.PrintError(f"Nodes: could not open {filename}: {exc}\n")
            loaded = False
        if not loaded:
            editor.deleteLater()
            return False
        editor.setTitle()
        tab = self.create_mdi_child(editor)
        tab.show()
        self.mdi_area.setActiveSubWindow(tab)
        self.statusBar().showMessage(f"Loaded {os.path.basename(filename)}", 5000)
        return True

    def getFileDialogDirectory(self):
        for path in recent_graphs():
            directory = os.path.dirname(path)
            if os.path.isdir(directory):
                return directory
        return super().getFileDialogDirectory()

    def update_recent_menu(self):
        self.recent_menu.clear()
        for filename in recent_graphs():
            label = os.path.basename(filename).replace("&", "&&")
            if not os.path.isfile(filename):
                label += " (missing)"
            action = self.recent_menu.addAction(label)
            action.setEnabled(os.path.isfile(filename))
            action.setToolTip(filename)
            action.setStatusTip(filename)
            action.triggered.connect(lambda checked=False, path=filename: self.open_graph(path))

        if not self.recent_menu.actions():
            self.recent_menu.addAction("No recent graphs").setEnabled(False)

    # noinspection PyArgumentList
    def about(self):
        QMessageBox.about(self, "Nodes by j8sr0230 et al.", "A visual scripting workbench for "
                          "<a href='https://www.freecad.org/'>FreeCAD</a> using "
                          "<a href='https://gitlab.com/pavel.krupala/pyqt-node-editor'>pyqt-node-editor</a>. For more "
                          "information visit the "
                          "<a href='https://github.com/j8sr0230/Nodes'>Nodes</a> project at github.")

    # noinspection PyUnresolvedReferences
    def createMenus(self):
        super().createMenus()
        self.recent_menu = QMenu("Open Recent", self.fileMenu)
        self.recent_menu.setToolTipsVisible(True)
        self.fileMenu.insertMenu(self.actSave, self.recent_menu)
        self.recent_menu.aboutToShow.connect(self.update_recent_menu)
        self.window_menu = self.menuBar().addMenu("&Window")
        self.update_window_menu()
        self.window_menu.aboutToShow.connect(self.update_window_menu)
        self.menuBar().addSeparator()
        self.help_menu = self.menuBar().addMenu("&Help")
        self.help_menu.addAction(self.act_about)
        self.editMenu.aboutToShow.connect(self.update_edit_menu)

    def update_menus(self):
        # print("update Menus")
        active = self.getCurrentNodeEditorWidget()
        has_mdi_child = (active is not None)

        self.actSave.setEnabled(has_mdi_child)
        self.actSaveAs.setEnabled(has_mdi_child)
        self.act_close.setEnabled(has_mdi_child)
        self.act_close_all.setEnabled(has_mdi_child)
        self.act_tile.setEnabled(has_mdi_child)
        self.act_cascade.setEnabled(has_mdi_child)
        self.act_next.setEnabled(has_mdi_child)
        self.act_previous.setEnabled(has_mdi_child)
        self.act_separator.setVisible(has_mdi_child)

        self.update_edit_menu()

    def update_edit_menu(self):
        try:
            # print("update Edit Menu")
            active = self.getCurrentNodeEditorWidget()
            has_mdi_child = (active is not None)

            self.actPaste.setEnabled(has_mdi_child)

            self.actCut.setEnabled(has_mdi_child and active.hasSelectedItems())
            self.actCopy.setEnabled(has_mdi_child and active.hasSelectedItems())
            self.actDelete.setEnabled(has_mdi_child and active.hasSelectedItems())

            self.actUndo.setEnabled(has_mdi_child and active.canUndo())
            self.actRedo.setEnabled(has_mdi_child and active.canRedo())
        except Exception as e:
            dumpException(e)

    def update_window_menu(self):
        self.window_menu.clear()

        # toolbar_nodes = self.window_menu.addAction("Nodes Toolbar")
        # toolbar_nodes.setCheckable(True)
        # toolbar_nodes.triggered.connect(self.on_window_nodes_toolbar)
        # toolbar_nodes.setChecked(self.nodes_dock.isVisible())

        self.window_menu.addSeparator()

        self.window_menu.addAction(self.act_close)
        self.window_menu.addAction(self.act_close_all)
        self.window_menu.addSeparator()
        self.window_menu.addAction(self.act_tile)
        self.window_menu.addAction(self.act_cascade)
        self.window_menu.addSeparator()
        self.window_menu.addAction(self.act_next)
        self.window_menu.addAction(self.act_previous)
        self.window_menu.addAction(self.act_separator)

        windows = self.mdi_area.subWindowList()
        self.act_separator.setVisible(len(windows) != 0)

        for i, window in enumerate(windows):
            child = window.widget()

            text = "%d %s" % (i + 1, child.getUserFriendlyFilename())
            if i < 9:
                text = '&' + text

            action = self.window_menu.addAction(text)
            action.setCheckable(True)
            action.setChecked(child is self.getCurrentNodeEditorWidget())
            action.triggered.connect(partial(self.set_active_sub_window, window))

    # def on_window_nodes_toolbar(self):
    #     if self.nodes_dock.isVisible():
    #         self.nodes_dock.hide()
    #     else:
    #         self.nodes_dock.show()

    def create_tool_bars(self):
        pass

    # def create_nodes_dock(self):
    #     sub_lists: dict = dict()
    #     op_codes = list(NodesStore.nodes.keys())
    #     op_codes.sort()
    #     for op_code in op_codes:
    #         node = NodesStore.nodes[op_code]
    #         if node.op_category not in sub_lists.keys():
    #             sub_lists[node.op_category] = []
    #         sub_lists[node.op_category].append(op_code)
    #
    #     node_categories = list(sub_lists.keys())
    #     node_categories.sort()
    #     for node_category in node_categories:
    #         op_codes = sub_lists[node_category]
    #         self.nodes_list_widget = QDMDragListbox(op_codes, self)
    #         self.nodes_dock = QDockWidget(node_category)
    #         self.nodes_dock.setWidget(self.nodes_list_widget)
    #         self.nodes_dock.setFloating(False)
    #         self.addDockWidget(Qt.RightDockWidgetArea, self.nodes_dock)

    # def refresh_nodes_dock(self):
    #     refresh_nodes_list()
    #     self.nodes_list_widget.refresh_ui()

    def createStatusBar(self):
        self.statusBar().showMessage("Ready")

    def create_mdi_child(self, child_widget=None):
        nodeeditor = child_widget if child_widget is not None else FCNSubWindow()
        sub_wnd = self.mdi_area.addSubWindow(nodeeditor)
        sub_wnd.setAttribute(Qt.WA_DeleteOnClose)
        sub_wnd.setWindowIcon(self.empty_icon)
        # nodeeditor.scene.addItemSelectedListener(self.update_edit_menu)
        # nodeeditor.scene.addItemsDeselectedListener(self.update_edit_menu)
        nodeeditor.scene.history.addHistoryModifiedListener(self.update_edit_menu)
        nodeeditor.add_close_event_listener(self.on_sub_wnd_close)
        return sub_wnd

    def on_sub_wnd_close(self, widget, event):
        existing = next(window for window in self.mdi_area.subWindowList()
                        if window.widget() is widget)
        self.mdi_area.setActiveSubWindow(existing)

        if self.maybeSave():
            event.accept()

            # Removes all nodes from FreeCAD scene graph
            scene = existing.widget().scene
            node_list_copy = scene.nodes[:]
            while node_list_copy:
                node = node_list_copy.pop(-1)
                node.remove()
        else:
            event.ignore()

    def find_mdi_child(self, filename):
        for window in self.mdi_area.subWindowList():
            if window.widget().filename == filename:
                return window
        return None

    def set_active_sub_window(self, window):
        if window:
            self.mdi_area.setActiveSubWindow(window)

    def onEditCut(self):
        """Handle Edit Cut to clipboard operation"""
        if self.getCurrentNodeEditorWidget():
            data = self.getCurrentNodeEditorWidget().scene.clipboard.serializeSelected(delete=True)
            str_data = json.dumps(data, indent=4)
            QApplication.clipboard().setText(str_data)

    def onEditCopy(self):
        """Handle Edit Copy to clipboard operation"""
        if self.getCurrentNodeEditorWidget():
            data = self.getCurrentNodeEditorWidget().scene.clipboard.serializeSelected(delete=False)
            str_data = json.dumps(data, indent=4)
            QApplication.clipboard().setText(str_data)

    def onEditPaste(self):
        field = self.focused_text_editor()
        if field is not None:
            field.paste()
            return

        editor = self.getCurrentNodeEditorWidget()
        if editor is None:
            return
        try:
            data = json.loads(QApplication.clipboard().text())
        except ValueError:
            return
        if (isinstance(data, dict) and isinstance(data.get("nodes"), list)
                and isinstance(data.get("edges", []), list)):
            return editor.scene.clipboard.deserializeFromClipboard(data)
