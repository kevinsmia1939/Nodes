from math import isclose, isfinite

import FreeCAD as App
from qtpy.QtCore import QTimer
from qtpy.QtWidgets import QDoubleSpinBox, QFormLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout

from core.nodes_action import TriggerPulse, is_start_signal
from core.nodes_conf import register_node
from core.nodes_default_node import FCNNodeContentView, FCNNodeModel
from nodes_locator import icon


class RetryContent(FCNNodeContentView):
    def initUI(self):
        super().initUI()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 76, 11, 11)
        form = QFormLayout()
        self.target = QDoubleSpinBox(self)
        self.target.setDecimals(9)
        self.target.setRange(-1e100, 1e100)
        self.attempts = QSpinBox(self)
        self.attempts.setRange(1, 10000)
        self.attempts.setValue(3)
        form.addRow("Retry value", self.target)
        form.addRow("Max attempts", self.attempts)
        layout.addLayout(form)

        self.status = QLabel("Ready", self)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        reset = QPushButton("Reset", self)
        reset.clicked.connect(self.node.reset)
        layout.addWidget(reset)
        self.target.valueChanged.connect(self.mark_modified)
        self.attempts.valueChanged.connect(self.mark_modified)

    def mark_modified(self):
        self.node.scene.has_been_modified = True

    def serialize(self):
        return {"target": self.target.value(), "attempts": self.attempts.value()}

    def deserialize(self, data, hashmap=None, restore_id=True):
        for widget, value in ((self.target, data.get("target", 0.0)),
                              (self.attempts, data.get("attempts", 3))):
            blocked = widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(blocked)
        self.node.reset()
        return True


@register_node
class Retry(FCNNodeModel):
    icon = icon("nodes_default.png")
    op_title = "Retry"
    op_category = "Flow"
    NodeContent_class = RetryContent

    def __init__(self, scene):
        self.measurement = None
        self.attempt = 0
        self.waiting = False
        self.pending_check = None
        super().__init__(scene, [("Start", False), ("Check", False), ("Value", False)],
                         [("Run", True), ("Finished", True)])
        self.inputs[0].trigger_callback = self.start
        self.inputs[1].trigger_callback = self.receive_check
        self.inputs[2].accepts_missing_output = True
        for output in self.outputs:
            output.is_trigger_output = True
        self.check_timer = QTimer(self.content)
        self.check_timer.setSingleShot(True)
        self.check_timer.timeout.connect(self.check)
        self.grNode.resize(325, 245)
        for socket in self.inputs + self.outputs:
            socket.setSocketPosition()

    def getSocketPosition(self, index, position, num_out_of=1):
        x, _ = super().getSocketPosition(index, position, num_out_of)
        return [x, self.grNode.title_height + self.grNode.edge_padding + 13 + 22 * index]

    def eval_operation(self, sockets_input_data):
        values = sockets_input_data[2]
        self.measurement = values[0] if len(values) == 1 else None
        return [[], []]

    def reset(self):
        self.check_timer.stop()
        self.pending_check = None
        self.waiting = False
        self.attempt = 0
        self.content.status.setText("Ready")

    def start(self, pulse):
        if not is_start_signal(pulse) or self.waiting:
            return
        self.attempt = 0
        self.target = self.content.target.value()
        self.max_attempts = self.content.attempts.value()
        self.run_attempt()

    def run_attempt(self):
        self.attempt += 1
        self.waiting = True
        self.content.status.setText(f"Attempt {self.attempt} of {self.max_attempts}")
        self.emit_trigger(self.outputs[0], TriggerPulse())

    def receive_check(self, pulse):
        if self.waiting and not self.check_timer.isActive() and (
                is_start_signal(pulse) or isinstance(pulse, TriggerPulse)):
            self.pending_check = pulse
            # Geometry consumers of Simulation Finished update on this same signal.
            self.check_timer.start(0)

    def check(self):
        if self not in self.scene.nodes or not self.waiting:
            return
        pulse = self.pending_check
        self.pending_check = None
        if isinstance(pulse, TriggerPulse) and pulse.stopped:
            self.finish("Stopped", stopped=True)
            return

        self.measurement = None
        self.markDirty()
        self.eval()
        try:
            value = self.measurement
            value = value.Value if isinstance(value, App.Units.Quantity) else float(value)
            if not isfinite(value):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            self.waiting = False
            self.content.status.setText("No valid result. Sweep paused.")
            return

        matches = isclose(value, self.target, rel_tol=1e-9, abs_tol=1e-9)
        if matches and self.attempt < self.max_attempts:
            self.run_attempt()
        elif matches:
            self.finish(f"Limit reached · {value:.9g} after {self.attempt} attempts")
        else:
            self.finish(f"Accepted · {value:.9g} on attempt {self.attempt}")

    def finish(self, message, stopped=False):
        self.waiting = False
        self.content.status.setText(message)
        self.emit_trigger(self.outputs[1], TriggerPulse(stopped=stopped))
