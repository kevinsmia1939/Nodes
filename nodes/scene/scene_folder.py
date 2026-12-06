from collections import Counter
from functools import partial

import FreeCAD as App
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QHBoxLayout, QPushButton, QStyle, QStyleOptionComboBox, QStylePainter, QVBoxLayout,
)

from core.nodes_action import TriggerPulse
from core.nodes_conf import register_node
from core.nodes_default_node import FCNNodeContentView, FCNNodeModel
from core.nodes_object_properties import ObjectDropdown
from core.nodes_utils import is_document_folder
from nodes_locator import icon


class FolderDropdown(ObjectDropdown):
    def paintEvent(self, event):
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        field = self.style().subControlRect(
            QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, self,
        )
        option.currentText = self.fontMetrics().elidedText(
            option.currentText, Qt.ElideRight, max(0, field.width() - 4),
        )
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.CC_ComboBox, option)
        painter.drawControl(QStyle.CE_ComboBoxLabel, option)


class FolderContent(FCNNodeContentView):
    def initUI(self):
        super().initUI()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 30, 11, 11)
        row = QHBoxLayout()
        self.dropdown = FolderDropdown(self)
        self.dropdown.setSizeAdjustPolicy(FolderDropdown.AdjustToMinimumContentsLengthWithIcon)
        self.dropdown.setMinimumContentsLength(12)
        self.dropdown.opening.connect(self.node.refresh_folders)
        self.dropdown.currentIndexChanged.connect(self.node.select_folder)
        row.addWidget(self.dropdown, 1)
        refresh = QPushButton("Refresh", self)
        refresh.clicked.connect(self.node.refresh_folders)
        row.addWidget(refresh)
        layout.addLayout(row)


@register_node
class Folder(FCNNodeModel):
    icon = icon("nodes_default.png")
    op_title = "Folder"
    op_category = "Scene"
    NodeContent_class = FolderContent

    def __init__(self, scene):
        self.folder_name = None
        super().__init__(scene, [("Trigger", False)], [("Contents", True)])
        self.inputs[0].trigger_callback = self.receive_trigger
        self.inputs[0].preview_callback = partial(self.refresh_contents, preview=True)
        self.grNode.resize(325, 115)
        for socket in self.inputs + self.outputs:
            socket.setSocketPosition()
        self.refresh_folders()

    def receive_trigger(self, pulse):
        if pulse is True or isinstance(pulse, TriggerPulse):
            self.refresh_contents(preview=isinstance(pulse, TriggerPulse) and pulse.stopped)

    def refresh_contents(self, *, preview=False):
        previous = getattr(self.scene, "suppress_triggers", False)
        self.scene.suppress_triggers = previous or preview
        try:
            self.markDirty()
            self.eval()
        finally:
            self.scene.suppress_triggers = previous

    def getSocketPosition(self, index, position, num_out_of=1):
        x, _ = super().getSocketPosition(index, position, num_out_of)
        return [x, self.grNode.title_height + self.grNode.edge_padding + 13]

    def refresh_folders(self):
        dropdown = self.content.dropdown
        blocked = dropdown.blockSignals(True)
        dropdown.clear()
        dropdown.addItem("Select Folder", None)
        doc = App.ActiveDocument
        if doc is not None:
            folders = [obj for obj in doc.Objects if is_document_folder(obj)]
            label_counts = Counter(obj.Label for obj in folders)
            for obj in folders:
                full_label = obj.Label if obj.Label == obj.Name else f"{obj.Label} ({obj.Name})"
                label = full_label if label_counts[obj.Label] > 1 else obj.Label
                dropdown.addItem(label, obj.Name)
                dropdown.setItemData(dropdown.count() - 1, full_label, Qt.ToolTipRole)
        index = dropdown.findData(self.folder_name)
        if index < 0 and self.folder_name:
            dropdown.addItem(f"{self.folder_name} (unavailable)", self.folder_name)
            index = dropdown.count() - 1
        dropdown.setCurrentIndex(max(0, index))
        dropdown.blockSignals(blocked)
        self.update_folder_tooltip()
        self.markDirty()
        self.eval()

    def select_folder(self, index):
        self.folder_name = self.content.dropdown.itemData(index)
        self.update_folder_tooltip()
        self.markDirty()
        self.eval()
        self.scene.history.storeHistory("Select Folder", setModified=True)

    def update_folder_tooltip(self):
        dropdown = self.content.dropdown
        dropdown.setToolTip(dropdown.currentData(Qt.ToolTipRole) or dropdown.currentText())

    def contents(self):
        doc = App.ActiveDocument
        folder = doc.getObject(self.folder_name) if doc is not None and self.folder_name else None
        if folder is None or not is_document_folder(folder):
            return []
        return [member for member in folder.Group if member is not None]

    def eval(self, index=0):
        # A downstream node may pull this output after the document has changed
        # without an explicit Refresh, for example after Chrono replaces links.
        if not self.isDirty() and not self.isInvalid():
            return self.contents()
        return super().eval(index)

    def eval_operation(self, sockets_input_data):
        return [self.contents()]

    def serialize(self):
        data = super().serialize()
        data["folder"] = self.folder_name
        return data

    def deserialize(self, data, hashmap=None, restore_id=True, *args, **kwargs):
        self.folder_name = data.get("folder")
        self.refresh_folders()
        return super().deserialize(data, hashmap, restore_id, *args, **kwargs)
