"""Parse Android hierarchy dumps and locate nodes in normalized screen coordinates."""
import re
import xml.etree.ElementTree as ET


def parse_screen(raw, x, y, landscape):
    info, _, rest = raw.partition("<hierarchy")
    xml, end, _ = rest.partition("</hierarchy>")
    focus = re.findall(r"^\s*mCurrentFocus=Window\{.*? ([\w.]+)/([\w.$]+)", raw, re.M)
    sizes = re.findall(r"size: (\d+)x(\d+)", info)
    densities = re.findall(r"density: (\d+)", info)
    result = dict(package=focus[0][0] if focus else "", activity=focus[0][1] if focus else "",
                  nodes=[], warning="未识别控件，按截图位置标注")
    if not end or not sizes:
        return result
    width, height = sorted(map(int, sizes[-1]), reverse=landscape)
    if not width or not height:
        return result
    root = ET.fromstring("<hierarchy" + xml + end)
    package = root.find("node")
    if package is None:
        return result
    app = package.get("package", "")
    if (focus and (focus[0] != focus[-1] or (app and app != focus[0][0]))):
        result.update(warning="页面已变化，仅保留截图位置")
        return result
    result.update(package=app or result["package"], size=[width, height],
                  dpi=int(densities[-1]) if densities else None)
    for node in root.iter("node"):
        if node.get("password") == "true":
            node.set("text", "")
            node.set("content-desc", "")
    result["xml"] = ET.tostring(root, encoding="unicode")
    return _locate(result, x, y, root)


def _locate(snapshot, x, y, root=None):
    result = dict(snapshot, nodes=[])
    if not result.get("xml"):
        return result
    if root is None:
        root = ET.fromstring(result["xml"])
    width, height = result["size"]
    result["warning"] = "未识别控件，按截图位置标注"
    hits = []
    for node in root.iter("node"):
        coords = re.findall(r"-?\d+", node.get("bounds", ""))
        if len(coords) != 4:
            continue
        left, top, right, bottom = map(int, coords)
        if left <= x * width < right and top <= y * height < bottom:
            hits.append((node, [left / width, top / height, (right-left) / width, (bottom-top) / height]))
    parents = {child: p for p in root.iter() for child in p}
    if hits:
        # Prefer the deepest hit, then walk only its own ancestors.
        def depth(node):
            n = 0
            while node in parents:
                n += 1
                node = parents[node]
            return n
        rects = dict(hits)
        node = max(rects, key=depth)
        while node in parents:
            if node in rects:
                a = node.attrib
                label = (a.get("resource-id") or a.get("text") or a.get("content-desc")
                         or a.get("class", "控件").split(".")[-1])
                result["nodes"].append(dict(label=label, rect=rects[node], attributes=a))
            node = parents[node]
        result["warning"] = ""
    return result
