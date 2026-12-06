from ast import literal_eval

from qtpy.QtCore import QTimer
from qtpy.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from core.nodes_action import PulseNode, TriggerPulse, is_start_signal
from core.nodes_conf import register_node
from core.nodes_default_node import FCNNodeContentView, RIGHT_CENTER
from nodes_locator import icon


class ArrayContent(FCNNodeContentView):
    def initUI(self):
        super().initUI()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 32 + 22 * len(self.node.value_labels), 11, 11)
        form = QFormLayout()
        self.fields = {}
        for key, label, default in self.node.array_fields:
            edit = QLineEdit(default, self)
            edit.editingFinished.connect(self.node.update_values)
            self.fields[key] = edit
            if label:
                form.addRow(label, edit)
            else:
                form.addRow(edit)
        layout.addLayout(form)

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

    @property
    def values(self):
        return self.fields["values"]

    def serialize(self):
        return {key: edit.text() for key, edit in self.fields.items()}

    def deserialize(self, data, hashmap=None, restore_id=True):
        for key, _, default in self.node.array_fields:
            self.fields[key].setText(data.get(key, default))
        self.node.reset()
        return True

    def sequence_text(self):
        return tuple(edit.text() for edit in self.fields.values())


class ArrayStepper(PulseNode):
    icon = icon("nodes_default.png")
    op_category = "Flow"
    NodeContent_class = ArrayContent

    def __init__(self, scene):
        self.index = -1
        self.current = []
        outputs = [(label, True) for label in self.value_labels] + [("Item Ready", True)]
        super().__init__(scene, [("Next", True)], outputs)
        self.inputs[0].trigger_callback = self.receive_trigger
        self.timer = QTimer(self.content)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.advance)
        self.sequence_text = self.content.sequence_text()
        self.grNode.resize(*self.node_size)
        for socket in self.inputs + self.outputs:
            socket.setSocketPosition()

    def getSocketPosition(self, index, position, num_out_of=1):
        x, _ = super().getSocketPosition(index, position, num_out_of)
        row = index if position == RIGHT_CENTER else 0
        return [x, self.grNode.title_height + self.grNode.edge_padding + 13 + 22 * row]

    def eval_operation(self, sockets_input_data):
        values = [[value] for value in self.current] if self.current else [[] for _ in self.value_labels]
        return [*values, self.pulse]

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
        if self.content.sequence_text() != self.sequence_text:
            self.reset()
            self.scene.history.storeHistory(f"Edit {self.op_title} values", setModified=True)

    def reset(self):
        self.timer.stop()
        self.sequence_text = self.content.sequence_text()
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
            sequences = [literal_eval(text) for text in self.sequence_text]
            if not all(isinstance(values, (list, tuple)) for values in sequences):
                raise ValueError
        except (ValueError, SyntaxError):
            self.content.status.setText("Enter Python lists or tuples.")
            return

        next_index = self.index + 1
        total, values = self.values_at(sequences, next_index)
        if not values:
            self.content.status.setText("Complete" if total else "Array is empty.")
            if self.current:
                self.current = []
                self.markDirty()
                self.eval()
            return
        self.index = next_index
        self.current = values
        self.content.status.setText(f"Item {self.index + 1} of {total}")
        self.publish_pulse()


@register_node
class Array(ArrayStepper):
    op_title = "Array"
    value_labels = ("Value",)
    array_fields = (("values", "", "[1, 2, 3]"),)
    node_size = (280, 190)

    @staticmethod
    def values_at(sequences, index):
        values, = sequences
        return len(values), [values[index]] if index < len(values) else []


@register_node
class ArrayGrid(ArrayStepper):
    op_title = "Array Grid"
    value_labels = ("Outer value", "Inner value")
    array_fields = (("outer", "Outer list", "[5, 10, 15]"), ("inner", "Inner list", "[1, 2, 3]"))
    node_size = (300, 240)

    @staticmethod
    def values_at(sequences, index):
        outer, inner = sequences
        total = len(outer) * len(inner)
        if index >= total:
            return total, []
        outer_index, inner_index = divmod(index, len(inner))
        return total, [outer[outer_index], inner[inner_index]]
