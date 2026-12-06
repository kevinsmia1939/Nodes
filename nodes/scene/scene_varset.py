from core.nodes_action import is_start_signal, publish_pulse
from core.nodes_conf import register_node
from core.nodes_object_properties import ObjectPropertiesNode
from nodes_locator import icon


@register_node
class VarSet(ObjectPropertiesNode):
    icon = icon("nodes_default.png")
    op_title = "VarSet"
    object_key = "varset"
    trigger_control = True

    def __init__(self, scene):
        self.pulse = []
        self.applying_trigger = False
        super().__init__(scene)

    def receive_trigger(self, pulse):
        if not is_start_signal(pulse) or self.applying_trigger:
            return
        self.applying_trigger = True
        try:
            self.markDirty()
            self.eval()
        finally:
            self.applying_trigger = False

        obj = self.selected_object()
        if obj is None or self.isInvalid() or self.content.status.toolTip():
            return
        if "Invalid" in obj.State or "Error" in obj.State:
            self.show_status("VarSet recompute failed.")
            return
        publish_pulse(self, self.outputs[-1])

    def eval_operation(self, sockets_input_data):
        if self.applying_trigger:
            for name, socket, values in zip(self.properties, self.inputs, sockets_input_data):
                if socket.hasAnyEdge() and not values:
                    outputs = super().eval_operation([])
                    self.show_status(f"{name}: connected input has no value.")
                    return outputs
        elif self.inputs[-1].hasAnyEdge():
            sockets_input_data = []
        return super().eval_operation(sockets_input_data)

    def output_value(self, obj, index):
        if index == len(self.properties):
            return self.pulse
        return super().output_value(obj, index)

    @staticmethod
    def accepts_object(obj):
        return obj.TypeId == "App::VarSet"
