from qtpy.QtCore import QTimer
from qtpy.QtWidgets import QLabel, QVBoxLayout

from core.nodes_action import is_start_signal
from core.nodes_conf import register_node
from core.nodes_default_node import FCNNodeContentView, LEFT_CENTER, FCNNodeModel
from nodes_locator import icon


class OutputReadyContent(FCNNodeContentView):
    def initUI(self):
        super().initUI()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 55, 11, 11)
        self.status = QLabel("False", self)
        layout.addWidget(self.status)


@register_node
class OutputReady(FCNNodeModel):
    icon = icon("nodes_default.png")
    op_title = "Output Ready"
    op_category = "Flow"
    NodeContent_class = OutputReadyContent

    def __init__(self, scene):
        self.last_result = None
        self.connecting = False
        super().__init__(scene, [("Result", False), ("Check", False)], [("Ready", True)])
        self.inputs[0].accepts_missing_output = True
        self.inputs[0].result_missing_callback = self.result_missing
        self.inputs[1].trigger_callback = self.receive_trigger
        self.outputs[0].is_trigger_output = True
        self.grNode.resize(215, 125)
        for socket in self.inputs + self.outputs:
            socket.setSocketPosition()

    def getSocketPosition(self, index, position, num_out_of=1):
        x, _ = super().getSocketPosition(index, position, num_out_of)
        row = index if position == LEFT_CENTER else 0
        return [x, self.grNode.title_height + self.grNode.edge_padding + 13 + 22 * row]

    def has_result(self, value):
        if isinstance(value, (tuple, list)):
            return any(self.has_result(item) for item in value)
        if value is None:
            return False
        is_null = getattr(value, "isNull", None)
        return not is_null() if callable(is_null) else True

    def eval_operation(self, sockets_input_data):
        ready = self.has_result(sockets_input_data[0])
        self.content.status.setText(str(ready))
        return [[ready]]

    def onInputChanged(self, socket):
        self.connecting = True
        try:
            super().onInputChanged(socket)
        finally:
            self.connecting = False

    def eval_primer(self):
        result = super().eval_primer()
        producer, _ = self.getInputWithSocketIndex(0)
        source_result = getattr(producer, "output_data_cache", None)
        fresh = source_result is not None and source_result is not self.last_result
        self.last_result = source_result
        if fresh and not self.connecting and not self.inputs[1].hasAnyEdge():
            self.emit_trigger(self.outputs[0], result[0][0])
        return result

    def result_missing(self):
        self.content.status.setText("False")
        self.markDirty()
        self.markDescendantsDirty()
        if not self.inputs[1].hasAnyEdge():
            self.emit_trigger(self.outputs[0], False)

    def receive_trigger(self, pulse):
        if is_start_signal(pulse):
            # Let other consumers finish updating the graph before checking it.
            QTimer.singleShot(0, self.check_result)

    def check_result(self):
        if self not in self.scene.nodes:
            return
        self.markDirty()
        ready = self.eval()
        self.emit_trigger(self.outputs[0], bool(ready and ready[0]))
