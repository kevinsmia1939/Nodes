import FreeCAD as App
from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import QComboBox, QGridLayout, QLabel, QLineEdit, QPushButton, QWidget

from core.nodes_default_node import FCNNodeContentView, FCNNodeModel, LEFT_CENTER


class ObjectDropdown(QComboBox):
    opening = Signal()

    def showPopup(self):
        self.opening.emit()
        super().showPopup()


class ObjectPropertiesContent(FCNNodeContentView):
    row_height = 28
    header_height = 34

    def initUI(self):
        super().initUI()
        self.layout = QGridLayout(self)
        self.layout.setContentsMargins(5, 0, 5, 0)
        self.layout.setVerticalSpacing(0)
        self.layout.setColumnStretch(1, 1)
        self.dropdown = ObjectDropdown(self)
        self.dropdown.opening.connect(self.node.refresh_objects)
        self.dropdown.currentIndexChanged.connect(self.node.select_object)
        self.refresh = QPushButton("Refresh", self)
        self.refresh.clicked.connect(self.node.refresh_objects)
        self.header = QWidget(self)
        self.header.setFixedHeight(self.header_height)
        header_layout = QGridLayout(self.header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.addWidget(self.dropdown, 0, 0)
        header_layout.addWidget(self.refresh, 0, 1)
        self.layout.addWidget(self.header, 0, 0, 1, 2)
        self.status = QLabel(self)
        self.status.setFixedHeight(self.row_height)
        extra_row = self.node.geometry_output or self.node.trigger_control
        self.layout.addWidget(self.status, 1 + extra_row, 0, 1, 2)
        if self.node.trigger_control:
            self.layout.setRowMinimumHeight(1, self.row_height)
        self.rows = {}
        if self.node.geometry_output:
            shape_label = QLabel("Shape", self)
            shape_label.setFixedHeight(self.row_height)
            shape_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.layout.addWidget(shape_label, 1, 0, 1, 2)

    def set_properties(self, names):
        for label, field in self.rows.values():
            self.layout.removeWidget(label)
            self.layout.removeWidget(field)
            label.hide()
            field.hide()
            label.deleteLater()
            field.deleteLater()
        self.rows.clear()
        first_row = 1 + (self.node.geometry_output or self.node.trigger_control)
        for row, name in enumerate(names, first_row):
            label = QLabel(name, self)
            label.setFixedHeight(self.row_height)
            field = QLineEdit(self)
            field.setToolTip(name)
            field.editingFinished.connect(lambda name=name: self.node.edit_value(name))
            self.layout.addWidget(label, row, 0)
            self.layout.addWidget(field, row, 1)
            self.rows[name] = label, field
        self.layout.addWidget(self.status, len(names) + first_row, 0, 1, 2)


class ObjectPropertiesNode(FCNNodeModel):
    op_category = "Scene"
    geometry_output = False
    trigger_control = False
    excluded_properties = {"ExpressionEngine", "Label", "Label2", "Visibility"}
    NodeContent_class = ObjectPropertiesContent

    def __init__(self, scene):
        self.object_name = None
        self.document = None
        self.properties = []
        self.evaluating = False
        inputs = [("Trigger", False)] if self.trigger_control else []
        outputs = [("Finished", True)] if self.trigger_control else []
        if self.geometry_output:
            outputs = [("", True)]
        super().__init__(scene, inputs_init_list=inputs, outputs_init_list=outputs)
        if self.trigger_control:
            self.inputs[-1].trigger_callback = self.receive_trigger
            self.outputs[-1].is_trigger_output = True
        self.refresh_objects()
        self.resize_to_rows()

    def resize_to_rows(self):
        self.grNode.prepareGeometryChange()
        self.grNode.resize(
            390,
            self.grNode.title_height + 2 * self.grNode.edge_padding
            + self.content.header_height + (len(self.properties) + 1 + (self.geometry_output or self.trigger_control)) * self.content.row_height,
        )
        for socket in self.inputs + self.outputs:
            socket.setSocketPosition()
        self.updateConnectedEdges()

    def getSocketPosition(self, index, position, num_out_of=1):
        x, _ = super().getSocketPosition(index, position, num_out_of)
        if self.trigger_control:
            row = 0 if index == len(self.properties) else index + 1
        else:
            row = index + (self.geometry_output and position == LEFT_CENTER)
        y = (self.grNode.title_height + self.grNode.edge_padding + self.content.header_height
             + (row + 0.5) * self.content.row_height)
        return [x, y]

    def selected_object(self):
        doc = App.ActiveDocument
        if doc is None or doc != self.document or not self.object_name:
            return None
        obj = doc.getObject(self.object_name)
        return obj if obj is not None and self.accepts_object(obj) else None

    def refresh_objects(self, *, update_schema=True):
        self.document = App.ActiveDocument
        dropdown = self.content.dropdown
        blocked = dropdown.blockSignals(True)
        dropdown.clear()
        dropdown.addItem(f"Select {self.op_title}", None)
        if self.document is not None:
            for obj in self.document.Objects:
                if self.accepts_object(obj):
                    label = obj.Label if obj.Label == obj.Name else f"{obj.Label} ({obj.Name})"
                    dropdown.addItem(label, obj.Name)
        index = dropdown.findData(self.object_name)
        if index < 0 and self.object_name:
            dropdown.addItem(f"{self.object_name} (unavailable)", self.object_name)
            index = dropdown.count() - 1
        dropdown.setCurrentIndex(max(0, index))
        dropdown.blockSignals(blocked)

        obj = self.selected_object()
        if update_schema and obj is not None:
            names = [name for name in obj.PropertiesList
                     if name not in self.excluded_properties
                     and "Hidden" not in obj.getEditorMode(name)]
            self.set_properties(names)
        if update_schema:
            self.markDirty()
            self.eval()

    def select_object(self, index):
        name = self.content.dropdown.itemData(index)
        if name == self.object_name:
            return
        self.set_properties([])
        self.object_name = name
        self.refresh_objects()
        self.scene.history.storeHistory(f"Select {self.op_title}", setModified=True)

    def set_properties(self, names):
        if names == self.properties:
            return
        # Keep connections for properties that survive a schema refresh.
        socket_lists = [(True, self.inputs, self.input_socket_position)]
        if not self.geometry_output:
            socket_lists.append((False, self.outputs, self.output_socket_position))
        for is_input, sockets, position in socket_lists:
            existing = dict(zip(self.properties, sockets))
            new_sockets = []
            for index, name in enumerate(names):
                socket = existing.pop(name, None)
                if socket is None:
                    socket = self.Socket_class(
                        self, index=index, position=position, is_input=is_input,
                        socket_label="", multi_edges=not is_input,
                    )
                socket.index = index
                socket.count_on_this_node_side = len(names)
                new_sockets.append(socket)
            for socket in existing.values():
                for edge in list(socket.edges):
                    edge.remove(silent_for_socket=socket)
                socket.delete()
            if self.trigger_control:
                trigger = sockets[-1]
                trigger.index = len(names)
                new_sockets.append(trigger)
            sockets[:] = new_sockets
        self.properties = list(names)
        self.content.set_properties(names)
        self.resize_to_rows()
        self.markDirty()

    @staticmethod
    def read_only(obj, name):
        return ("ReadOnly" in obj.getEditorMode(name)
                or any(path == name or path.startswith(name + ".") for path, _ in obj.ExpressionEngine))

    @staticmethod
    def set_value(obj, name, value):
        current = getattr(obj, name)
        if isinstance(value, str):
            if isinstance(current, bool):
                if value.strip().lower() not in ("true", "false", "1", "0"):
                    raise ValueError("Enter true or false.")
                value = value.strip().lower() in ("true", "1")
            elif isinstance(current, int):
                value = int(value)
            elif isinstance(current, float):
                value = float(value)
            elif isinstance(current, App.Units.Quantity):
                value = App.Units.Quantity(value)
        if value == current:
            return False
        setattr(obj, name, value)
        return True

    def edit_value(self, name):
        obj = self.selected_object()
        field = self.content.rows[name][1]
        if (obj is None or name not in obj.PropertiesList or self.read_only(obj, name)
                or field.isReadOnly() or not field.isModified()):
            return
        try:
            if self.set_value(obj, name, field.text()):
                obj.Document.recompute()
        except (ValueError, TypeError, RuntimeError) as exc:
            self.show_status(f"{name}: {exc}")
            return
        self.markDirty()
        self.eval()

    def show_status(self, message):
        self.content.status.setText(self.content.status.fontMetrics().elidedText(
            message, Qt.ElideRight, 375
        ))
        self.content.status.setToolTip(message)

    def eval(self, index=0):
        if not self.outputs:
            self.show_status("No properties" if self.selected_object() else f"Select {self.op_title}")
            return []
        if self.evaluating:
            obj = self.selected_object()
            return self.output_value(obj, index)
        if App.ActiveDocument != self.document:
            self.markDirty()
        self.evaluating = True
        try:
            return super().eval(index)
        finally:
            self.evaluating = False

    def eval_operation(self, sockets_input_data):
        obj = self.selected_object()
        if obj is None:
            for _, field in self.content.rows.values():
                field.clear()
                field.setReadOnly(True)
            self.show_status(
                f"{self.op_title} unavailable. Open the document and click Refresh."
                if self.object_name else f"Select {self.op_title}"
            )
            return [[] for _ in self.outputs]

        changed = False
        error = ""
        for name, values in zip(self.properties, sockets_input_data):
            if not values:
                continue
            try:
                if name not in obj.PropertiesList or self.read_only(obj, name):
                    if self.trigger_control and self.applying_trigger:
                        raise ValueError("This property is unavailable or read-only.")
                    continue
                if len(values) != 1:
                    raise ValueError("Connect a single value.")
                changed = self.set_value(obj, name, values[0]) or changed
            except (ValueError, TypeError, RuntimeError) as exc:
                error = f"{name}: {exc}"
        if changed or self.geometry_output or (self.trigger_control and self.applying_trigger):
            obj.Document.recompute()

        for name, socket in zip(self.properties, self.inputs):
            _, field = self.content.rows[name]
            exists = name in obj.PropertiesList
            value = getattr(obj, name) if exists else None
            read_only = not exists or self.read_only(obj, name)
            field.setReadOnly(read_only or socket.hasAnyEdge())
            field.setToolTip(f"{name} (read-only)" if read_only else name)
            field.setText(str(value) if exists else "")
            field.setModified(False)
        self.show_status(error)
        return [self.output_value(obj, index) for index in range(len(self.outputs))]

    def output_value(self, obj, index):
        name = self.properties[index]
        return [getattr(obj, name)] if obj is not None and name in obj.PropertiesList else []

    def serialize(self):
        data = super().serialize()
        data[self.object_key] = self.object_name
        data["properties"] = self.properties
        return data

    def deserialize(self, data, hashmap=None, restore_id=True, *args, **kwargs):
        self.object_name = data.get(self.object_key)
        self.set_properties(data.get("properties", []))
        self.refresh_objects(update_schema=False)
        return super().deserialize(data, hashmap, restore_id, *args, **kwargs)
