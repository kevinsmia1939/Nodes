# -*- coding: utf-8 -*-
###################################################################################
#
#  number_div.py
#
#  Copyright (c) 2022 Ronny Scharf-Wildenhain <ronny.scharf08@gmail.com>
#
#  This program is free software; you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation; either version 2 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program; if not, write to the Free Software
#  Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston,
#  MA 02110-1301, USA.
#
#
###################################################################################
import FreeCAD as App
import awkward as ak

from core.nodes_conf import register_node
from core.nodes_default_node import FCNNodeModel

from nodes_locator import icon


def index_leaves(values, leaves):
    """Build a numeric tree that Awkward can broadcast without losing quantities."""
    if isinstance(values, (list, tuple)):
        return [index_leaves(value, leaves) for value in values]
    if values is None:
        return None
    leaves.append(values)
    return len(leaves) - 1


def divide_broadcast(left, right, leaves, dimensionless):
    if left is None or right is None:
        return None
    if isinstance(left, list):
        return [divide_broadcast(a, b, leaves, dimensionless) for a, b in zip(left, right)]
    a, b = leaves[left], leaves[right]
    quantity = App.Units.Quantity
    if not isinstance(a, quantity) and not isinstance(b, quantity):
        return a / b
    a = a if isinstance(a, quantity) else quantity(a)
    b = b if isinstance(b, quantity) else quantity(b)
    result = a / b
    return result.Value if result.Unit == dimensionless else result


@register_node
class Div(FCNNodeModel):

    icon: str = icon("nodes_divide.svg")
    op_title: str = "Div"
    op_category: str = "Number"
    content_label_objname: str = "fcn_node_bg"

    def __init__(self, scene):
        super().__init__(scene=scene,
                         inputs_init_list=[("A", True), ("B", True)],
                         outputs_init_list=[("Out", True)])

    def eval_operation(self, sockets_input_data: list) -> list:
        a_input, b_input = sockets_input_data
        a_input = a_input or [0]
        b_input = b_input or [1]
        leaves = []
        a_indices = index_leaves(a_input, leaves)
        b_indices = index_leaves(b_input, leaves)
        if not any(isinstance(value, App.Units.Quantity) for value in leaves):
            return [(ak.Array(a_input) / ak.Array(b_input)).tolist()]

        left, right = ak.broadcast_arrays(ak.Array(a_indices), ak.Array(b_indices))
        result = divide_broadcast(left.tolist(), right.tolist(), leaves, App.Units.Unit())
        return [result]
