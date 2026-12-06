import os
from hashlib import sha256

import FreeCAD as App
import FreeCADGui as Gui
from qtpy.QtCore import QSettings, QTimer

from nodes_locator import get_nodes_workbench


_open_document_graphs = {}


def settings():
    return QSettings("j8sr0230", "Nodes")


def graph_path(path):
    return os.path.realpath(os.path.expanduser(path))


def document_key(filename):
    path = graph_path(filename)
    return "documentGraphs/" + sha256(os.fsencode(path)).hexdigest()


def recent_graphs():
    return settings().value("recentGraphs", [], type=list)


def remember_graph(filename, document):
    path = graph_path(filename)
    recent = [item for item in recent_graphs() if item != path]
    preferences = settings()
    preferences.setValue("recentGraphs", [path, *recent[:9]])
    if document is not None:
        # A graph can remain open after its FreeCAD document is closed.
        try:
            name, cad_filename = document.Name, document.FileName
        except ReferenceError:
            name, cad_filename = None, None
        if name:
            _open_document_graphs[name] = path
        if cad_filename:
            preferences.setValue(document_key(cad_filename), path)
    preferences.sync()


class GraphDocumentObserver:
    def __init__(self):
        self.restored = set()

    def slotActivateDocument(self, doc):
        if doc is not None and doc.FileName and doc.Name not in self.restored:
            name = doc.Name
            QTimer.singleShot(0, lambda: self.restore_graph(name))

    def slotFinishRestoreDocument(self, doc):
        self.slotActivateDocument(doc)

    def slotFinishSaveDocument(self, doc, *args):
        path = _open_document_graphs.get(doc.Name)
        if path and doc.FileName:
            settings().setValue(document_key(doc.FileName), path)
            self.restored.add(doc.Name)

    def slotDeletedDocument(self, doc):
        self.restored.discard(doc.Name)
        _open_document_graphs.pop(doc.Name, None)

    def restore_graph(self, name):
        doc = App.ActiveDocument
        if doc is None or doc.Name != name or not doc.FileName or name in self.restored:
            return
        self.restored.add(name)
        path = settings().value(document_key(doc.FileName), "", type=str)
        if not path:
            return
        if not os.path.isfile(path):
            App.Console.PrintWarning(f"Nodes: remembered graph is missing: {path}\n")
            return
        window = get_nodes_workbench().get_editor()
        window.show_in_freecad(Gui.getMainWindow())
        window.open_graph(path)
