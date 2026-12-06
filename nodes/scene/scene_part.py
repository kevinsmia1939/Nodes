import Part as PartModule

from core.nodes_conf import register_node
from core.nodes_object_properties import ObjectPropertiesNode
from nodes_locator import icon


@register_node
class Part(ObjectPropertiesNode):
    icon = icon("nodes_default.png")
    op_title = "Part"
    object_key = "part"
    geometry_output = True
    excluded_properties = ObjectPropertiesNode.excluded_properties | {
        "AttacherEngine", "Color", "Group", "Id", "License", "LicenseURL",
        "Material", "Meta", "Proxy", "Shape", "ShapeMaterial", "Type", "Uid",
    }

    @staticmethod
    def accepts_object(obj):
        return obj.TypeId == "App::Part" or (
            obj.TypeId.startswith("Part::") and obj.isDerivedFrom("Part::Feature")
            and not obj.isDerivedFrom("PartDesign::Feature")
        )

    def output_value(self, obj, index):
        if obj is None:
            return []
        shape = PartModule.getShape(obj)
        return [] if shape.isNull() else [shape]
