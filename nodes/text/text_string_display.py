from qtpy.QtCore import Qt
from qtpy.QtGui import QTextOption
from qtpy.QtWidgets import QPlainTextEdit

from core.nodes_base_node import FCNNode, FCNNodeContentView
from core.nodes_conf import register_node
from nodes_locator import icon


class StringDisplayContent(FCNNodeContentView):
    def fill_content_layout(self):
        super().fill_content_layout()
        self.display = QPlainTextEdit(self)
        self.display.setReadOnly(True)
        self.display.setPlaceholderText("Connect a value")
        self.display.setFixedHeight(125)
        self.display.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.display.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.layout.addRow(self.display)
        self.display.show()


@register_node
class StringDisplay(FCNNode):
    icon = icon("nodes_default.png")
    op_title = "String Display"
    op_category = "Text"
    content_label_objname = "fcn_node_bg"
    NodeContent_class = StringDisplayContent

    def __init__(self, scene):
        super().__init__(
            scene, inputs_init_list=[(0, "Value", 0, None, True)],
            outputs_init_list=[(0, "Text", 0, None, True, ("str",))], width=260,
        )

    def eval_operation(self, sockets_input_data):
        text = "\n".join(str(value) for value in sockets_input_data[0])
        if self.content.display.toPlainText() != text:
            self.content.display.setPlainText(text)
        return [[text]]
