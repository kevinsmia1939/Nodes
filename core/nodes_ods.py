from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


MIME = "application/vnd.oasis.opendocument.spreadsheet"
NAMESPACES = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "manifest": "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0",
}


def tag(prefix, name):
    return f"{{{NAMESPACES[prefix]}}}{name}"


def write_ods(path, headers, rows):
    for prefix, uri in NAMESPACES.items():
        ET.register_namespace(prefix, uri)

    content = ET.Element(tag("office", "document-content"), {tag("office", "version"): "1.2"})
    body = ET.SubElement(content, tag("office", "body"))
    sheet = ET.SubElement(body, tag("office", "spreadsheet"))
    table = ET.SubElement(sheet, tag("table", "table"), {tag("table", "name"): "Sweep results"})
    for values in (headers, *rows):
        row = ET.SubElement(table, tag("table", "table-row"))
        for value in values:
            attributes = {tag("office", "value-type"): "string"}
            if isinstance(value, (int, float)):
                attributes = {tag("office", "value-type"): "float", tag("office", "value"): str(value)}
            cell = ET.SubElement(row, tag("table", "table-cell"), attributes)
            for line in str(value).split("\n"):
                ET.SubElement(cell, tag("text", "p")).text = line

    manifest = ET.Element(tag("manifest", "manifest"), {tag("manifest", "version"): "1.2"})
    for name, media_type in (("/", MIME), ("content.xml", "text/xml")):
        ET.SubElement(manifest, tag("manifest", "file-entry"), {
            tag("manifest", "full-path"): name,
            tag("manifest", "media-type"): media_type,
        })

    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", MIME, compress_type=ZIP_STORED)
        archive.writestr("content.xml", ET.tostring(content, encoding="utf-8", xml_declaration=True))
        archive.writestr("META-INF/manifest.xml",
                         ET.tostring(manifest, encoding="utf-8", xml_declaration=True))
