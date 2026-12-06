from inspect import signature

import FreeCAD as App
from qtpy.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QProgressBar,
    QPushButton, QVBoxLayout,
)

from core.nodes_action import ActionNode
from core.nodes_conf import register_node
from core.nodes_default_node import FCNNodeContentView
from nodes_locator import icon


class MeshContent(FCNNodeContentView):
    def initUI(self):
        super().initUI()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 30, 11, 11)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.DontWrapRows)
        layout.addLayout(form)
        self.mesher = QComboBox(self)
        self.mesher.addItems(["Standard", "Gmsh"])
        self.mesh_size = QDoubleSpinBox(self)
        self.mesh_size.setDecimals(4)
        self.mesh_size.setRange(0.001, 100000.0)
        self.mesh_size.setSuffix(" mm")
        self.angle = QDoubleSpinBox(self)
        self.angle.setDecimals(2)
        self.angle.setRange(0.1, 180.0)
        self.angle.setSuffix(" deg")
        for label, field in (
            ("Mesher", self.mesher),
            ("Mesh size", self.mesh_size),
            ("Angular deflection", self.angle),
        ):
            form.addRow(label, field)

        self.generate = QPushButton("Generate Meshes", self)
        self.generate.clicked.connect(self.node.request_run)
        refresh = QPushButton("Refresh", self)
        refresh.clicked.connect(self.node.refresh_settings)
        buttons = QHBoxLayout()
        buttons.addWidget(self.generate)
        buttons.addWidget(refresh)
        layout.addLayout(buttons)
        self.progress = QProgressBar(self)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.status = QLabel(self)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(40)
        layout.addWidget(self.status)

        self.mesher.currentTextChanged.connect(
            lambda value: self.node.save_setting("Mesher", value))
        self.mesh_size.valueChanged.connect(
            lambda value: self.node.save_setting("MeshSize", value))
        self.angle.valueChanged.connect(
            lambda value: self.node.save_setting("AngularDeflection", value))


@register_node
class ChronoMesh(ActionNode):
    icon = icon("nodes_default.png")
    op_title = "Chrono Mesh"
    op_category = "Chrono"
    NodeContent_class = MeshContent

    def __init__(self, scene):
        self.document = None
        self.settings = None
        super().__init__(scene)
        self.content.setMinimumWidth(330)
        minimum = self.content.minimumSizeHint()
        self.grNode.resize(
            max(350, minimum.width() + 2 * self.grNode.edge_padding),
            max(265, minimum.height() + self.grNode.title_height + 2 * self.grNode.edge_padding),
        )
        for socket in self.inputs + self.outputs:
            socket.setSocketPosition()
        self.refresh_settings()

    def refresh_settings(self):
        self.document = App.ActiveDocument
        self.settings = None
        container = None
        message = "Open a document with a Chrono Physics container."
        if self.document is not None:
            try:
                from freecad.Chrono.objects.ChronoContainer import find_container
                container = find_container(self.document)
            except ImportError as exc:
                message = f"Chrono is unavailable: {exc}"
        self.settings = getattr(container, "MeshSettings", None)
        fields = (self.content.mesher, self.content.mesh_size, self.content.angle)
        for field in fields:
            field.setEnabled(self.settings is not None)
        self.content.generate.setEnabled(container is not None)
        if self.settings is None:
            if container is not None:
                message = "Generate meshes to create the Chrono mesh settings."
            self.show_status(message)
            return

        blocked = [field.blockSignals(True) for field in fields]
        self.content.mesher.setCurrentText(self.settings.Mesher)
        self.content.mesh_size.setValue(self.settings.MeshSize)
        self.content.angle.setValue(self.settings.AngularDeflection)
        for field, state in zip(fields, blocked):
            field.blockSignals(state)
        self.show_status("")

    def current_settings(self):
        # Resolve the current link before touching a settings object that may have been removed.
        if self.document is None or App.ActiveDocument != self.document:
            return None
        from freecad.Chrono.objects.ChronoContainer import find_container
        return getattr(find_container(self.document), "MeshSettings", None)

    def save_setting(self, name, value):
        settings = self.current_settings()
        if settings is None or settings != self.settings:
            self.refresh_settings()
            return
        if getattr(settings, name) != value:
            setattr(settings, name, value)
            settings.Document.recompute()
        self.show_status("")

    def perform(self):
        from freecad.Chrono.objects.ChronoContainer import find_container
        from freecad.Chrono.objects.ChronoMesh import generate_meshes, make_mesh_settings

        document = App.ActiveDocument
        if document is None:
            raise ValueError("Open a document with a Chrono Physics container.")
        container = find_container(document)
        if container is None:
            raise ValueError("The active document has no Chrono Physics container.")
        settings = getattr(container, "MeshSettings", None)
        if settings is None:
            settings = make_mesh_settings(container)
        self.show_status("Generating meshes…")
        document.recompute()
        if "progress" in signature(generate_meshes).parameters:
            count = generate_meshes(settings, progress=self.update_mesh_progress)
        else:
            count = generate_meshes(settings)
            self.update_progress(count, count)
        self.refresh_settings()
        self.show_status(f"Generated {count} meshes.")

    def update_mesh_progress(self, done, total):
        self.update_progress(done, total)
        # Repaint without dispatching other queued actions during meshing.
        self.scene.getView().viewport().repaint()
