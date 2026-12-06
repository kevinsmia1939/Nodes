import FreeCAD as App
from qtpy.QtCore import QTimer

from core.nodes_default_node import FCNNodeModel


class TriggerPulse:
    """A transient graph value emitted by an explicit action."""

    def __init__(self, stopped=False):
        self.stopped = stopped


def is_start_signal(value):
    return value is True or (isinstance(value, TriggerPulse) and not value.stopped)


def publish_pulse(node, output, stopped=False):
    pulse = TriggerPulse(stopped)
    node.pulse.append(pulse)
    try:
        # Apply data outputs before notifying control-flow consumers.
        node.markDirty()
        node.eval()
        node.emit_trigger(output, pulse)
    finally:
        # Cached signal values must never replay on a graph refresh or load.
        node.pulse.clear()


class PulseNode(FCNNodeModel):
    def __init__(self, scene, inputs, outputs):
        self.pulse = []
        super().__init__(scene, inputs_init_list=inputs, outputs_init_list=outputs)
        self.outputs[-1].is_trigger_output = True

    def publish_pulse(self, stopped=False):
        publish_pulse(self, self.outputs[-1], stopped)

    def eval_operation(self, sockets_input_data):
        return [self.pulse]


class ActionNode(PulseNode):
    active_action = None

    def __init__(self, scene):
        self.running = False
        super().__init__(scene, [("Trigger", False)], [("Finished", True)])
        self.inputs[0].trigger_callback = self.receive_trigger

    def getSocketPosition(self, index, position, num_out_of=1):
        x, _ = super().getSocketPosition(index, position, num_out_of)
        return [x, self.grNode.title_height + self.grNode.edge_padding + 13]

    def receive_trigger(self, pulse):
        if is_start_signal(pulse):
            self.request_run()

    def request_run(self):
        if self.running:
            return
        self.running = True
        document = App.ActiveDocument
        QTimer.singleShot(0, lambda: self.run_pending(document))

    def run_pending(self, document):
        try:
            if self not in self.scene.nodes:
                return
            if App.ActiveDocument != document:
                self.show_status("Active document changed. Trigger again.")
                return
            progress = self.content.progress
            progress.setToolTip("")
            progress.setRange(0, 0)
            if ActionNode.active_action is not None:
                raise RuntimeError("Another Chrono action is already running.")
            ActionNode.active_action = self
            try:
                stopped = self.perform()
            finally:
                ActionNode.active_action = None
            if self in self.scene.nodes:
                self.publish_pulse(stopped=bool(stopped))
        except Exception as exc:
            if self in self.scene.nodes:
                if self.content.progress.maximum() == 0:
                    self.content.progress.setRange(0, 100)
                    self.content.progress.setValue(0)
                self.show_status("Failed. See the tooltip or Report View.", str(exc))
            App.Console.PrintError(f"Nodes {self.op_title}: {exc}\n")
        finally:
            self.running = False

    def update_progress(self, done, total):
        progress = self.content.progress
        maximum = max(1, total)
        if progress.maximum() != maximum:
            progress.setRange(0, maximum)
        progress.setValue(done if total else maximum)
        progress.setToolTip(f"{done} / {total}")

    def show_status(self, message, detail=None):
        self.content.status.setText(message)
        self.content.status.setToolTip(message if detail is None else detail)
