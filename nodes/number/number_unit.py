from math import isfinite

import FreeCAD as App

from core.nodes_base_node import FCNNode
from core.nodes_conf import register_node
from nodes_locator import icon


@register_node
class Unit(FCNNode):
    icon = icon("nodes_number.svg")
    op_title = "Unit"
    op_category = "Number"
    content_label_objname = "fcn_node_bg"

    def __init__(self, scene):
        super().__init__(
            scene,
            inputs_init_list=[
                (0, "Number", 1, "1", False, ("int", "float")),
                (0, "Unit", 1, "mm", False, ("str",)),
            ],
            outputs_init_list=[(0, "Quantity", 0, None, True, ("quantity",))],
            width=220,
        )

    def eval_operation(self, sockets_input_data):
        numbers, units = sockets_input_data
        if not numbers or not units:
            return [[]]
        if len(units) != 1 or not isinstance(units[0], str) or not units[0].strip():
            raise ValueError("Enter one FreeCAD unit, such as mm or m/s.")
        unit = units[0].strip()
        quantities = []
        for value in numbers:
            number = float(value)
            if not isfinite(number):
                raise ValueError("The number must be finite.")
            quantities.append(App.Units.Quantity(f"{number:.17g} {unit}"))
        return [quantities]
