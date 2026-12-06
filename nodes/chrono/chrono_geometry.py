import FreeCAD as App
import Part

from qtpy.QtWidgets import QCheckBox, QLabel

from core.nodes_base_node import FCNNode, FCNNodeContentView
from core.nodes_conf import register_node
from core.nodes_utils import flatten, is_document_folder
from nodes_locator import icon


def input_shapes(values):
    """Read geometry from shapes, document objects and nested folders."""
    seen = set()

    def visit(items):
        for item in items:
            if isinstance(item, (list, tuple)):
                yield from visit(item)
                continue
            if isinstance(item, Part.Shape):
                shape = item
            elif hasattr(item, "Document"):
                if item in seen:
                    continue
                seen.add(item)
                if is_document_folder(item):
                    yield from visit(item.Group)
                    continue
                if not hasattr(item, "Shape"):
                    continue
                shape = Part.getShape(item)
                if not shape.isNull():
                    # getShape includes the object's own placement. Apply any
                    # enclosing Std Part or Body placements to reach world coordinates.
                    parent = item.getParentGeoFeatureGroup()
                    while parent is not None:
                        shape.Placement = parent.Placement * shape.Placement
                        parent = parent.getParentGeoFeatureGroup()
            else:
                continue
            if not shape.isNull():
                yield shape

    yield from visit(values)


@register_node
class BooleanFusion(FCNNode):
    icon = icon("nodes_default.png")
    op_title = "Boolean Fusion"
    op_category = "Boolean"
    content_label_objname = "fcn_node_bg"

    def __init__(self, scene):
        super().__init__(
            scene,
            inputs_init_list=[(0, "Shapes", 0, None, True, ("shape",))],
            outputs_init_list=[(0, "Fusion", 0, None, True, ("shape",))],
            width=180,
        )

    def eval_operation(self, sockets_input_data):
        shapes = [shape for shape in input_shapes(sockets_input_data[0]) if shape.Solids]
        if not shapes:
            return [[]]
        if len(shapes) == 1:
            return [shapes]
        fusion = shapes[0].multiFuse(shapes[1:])
        if fusion.isNull() or not fusion.Solids or not fusion.isValid():
            raise ValueError("Boolean fusion did not produce valid solid geometry.")
        return [[fusion]]


class OrderedBoolean(FCNNode):
    icon = icon("nodes_default.png")
    op_category = "Boolean"
    content_label_objname = "fcn_node_bg"
    first_label = "First object"
    second_label = "Second object"

    def __init__(self, scene):
        super().__init__(
            scene,
            inputs_init_list=[(0, self.first_label, 0, None, False, ("shape",)),
                              (0, self.second_label, 0, None, False, ("shape",))],
            outputs_init_list=[(0, "Shape", 0, None, True, ("shape",))],
            width=205,
        )

    def eval_operation(self, sockets_input_data):
        first, second = [list(input_shapes(values)) for values in sockets_input_data]
        if not first or not second:
            return [[]]
        base = first[0] if len(first) == 1 else Part.makeCompound(first)
        tool = second[0] if len(second) == 1 else Part.makeCompound(second)
        result = self.apply(base, tool)
        if result.isNull() or not result.Vertexes:
            return [[]]
        if not result.isValid():
            raise ValueError(f"{self.op_title} produced invalid geometry.")
        return [[result]]


@register_node
class BooleanCut(OrderedBoolean):
    op_title = "Boolean Cut"
    first_label = "Base"
    second_label = "Tool"

    @staticmethod
    def apply(base, tool):
        return base.cut(tool)


@register_node
class BooleanCommon(OrderedBoolean):
    op_title = "Boolean Common"

    @staticmethod
    def apply(first, second):
        return first.common(second)


@register_node
class BooleanSection(OrderedBoolean):
    op_title = "Boolean Section"

    @staticmethod
    def apply(first, second):
        return first.section(second)


@register_node
class BooleanXOR(OrderedBoolean):
    op_title = "Boolean XOR"

    @staticmethod
    def apply(first, second):
        from BOPTools.SplitAPI import xor
        return xor([first, second])


@register_node
class BooleanFragments(OrderedBoolean):
    op_title = "Boolean Fragments"

    @staticmethod
    def apply(first, second):
        from BOPTools.SplitAPI import booleanFragments
        return booleanFragments([first, second], "Standard")


@register_node
class BooleanSlice(OrderedBoolean):
    op_title = "Boolean Slice"
    first_label = "Base"
    second_label = "Tool"

    @staticmethod
    def apply(base, tool):
        from BOPTools.SplitAPI import slice as slice_shape
        return slice_shape(base, [tool], "Standard")


class VolumeContent(FCNNodeContentView):
    def fill_content_layout(self):
        super().fill_content_layout()
        self.volume = QLabel("—", self)
        self.layout.addRow(self.volume)
        self.volume.show()
        self.empty_as_zero = QCheckBox("Empty volume = 0", self)
        self.empty_as_zero.toggled.connect(self.node.onInputChanged)
        self.layout.addRow(self.empty_as_zero)
        self.empty_as_zero.show()

    def serialize(self):
        data = super().serialize()
        data["empty_as_zero"] = self.empty_as_zero.isChecked()
        return data

    def deserialize(self, data, hashmap=None, restore_id=True):
        result = super().deserialize(data, hashmap, restore_id)
        self.empty_as_zero.setChecked(data.get("empty_as_zero", False))
        return result


@register_node
class ShapeVolume(FCNNode):
    icon = icon("nodes_default.png")
    op_title = "Shape Volume"
    op_category = "Chrono"
    content_label_objname = "fcn_node_bg"
    NodeContent_class = VolumeContent

    def __init__(self, scene):
        super().__init__(
            scene,
            inputs_init_list=[(0, "Shape", 0, None, False, ("shape",))],
            outputs_init_list=[
                (0, "mm³", 0, None, True, ("float",)),
                (0, "Volume with unit", 0, None, True, ("quantity",)),
            ],
            width=215,
        )

    def eval_operation(self, sockets_input_data):
        self.content.volume.setText("—")
        shapes = list(flatten(sockets_input_data[0]))
        if not shapes:
            if not (self.content.empty_as_zero.isChecked() and self.inputs[0].hasAnyEdge()):
                return [[], []]
            volume = 0.0
        elif len(shapes) == 1:
            volume = shapes[0].Volume
        else:
            raise ValueError("Shape Volume expects one shape. Fuse multiple shapes first.")
        self.content.volume.setText(f"{volume:.9g} mm³")
        return [[volume], [App.Units.Quantity(volume, App.Units.Unit("mm^3"))]]
