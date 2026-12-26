"""Read the model family and logical dimensions of the isolated editor copy."""
import re


def parse_status(parts):
    matches = set()
    for part in parts:
        if not isinstance(part,str):
            continue
        m = re.fullmatch(r"\s*((?:GS|GT)[A-Za-z0-9_.*+/-]{2,40})\s*[(（]\s*(\d{2,4})\s*[xX×]\s*(\d{2,4})\s*[）)]\s*", part or "")
        if m and all(0<int(v)<=8192 for v in m.groups()[1:]):
            matches.add(m.groups())
    if len(matches)!=1:
        return {}
    model,w,h = matches.pop()
    return dict(model=model, model_is_family="*" in model, logical_resolution=[int(w),int(h)],
                resolution_source="GT Designer3 状态栏")


def read_display(w):
    import pythoncom
    import layout_gt as gt
    from gt_page_editor import _accessible
    gt.require_private()
    w.guard()
    pythoncom.CoInitialize()
    try:
        texts = []
        for h in gt.children(w.h,"msctls_statusbar32"):
            acc = _accessible(h)
            count = acc.Invoke(-5001,0,pythoncom.DISPATCH_PROPERTYGET,True)
            for n in range(1,min(count,64)+1):
                try:
                    texts.append(acc.Invoke(-5003,0,pythoncom.DISPATCH_PROPERTYGET,True,n))
                except pythoncom.com_error:
                    continue
        return parse_status(texts)
    except (pythoncom.com_error, ValueError, TypeError, OSError):
        return {}
    finally:
        pythoncom.CoUninitialize()


def dimensions(display, preview=None):
    logical = display.get("logical_resolution")
    scale = None
    if logical and preview and logical[0]*preview[1] == logical[1]*preview[0]:
        scale = round(preview[0]/logical[0],6)
    return dict({"model":None,"model_is_family":None,**display, "logical_resolution":logical}, resolution=logical, preview_resolution=preview, preview_scale=scale,
                resolution_verified=bool(logical))

