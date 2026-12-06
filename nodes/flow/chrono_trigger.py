from qtpy.QtWidgets import QPushButton, QVBoxLayout

from core.nodes_action import PulseNode
from core.nodes_conf import register_node
from core.nodes_default_node import FCNNodeContentView
from nodes_locator import icon


class TriggerContent(FCNNodeContentView):
    def initUI(self):
        super().initUI()
        layout = QVBoxLayout(self)
        self.button = QPushButton("Trigger", self)
        self.button.clicked.connect(self.node.publish_pulse)
        layout.addWidget(self.button)


@register_node
class Trigger(PulseNode):
    icon = icon("nodes_default.png")
    op_title = "Trigger"
    op_category = "Flow"
    NodeContent_class = TriggerContent

    def __init__(self, scene):
        super().__init__(scene, [], [("Trigger", True)])
        self.grNode.resize(135, 85)
        self.outputs[0].setSocketPosition()
