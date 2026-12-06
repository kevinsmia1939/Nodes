from ast import literal_eval

from qtpy.QtCore import QTimer
from qtpy.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from core.nodes_action import PulseNode, TriggerPulse, is_start_signal
from core.nodes_conf import register_node
from core.nodes_default_node import FCNNodeContentView, RIGHT_CENTER
from nodes_locator import icon


class ArrayContent(FCNNodeContentView):
    def initUI(self):
        super().initUI()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 54, 11, 11)
        self.values = QLineEdit("[1, 2, 3]", self)
        self.values.setPlaceholderText("[1, 2, 3]")
        self.values.editingFinished.connect(self.node.update_values)
        layout.addWidget(self.values)
        buttons = QHBoxLayout()
        self.next = QPushButton("Next", self)
        self.next.clicked.connect(self.node.queue_next)
        buttons.addWidget(self.next)
        reset = QPushButton("Reset", self)
        reset.clicked.connect(self.node.reset)
        buttons.addWidget(reset)
        layout.addLayout(buttons)
        self.status = QLabel("Ready", self)
        layout.addWidget(self.status)

    def serialize(self):
        return {"values": self.values.text()}

    def deserialize(self, data, hashmap=None, restore_id=True):
        self.values.setText(data.get("values", "[1, 2, 3]"))
        self.node.reset()
        return True


@register_node
class Array(PulseNode):
    icon = icon("nodes_default.png")
    op_title = "Array"
    op_category = "Flow"
    NodeContent_class = ArrayContent

    def __init__(self, scene):
        self.index = -1
        self.current = []
        self.sequence_text = ""
        super().__init__(scene, [("Next", True)], [("Value", True), ("Item Ready", True)])
        self.inputs[0].trigger_callback = self.receive_trigger
        self.timer = QTimer(self.content)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.advance)
        self.sequence_text = self.content.values.text()
        self.grNode.resize(280, 190)
        for socket in self.inputs + self.outputs:
            socket.setSocketPosition()

    def getSocketPosition(self, index, position, num_out_of=1):
        x, _ = super().getSocketPosition(index, position, num_out_of)
        row = index if position == RIGHT_CENTER else 0
        return [x, self.grNode.title_height + self.grNode.edge_padding + 13 + 22 * row]

    def eval_operation(self, sockets_input_data):
        return [self.current, self.pulse]

    def receive_trigger(self, pulse):
        if isinstance(pulse, TriggerPulse) and pulse.stopped:
            self.content.status.setText("Paused. Click Next to resume.")
        elif is_start_signal(pulse):
            self.queue_next()

    def queue_next(self):
        # Wait until all receivers of the previous completion signal finish.
        if not self.timer.isActive():
            self.timer.start(0)

    def update_values(self):
        if self.content.values.text() != self.sequence_text:
            self.reset()
            self.scene.history.storeHistory("Edit Array values", setModified=True)

    def reset(self):
        self.timer.stop()
        self.sequence_text = self.content.values.text()
        self.index = -1
        self.current = []
        self.content.status.setText("Ready")
        self.markDirty()
        self.eval()

    def advance(self):
        if self not in self.scene.nodes:
            return
        self.update_values()
        try:
            values = literal_eval(self.sequence_text)
            if not isinstance(values, (list, tuple)):
                raise ValueError
        except (ValueError, SyntaxError):
            self.content.status.setText("Enter a Python list or tuple.")
            return

        next_index = self.index + 1
        if next_index >= len(values):
            self.content.status.setText("Complete" if values else "Array is empty.")
            if self.current:
                self.current = []
                self.markDirty()
                self.eval()
            return
        self.index = next_index
        self.current = [values[self.index]]
        self.content.status.setText(f"Item {self.index + 1} of {len(values)}")
        self.publish_pulse()
