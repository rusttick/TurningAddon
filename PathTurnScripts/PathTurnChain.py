# SPDX-License-Identifier: LGPL-2.0-or-later
"""Which stock an operation was computed from, and telling the operations after it when its cut changes.

The stock one operation leaves is the stock the next one starts from. FreeCAD knows nothing of that: it
recomputes an operation when its own settings change, not when an earlier one's cut does. So every turning
operation keeps two marks. `TurnCut` names its cut, and gets a new name whenever its path or its tool changes.
`TurnStockFrom` holds what it started from: the job's stock and the names of the cuts before it. An operation
whose cut changes touches the ones after it, so they are computed again, and the post refuses any whose marks
no longer fit the job.
"""

import hashlib
import json
import uuid

import FreeCAD
from PathScripts import PathUtils

CUT = "TurnCut"
STOCK_FROM = "TurnStockFrom"
SAME = 1e-5  # mm: a path saved and opened again comes back rounded; this near is the same path
HIDDEN = 4  # App::Prop_Hidden


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def _ensure(obj):
    for name, tip in ((CUT, "Names this operation's cut; it changes when the path or the tool does"),
                      (STOCK_FROM, "The stock and the earlier cuts this operation was computed from")):
        if not hasattr(obj, name):
            obj.addProperty("App::PropertyString", name, "Turn Path", FreeCAD.Qt.translate("TurnPath", tip), HIDDEN)
            obj.setEditorMode(name, 2)


def _moves(obj):
    return [(command.Name, dict(command.Parameters)) for command in obj.Path.Commands]


def _same(before, after):
    if len(before) != len(after):
        return False
    for (name, values), (other, others) in zip(before, after, strict=True):
        if name != other or values.keys() != others.keys():
            return False
        if any(abs(values[key] - others[key]) > SAME for key in values):
            return False
    return True


def _digest(numbers):
    return hashlib.sha1(",".join(f"{number:.4f}" for number in numbers).encode()).hexdigest()[:12]


def _tool_mark(obj):
    """The insert as the stock is cut with it, in a word. Empty for an operation that has no usable tool."""
    from .PathTurnStockPreview import tool_polygon

    try:
        _, polygon = tool_polygon(obj)
    except (AttributeError, KeyError, RuntimeError, TypeError, ValueError):  # the operation says what is wrong with its tool
        return ""
    pitch = getattr(obj, "Pitch", None) if getattr(obj.Proxy, "feed_is_pitch", False) else None
    return _digest([value for corner in polygon for value in corner] + ([pitch.Value] if pitch is not None else []))


def stock_mark(job):
    """The job's stock in a word: its outline's corners."""
    from .PathTurnStockPreview import stock_polygon

    return _digest([value for corner in stock_polygon(job.Stock) for value in corner])


def rests_on(obj, job=None):
    """What an operation's starting stock rests on now: the job's stock, and the cuts before it in the job."""
    from .PathTurnStockPreview import earlier_operations

    job = job or PathUtils.findParentJob(obj)
    if job is None or not getattr(job, "Stock", None):
        return ""
    try:
        stock = stock_mark(job)
    except (AttributeError, RuntimeError, TypeError, ValueError):  # no outline: the operation that asks for it says so
        stock = ""
    return json.dumps({"stock": stock, "cuts": [[earlier.Name, getattr(earlier, CUT, "").split(" ")[0]]
                                                for earlier in earlier_operations(obj, job)]})


def later_operations(obj, job=None):
    """The turning operations after this one in its job."""
    from .PathTurnBase import ObjectOp

    job = job or PathUtils.findParentJob(obj)
    operations = list(job.Operations.Group) if job is not None else []
    if obj not in operations:
        return []
    return [other for other in operations[operations.index(obj) + 1:] if isinstance(getattr(other, "Proxy", None), ObjectOp)]


def begin(obj):
    """Before an operation is computed: its path as it is, and what its stock rests on."""
    return _moves(obj), rests_on(obj)


def end(obj, begun):
    """After an operation is computed: keep its marks, and touch the operations after it if its cut changed."""
    before, rested = begun
    _ensure(obj)
    after, tool = _moves(obj), _tool_mark(obj)
    name, _, had = getattr(obj, CUT).partition(" ")
    changed = not (name and had == tool and _same(before, after))
    if changed:
        setattr(obj, CUT, f"{uuid.uuid4().hex[:12]} {tool}")
    started = rested if after and getattr(obj, "Active", True) else ""
    if getattr(obj, STOCK_FROM) != started:
        setattr(obj, STOCK_FROM, started)
    if changed and not getattr(obj.Document, "Restoring", False):
        for other in later_operations(obj):
            other.touch()


def out_of_date(obj, job=None):
    """Why an operation's path no longer fits the job, in a sentence; empty when it does.

    Its stock was something else when it was computed: the job's stock has changed, or an operation before it
    was changed, moved, added, removed or switched on or off.
    """
    started = getattr(obj, STOCK_FROM, "")
    if not started:
        return translate("{label} was computed before operations kept track of the stock they start from.").format(
            label=obj.Label)
    now = rests_on(obj, job)
    if started == now:
        return ""
    was, now = json.loads(started), json.loads(now)
    if was["stock"] != now["stock"]:
        return translate("the job's stock has changed since {label} was computed.").format(label=obj.Label)
    document = obj.Document
    known = dict(map(tuple, was["cuts"]))
    for name, cut in now["cuts"]:
        if known.get(name) != cut:
            earlier = document.getObject(name)
            return (translate("{earlier}, which comes before {label} in the job, has changed since {label} was computed.")
                    if name in known else
                    translate("{earlier} was put before {label} in the job after {label} was computed.")).format(
                        earlier=earlier.Label if earlier else name, label=obj.Label)
    return translate("the operations before {label} in the job are not the ones it was computed after.").format(
        label=obj.Label)


class _Watcher:
    """Touches the operations that a change in a job leaves out of date, so the next recompute takes them.

    An operation moved, added or removed changes the list of a job's operations; a stock resized changes its
    shape. Neither touches the operations whose stock that changes.
    """

    def slotChangedObject(self, obj, prop):
        if prop not in ("Group", "Shape") or getattr(obj.Document, "Restoring", False):
            return
        link = "Operations" if prop == "Group" else "Stock"
        for job in obj.InList:
            if getattr(job, link, None) == obj:
                touch_out_of_date(job)


def touch_out_of_date(job):
    """Touch the job's active turning operations whose path no longer fits it. True when there were any."""
    from .PathTurnBase import ObjectOp

    found = False
    for operation in getattr(getattr(job, "Operations", None), "Group", None) or ():
        if (isinstance(getattr(operation, "Proxy", None), ObjectOp) and getattr(operation, "Active", True)
                and getattr(operation, STOCK_FROM, "") and out_of_date(operation, job)):
            operation.touch()
            found = True
    return found


def watch():
    """Start watching every document, once."""
    if not getattr(FreeCAD, "_turning_chain_watcher", None):
        FreeCAD._turning_chain_watcher = _Watcher()
        FreeCAD.addDocumentObserver(FreeCAD._turning_chain_watcher)
