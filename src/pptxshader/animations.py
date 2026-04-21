"""PowerPoint animation XML helpers.

python-pptx doesn't support animations natively, so we inject Open XML
animation elements directly into the slide XML.
"""

from __future__ import annotations
from lxml import etree

# PowerPoint Open XML namespaces
NSMAP = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
}


def _ns(prefix: str, tag: str) -> str:
    """Create a fully qualified XML tag name."""
    return f"{{{NSMAP[prefix]}}}{tag}"


def _make_ctn(delay_ms: int = 0, dur_ms: int = 500) -> etree._Element:
    """Create a common time node (<p:cTn>) element."""
    ctn = etree.SubElement(etree.Element("dummy"), _ns("p", "cTn"))
    ctn.set("id", "2")
    ctn.set("dur", str(dur_ms))
    ctn.set("fill", "hold")
    if delay_ms > 0:
        ctn.set("delay", str(delay_ms))
    return ctn


# Effect preset IDs (from OOXML spec)
EFFECT_PRESETS = {
    "appear":  ("entr", "1"),    # Entrance - Appear
    "fade":    ("entr", "10"),   # Entrance - Fade
    "fly_in":  ("entr", "2"),    # Entrance - Fly In
    "grow":    ("entr", "53"),   # Entrance - Grow & Turn
    "spin":    ("emph", "8"),    # Emphasis - Spin
    "wipe":    ("entr", "22"),   # Entrance - Wipe
}


def build_animation_xml(
    shape_id: int,
    effect: str,
    delay_s: float = 0.0,
    duration_s: float = 0.5,
) -> etree._Element:
    """
    Build an animation <p:anim> element for the given shape and effect.

    Returns an element that can be added to the slide's <p:timing> section.
    """
    if effect not in EFFECT_PRESETS:
        effect = "appear"

    preset_class, preset_id = EFFECT_PRESETS[effect]
    delay_ms = int(delay_s * 1000)
    dur_ms = int(duration_s * 1000)

    # Build the animation node tree
    # <p:par> contains a <p:cTn> with child effect nodes
    par = etree.Element(_ns("p", "par"))
    ctn = etree.SubElement(par, _ns("p", "cTn"))
    ctn.set("id", "0")
    ctn.set("fill", "hold")

    stCondLst = etree.SubElement(ctn, _ns("p", "stCondLst"))
    cond = etree.SubElement(stCondLst, _ns("p", "cond"))
    cond.set("delay", str(delay_ms))

    childTnLst = etree.SubElement(ctn, _ns("p", "childTnLst"))

    # The actual animation effect
    inner_par = etree.SubElement(childTnLst, _ns("p", "par"))
    inner_ctn = etree.SubElement(inner_par, _ns("p", "cTn"))
    inner_ctn.set("id", "0")
    inner_ctn.set("presetID", preset_id)
    inner_ctn.set("presetClass", preset_class)
    inner_ctn.set("presetSubtype", "0")
    inner_ctn.set("fill", "hold")
    inner_ctn.set("nodeType", "clickEffect")

    stCondLst2 = etree.SubElement(inner_ctn, _ns("p", "stCondLst"))
    cond2 = etree.SubElement(stCondLst2, _ns("p", "cond"))
    cond2.set("delay", "0")

    childTnLst2 = etree.SubElement(inner_ctn, _ns("p", "childTnLst"))

    if effect == "appear":
        # Simple set effect for appear
        s = etree.SubElement(childTnLst2, _ns("p", "set"))
        s_ctn = etree.SubElement(s, _ns("p", "cBhvr"))
        s_ctn_inner = etree.SubElement(s_ctn, _ns("p", "cTn"))
        s_ctn_inner.set("id", "0")
        s_ctn_inner.set("dur", "1")
        s_ctn_inner.set("fill", "hold")

        stCondLst3 = etree.SubElement(s_ctn_inner, _ns("p", "stCondLst"))
        cond3 = etree.SubElement(stCondLst3, _ns("p", "cond"))
        cond3.set("delay", "0")

        tgtEl = etree.SubElement(s_ctn, _ns("p", "tgtEl"))
        spTgt = etree.SubElement(tgtEl, _ns("p", "spTgt"))
        spTgt.set("spid", str(shape_id))

        to_el = etree.SubElement(s, _ns("p", "to"))
        str_val = etree.SubElement(to_el, _ns("p", "strVal"))
        str_val.set("val", "visible")
    else:
        # Fade/fly/grow/spin/wipe use animEffect
        anim_effect = etree.SubElement(childTnLst2, _ns("p", "animEffect"))
        anim_effect.set("transition", "in")
        anim_effect.set("filter", _get_filter(effect))

        cBhvr = etree.SubElement(anim_effect, _ns("p", "cBhvr"))
        cBhvr_ctn = etree.SubElement(cBhvr, _ns("p", "cTn"))
        cBhvr_ctn.set("id", "0")
        cBhvr_ctn.set("dur", str(dur_ms))

        tgtEl = etree.SubElement(cBhvr, _ns("p", "tgtEl"))
        spTgt = etree.SubElement(tgtEl, _ns("p", "spTgt"))
        spTgt.set("spid", str(shape_id))

    return par


def _get_filter(effect: str) -> str:
    """Get the animation filter string for an effect type."""
    filters = {
        "fade": "fade",
        "fly_in": "slide(fromBottom)",
        "grow": "wheel(1)",
        "spin": "wheel(1)",
        "wipe": "wipe(down)",
    }
    return filters.get(effect, "fade")


def inject_animations(
    slide_element: etree._Element,
    animations: list[tuple[int, str, float, float]],
) -> None:
    """
    Inject animation XML into a slide's XML tree.

    animations: list of (shape_id, effect, delay_s, duration_s)
    """
    if not animations:
        return

    # Find or create <p:timing>
    timing = slide_element.find(_ns("p", "timing"))
    if timing is None:
        timing = etree.SubElement(slide_element, _ns("p", "timing"))

    # Create <p:tnLst> → <p:par> → <p:cTn> → <p:childTnLst>
    tnLst = etree.SubElement(timing, _ns("p", "tnLst"))
    root_par = etree.SubElement(tnLst, _ns("p", "par"))
    root_ctn = etree.SubElement(root_par, _ns("p", "cTn"))
    root_ctn.set("id", "1")
    root_ctn.set("dur", "indefinite")
    root_ctn.set("restart", "never")
    root_ctn.set("nodeType", "tmRoot")

    childTnLst = etree.SubElement(root_ctn, _ns("p", "childTnLst"))

    # Build a sequence container
    seq = etree.SubElement(childTnLst, _ns("p", "seq"))
    seq.set("concurrent", "1")
    seq.set("nextAc", "seek")
    seq_ctn = etree.SubElement(seq, _ns("p", "cTn"))
    seq_ctn.set("id", "2")
    seq_ctn.set("dur", "indefinite")
    seq_ctn.set("nodeType", "mainSeq")
    seq_childTnLst = etree.SubElement(seq_ctn, _ns("p", "childTnLst"))

    for shape_id, effect, delay_s, duration_s in animations:
        anim_par = build_animation_xml(shape_id, effect, delay_s, duration_s)
        seq_childTnLst.append(anim_par)
