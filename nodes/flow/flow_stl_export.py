import os
from math import isfinite, radians
from pathlib import Path
from tempfile import NamedTemporaryFile

import FreeCAD as App
import Part
from qtpy.QtCore import QTimer
from qtpy.QtWidgets import QLabel, QLineEdit, QVBoxLayout

from core.nodes_action import PulseNode, TriggerPulse, is_start_signal
from core.nodes_conf import register_node
from core.nodes_default_node import FCNNodeContentView
from core.nodes_ods import write_ods
from nodes_locator import icon


HEADERS = ("STL file", "particle_outer_diameter (mm)", "particle_length2diameter_ratio",
           "String Display value", "Status")


class ExportContent(FCNNodeContentView):
    def initUI(self):
        super().initUI()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 120, 11, 11)
        self.directory = QLineEdit(self)
        self.directory.setPlaceholderText("Export folder")
        self.directory.textEdited.connect(self.mark_modified)
        layout.addWidget(self.directory)
        self.status = QLabel("Ready", self)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def mark_modified(self):
        self.node.scene.has_been_modified = True

    def serialize(self):
        return {"directory": self.directory.text()}

    def deserialize(self, data, hashmap=None, restore_id=True):
        self.directory.setText(data.get("directory", ""))
        return True


@register_node
class SweepExport(PulseNode):
    icon = icon("nodes_default.png")
    op_title = "Sweep Export"
    op_category = "Flow"
    NodeContent_class = ExportContent

    def __init__(self, scene):
        self.values = []
        self.pending = False
        self.workbook = None
        self.rows = []
        self.next_number = 1
        super().__init__(scene, [
            ("Trigger", False), ("Shape", False), ("Diameter", False),
            ("Ratio", False), ("Text", False),
        ], [("Finished", True)])
        self.inputs[0].trigger_callback = self.receive_trigger
        self.inputs[1].accepts_missing_output = True
        self.grNode.resize(345, 240)
        for socket in self.inputs + self.outputs:
            socket.setSocketPosition()

    def getSocketPosition(self, index, position, num_out_of=1):
        x, _ = super().getSocketPosition(index, position, num_out_of)
        return [x, self.grNode.title_height + self.grNode.edge_padding + 13 + 22 * index]

    def eval_operation(self, sockets_input_data):
        self.values = sockets_input_data[1:]
        return super().eval_operation(sockets_input_data)

    def receive_trigger(self, pulse):
        if isinstance(pulse, TriggerPulse) and pulse.stopped:
            self.publish_pulse(stopped=True)
        elif is_start_signal(pulse) and not self.pending:
            self.pending = True
            QTimer.singleShot(0, self.export_case)

    @staticmethod
    def number(values, name):
        if len(values) != 1:
            raise ValueError(f"{name} requires one value.")
        value = values[0]
        number = value.Value if isinstance(value, App.Units.Quantity) else float(value)
        if not isfinite(number):
            raise ValueError(f"{name} must be finite.")
        return number

    def export_case(self):
        self.pending = False
        if self not in self.scene.nodes:
            return

        self.values = []
        self.markDirty()
        self.eval()
        try:
            path = self.content.directory.text().strip()
            if not path:
                raise ValueError("Set the export folder.")
            directory = Path(path).expanduser().resolve(strict=True)
            if not directory.is_dir():
                raise ValueError("The export path must be a folder.")
            shapes, diameters, ratios, texts = self.values
            diameter = self.number(diameters, "Diameter")
            ratio = self.number(ratios, "Ratio")
            if len(texts) != 1:
                raise ValueError("Connect the String Display text output.")
            if self.workbook is not None and self.workbook.parent != directory:
                self.workbook, self.rows, self.next_number = None, [], 1
            shape = shapes[0] if shapes else None
            if len(shapes) > 1 or (shape is not None and not isinstance(shape, Part.Shape)):
                raise ValueError("Connect a single Boolean result shape.")
            stl = self.export_stl(directory, shape)
            status = "Exported" if stl else "No Boolean Common geometry"
            row = (stl.name if stl else "", diameter, ratio, str(texts[0]), status)
            try:
                self.save_workbook(directory, row)
            except Exception:
                if stl is not None:
                    stl.unlink(missing_ok=True)
                raise
            self.content.status.setText(f"{stl.name} saved" if stl else "Recorded empty result")
            self.content.status.setToolTip(str(self.workbook))
        except Exception as exc:
            self.content.status.setText("Export failed. See tooltip.")
            self.content.status.setToolTip(str(exc))
            App.Console.PrintError(f"Nodes Sweep Export: {exc}\n")
            return
        self.publish_pulse()

    def export_stl(self, directory, shape):
        if shape is None or shape.isNull() or not shape.Faces:
            return None

        import MeshPart
        mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=0.1,
                                      AngularDeflection=radians(10), Relative=False)
        if not mesh.CountFacets:
            raise ValueError("The Boolean result did not tessellate.")
        with NamedTemporaryFile(dir=directory, suffix=".stl", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            mesh.write(str(temporary))
            while True:
                destination = directory / f"{self.next_number}.stl"
                self.next_number += 1
                try:
                    os.link(temporary, destination)
                except FileExistsError:
                    continue
                return destination
        finally:
            temporary.unlink(missing_ok=True)

    def save_workbook(self, directory, row):
        rows = [*self.rows, row]
        with NamedTemporaryFile(dir=directory, suffix=".ods", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            write_ods(temporary, HEADERS, rows)
            if self.workbook is not None:
                os.replace(temporary, self.workbook)
            else:
                index = 1
                while self.workbook is None:
                    suffix = "" if index == 1 else f"_{index}"
                    destination = directory / f"tube_packing_results{suffix}.ods"
                    try:
                        os.link(temporary, destination)
                    except FileExistsError:
                        index += 1
                        continue
                    self.workbook = destination
            self.rows = rows
        finally:
            temporary.unlink(missing_ok=True)
