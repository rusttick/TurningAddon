"""Advisory 2D stock calculated only from already-generated turning paths."""

import math
from typing import ClassVar

import FreeCAD
import Path.Main.Stock as PathStock

from liblathe.base.segmentgroup import StockPreview

from PathTurnSimulation.dexel.motion import thread_rings

from protolathe.stock import Stock, convex_pieces, is_convex, outside, shrunk

from . import PathTurnAddonHelpers as helpers
from .PathTurnToolBit import post_from_parameters


_outlines = {}  # the outline of each stock body last asked for, with the shape it was taken from
RUB = 0.3  # mm: a rapid may come this near, or rub this deep along a wall the tool has just cut: see rapids_through
GRAZE = 0.02  # mm: what a rapid takes off, less than this deep along its length, is the arithmetic's, not material
KEPT = 24  # stocks kept from one request to the next: an operation's start is the one before it's, cut once more


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def insert_polygon(segments, tolerance=0.005):
    points = []
    for edge in segments:
        if not edge.bulge:
            points.append((edge.start.X, edge.start.Z))
            continue
        centre = edge.getCentrePoint()
        radius = edge.getRadius()
        angle = math.atan2(edge.start.Z - centre.Z, edge.start.X - centre.X)
        sweep = -4 * math.atan(edge.bulge)
        step = 2 * math.acos(max(-1, 1 - tolerance / radius))
        count = max(1, math.ceil(abs(sweep) / step))
        for i in range(count):
            a = angle + sweep * i / count
            points.append((centre.X + radius * math.cos(a), centre.Z + radius * math.sin(a)))
    return points


def shape_outline(shape):
    """The closed outline of any valid body in the section plane, as (radius, z) points.

    A body turned about the spindle gives its own section, holes and steps included, with curves as chords.
    Any other gives what the lathe meets as it spins: the envelope of its outside, filled in to the axis.
    """
    from .PathTurnSection import SectionError, turned_outline

    try:
        return turned_outline(shape)
    except SectionError:
        pass
    try:
        outline = helpers.getPartOutline((shape,))
    except (RuntimeError, ValueError) as error:
        raise ValueError(translate("the stock's outline cannot be worked out ({error}).").format(error=error)) from error
    vertices = insert_polygon(outline)
    start, end = outline[0].start, outline[-1].end
    if not end.isSame(start):
        vertices.extend(((end.X, end.Z), (0, end.Z), (0, start.Z)))
    # The envelope is drawn a little outside the body all round. Its two ends are known exactly: they are the body's.
    box = shape.optimalBoundingBox(False, False)
    return [(x, min(max(z, box.ZMin), box.ZMax)) for x, z in vertices]


def stock_polygon(stock):
    """The outline of a job's stock, which may be any valid body."""
    if getattr(stock, "StockType", None) == "CreateCylinder" and stock.Axis == "Z":
        axis = stock.Placement.Rotation.multVec(FreeCAD.Vector(0, 0, 1))
        if abs(axis.x) < 1e-12 and abs(axis.y) < 1e-12:
            origin = stock.Placement.Base
            radius = stock.Radius.Value + math.hypot(origin.x, origin.y)
            end_z = origin.z + axis.z * stock.Height.Value
            zmin, zmax = sorted((origin.z, end_z))
            return [(0, zmin), (radius, zmin), (radius, zmax), (0, zmax)]
    if isinstance(getattr(stock, "Proxy", None), PathStock.StockFromBase):
        # FreeCAD's own box round the model, with its allowances. No lathe turns that box: it stands for the bar
        # that fits it, and the operations have always taken its width for the bar's diameter.
        box = stock.Shape.optimalBoundingBox(False, False)
        radius = min(box.XLength, box.YLength) / 2
        return [(0, box.ZMin), (radius, box.ZMin), (radius, box.ZMax), (0, box.ZMax)]
    shape, name = stock.Shape, (stock.Document.Name, stock.Name)
    kept = _outlines.get(name)
    if kept is None or not kept[0].isSame(shape):  # the same shape until the stock is computed again
        kept = _outlines[name] = (shape, shape_outline(shape))
    return list(kept[1])


def start_stock(vertices):
    """LibLathe's stock, started from any outline.

    It is built from one convex outline and holds any shape after that. So it starts as the outline's
    bounding box, and the pieces of the box outside the outline are cut off before anything else is.
    """
    box, pieces = outside(vertices)
    stock = StockPreview(box)
    for piece in pieces:
        stock.remove_feeds(piece, [(0.0, 0.0, 0.0, 0.0)])  # a move that goes nowhere removes the piece itself
    return stock


def feeds(commands, sign):
    previous = None
    result = []
    for command in commands:
        name, params = command.Name, command.Parameters
        if name in ("G18", "G21", "G90", "G94"):
            continue
        if name in ("G17", "G19", "G20", "G91", "G92", "G92.1"):
            raise ValueError("Stock guide requires absolute millimetre X/Z coordinates")
        if not any(axis in params for axis in ("X", "Y", "Z", "I", "J", "K")):
            continue
        if name not in ("G0", "G00", "G1", "G01") or params.get("Y", 0):
            raise ValueError("Stock guide supports straight X/Z turning moves only")
        if previous is None and not all(axis in params for axis in ("X", "Z")):
            raise ValueError("Stock guide requires a known starting X/Z position")
        current = (sign * params.get("X", previous[0] / sign if previous else 0),
                   params.get("Z", previous[1] if previous else 0))
        if previous is not None and name in ("G1", "G01"):
            result.append((*previous, *current))
        previous = current
    return result


def thread_moves(operation, moves):
    """A thread's passes as rings, as the simulator cuts them: the insert stays put at each."""
    pitch, end = operation.Pitch.Value, operation.Proxy.stroke(operation)[1]  # where the tip stops
    return [(*ring, *ring) for x0, z0, x1, z1 in moves for ring in thread_rings((x0, z0), (x1, z1), pitch, end)]


def tool_polygon(operation):
    """An operation's insert as the stock is cut with it: its outline about the point the path is for."""
    tool = operation.ToolController.Tool
    if getattr(operation.Proxy, "centreline_drilling", False):
        from .PathTurnDrill import getDrill

        return 1, insert_polygon(getDrill(tool).get_segmentgroup().getSegments())
    sign = -1 if post_from_parameters({"ToolPost": tool.ToolPost}) == "Rear" else 1
    return sign, [(sign * x, z) for x, z in insert_polygon(helpers.getToolSegments(tool.Shape))]


def tool_pieces(polygon, rub=0.0):
    """A tool's outline as the engine takes it: convex pieces, cut with one after the other along the same move.

    An outline that bulges outward all round is its own one piece. With `rub`, every piece is drawn that much
    smaller on the sides that are the outline's own, and one of which nothing is left is left out.
    """
    if is_convex(polygon):
        return [shrunk(polygon, rub) if rub else list(polygon)]
    try:
        pieces = convex_pieces(polygon)
    except ValueError as error:
        raise ValueError(translate("the tool's outline cannot be cut with ({error}).").format(error=error)) from error
    if not rub:
        return [piece for piece, _ in pieces]
    return [smaller for piece, own in pieces if (smaller := shrunk(piece, rub, own))]


def cutting_moves(operation, sign):
    """The feeds of an operation's path as the stock is cut with them; a thread's as rings."""
    moves = feeds(list(operation.Path.Commands), sign)
    if getattr(operation.Proxy, "feed_is_pitch", False):
        moves = thread_moves(operation, moves)
    return moves


def hole_by_hand(operation):
    """The hole an operation says is there though no operation made it, as a piece to take off the stock, or None.

    Roughing a bore with Radial Min set starts from a hole of that radius, drilled by hand: see PathTurnRough.py.
    """
    declared = getattr(operation.Proxy, "hole_by_hand", None)
    hole = declared(operation) if declared else None
    if hole is None:
        return None
    radius, back, front = hole
    return [(0.0, back), (radius, back), (radius, front), (0.0, front)]


def cuts(operation):
    """What an operation takes off the stock, as (name, insert, moves) to cut it with, in order."""
    found = []
    hole = hole_by_hand(operation)
    if hole is not None:
        found.append((operation.Name + " hole", hole, [(0.0, 0.0, 0.0, 0.0)]))
    if operation.Path.Commands:
        sign, polygon = tool_polygon(operation)
        moves, pieces = cutting_moves(operation, sign), tool_pieces(polygon)
        found += [(operation.Name if len(pieces) == 1 else f"{operation.Name} piece {number}", piece, moves)
                  for number, piece in enumerate(pieces)]
    return found


def earlier_operations(obj, job=None):
    """The turning operations before this one in its job that are active: the ones whose cuts it starts from."""
    from .PathTurnBase import ObjectOp
    from PathScripts import PathUtils

    job = job or PathUtils.findParentJob(obj)
    found = []
    for operation in job.Operations.Group if job is not None else ():
        if operation == obj:
            return found
        if getattr(operation, "Active", True) and isinstance(getattr(operation, "Proxy", None), ObjectOp):
            found.append(operation)
    return []  # not in the job: it starts from the job's stock


class StockBefore:
    """The stock an operation starts from: what the job's stock is after the operations before it.

    `material` answers a planner's questions; `preview` is LibLathe's own, for cutting on.
    """

    _kept: ClassVar[dict] = {}  # the last stocks worked out, by what they were worked out from

    def __init__(self, obj, job=None):
        from PathScripts import PathUtils

        job = job or PathUtils.findParentJob(obj)
        if job is None or not getattr(job, "Stock", None):
            raise ValueError(translate("The operation has no job with a stock."))
        try:
            vertices = stock_polygon(job.Stock)
            key = [tuple(vertices)]
            preview = self._kept.get(tuple(key)) or start_stock(vertices)
            self._kept[tuple(key)] = preview
            for operation in earlier_operations(obj, job):
                if not operation.Path.Commands:
                    raise ValueError(translate(
                        "{earlier}, which comes before it in the job, has no path. Clear its error, or switch it "
                        "off.").format(earlier=operation.Label))
                for cut in cuts(operation):
                    preview = self._cut(preview, key, cut)
            hole = hole_by_hand(obj)  # this operation's own: it is there before the operation starts
            if hole is not None:
                preview = self._cut(preview, key, (obj.Name + " hole", hole, [(0.0, 0.0, 0.0, 0.0)]))
        except ValueError as error:
            raise ValueError(translate("The stock this operation starts from cannot be worked out: {error}").format(
                error=error)) from error
        while len(self._kept) > KEPT:
            self._kept.pop(next(iter(self._kept)))
        self.preview = preview.copy()
        self._material = None

    @classmethod
    def _cut(cls, preview, key, cut):
        """The stock after one more cut; kept, because the next operation starts with the same ones."""
        name, polygon, moves = cut
        key.append((name, tuple(polygon), tuple(moves)))
        after = cls._kept.get(tuple(key))
        if after is None:
            after = preview.copy()
            after.remove_feeds(polygon, moves)
            cls._kept[tuple(key)] = after
        return after

    @property
    def material(self):
        if self._material is None:
            self._material = Stock(self.preview.polygons())
        return self._material

    def rapids_through(self, operation, commands):
        """The rapid moves of an operation's path that go through material: (start, end, area lost), mm.

        The stock is cut with the path's feeds as they come, so a rapid is held against what is there when it
        is made. Only the insert is known: a holder or a bar is not.

        A rapid is tried with the insert drawn `RUB` smaller all round. An insert leaves the wall at the end of a
        cut leaning by its end clearance, a few degrees, and going straight out it rubs that wall: by a tenth of a
        millimetre at the top of a cut 2 mm deep. That is not what this looks for.
        """
        sign, polygon = tool_polygon(operation)
        pieces, smaller = tool_pieces(polygon), tool_pieces(polygon, RUB)
        thread = getattr(operation.Proxy, "feed_is_pitch", False)
        stock, found, fed, at = self.preview.copy(), [], [], None
        for command in commands:
            name, values = command.Name, command.Parameters
            if name not in ("G0", "G00", "G1", "G01") or not any(axis in values for axis in ("X", "Z")):
                continue
            to = (sign * values.get("X", at[0] / sign if at else 0.0), values.get("Z", at[1] if at else 0.0))
            if at is not None and to != at:
                if name in ("G1", "G01"):
                    fed.append((*at, *to))
                else:
                    if fed:
                        for piece in pieces:
                            stock.remove_feeds(piece, thread_moves(operation, fed) if thread else fed)
                        fed = []
                    after = stock.copy()
                    for piece in smaller:
                        after.remove_feeds(piece, [(*at, *to)])
                    lost = stock.area - after.area
                    if lost > GRAZE * (1.0 + math.hypot(to[0] - at[0], to[1] - at[1])):
                        found.append(((at[0] / sign, at[1]), (to[0] / sign, to[1]), lost))
            at = to
        return found


class StockGuide:
    def __init__(self):
        self.key = None
        self.stock = None
        self.complete = False

    def calculate(self, obj, *, path_current=True):
        """Return the stock after obj when its path is current, otherwise the stock before it.

        The caller decides whether obj's path is current: opening the task panel
        reassigns obj's expression-bound properties, touching it with a valid path.
        """
        from .PathTurnBase import ObjectOp
        from PathScripts import PathUtils

        job = PathUtils.findParentJob(obj)
        if job is None:
            raise ValueError("Stock guide requires a parent CAM job")
        operations = list(job.Operations.Group)
        if obj not in operations:
            raise ValueError("Stock guide cannot resolve operation order")
        if "Touched" in job.Stock.State:
            raise ValueError("Stock guide is stale; recompute the stock first")
        vertices = stock_polygon(job.Stock)
        records = []
        complete = False
        for operation in operations[:operations.index(obj) + 1]:
            current = operation == obj
            if not getattr(operation, "Active", True):
                continue
            if not isinstance(getattr(operation, "Proxy", None), ObjectOp):
                raise ValueError("Stock guide cannot model preceding non-turning operations")
            if not getattr(operation.Proxy, "supports_stock_guide", True):
                raise ValueError("Stock guide does not support this operation")
            commands = list(operation.Path.Commands)
            if current and not (path_current and commands):
                break
            if not current and "Touched" in operation.State:
                raise ValueError("Stock guide is stale; apply/recompute the operations first")
            if not commands:
                raise ValueError("Stock guide requires a valid path for every preceding operation")
            tool = operation.ToolController.Tool
            if "Touched" in tool.State or "Touched" in operation.ToolController.State:
                raise ValueError("Stock guide is stale; recompute the tool and operations first")
            sign, polygon = tool_polygon(operation)
            moves = cutting_moves(operation, sign)
            if not moves:
                raise ValueError("Stock guide found no generated cutting feeds")
            hole = hole_by_hand(operation)
            if hole is not None:
                records.append((operation.Name + " hole", hole, [(0.0, 0.0, 0.0, 0.0)]))
            records += [(operation.Name, piece, moves) for piece in tool_pieces(polygon)]
            complete = current
        key = (tuple(vertices), tuple((name, tuple(tool), tuple(moves)) for name, tool, moves in records), complete)
        if key == self.key:
            return self.stock, self.complete
        try:
            stock = start_stock(vertices)
        except ValueError as error:
            raise ValueError(f"Invalid stock outline: {error}") from error
        for name, tool, moves in records:
            try:
                stock.remove_feeds(tool, moves)
            except ValueError as error:
                raise ValueError(f"Invalid tool or cutting moves for {name}: {error}") from error
        area = math.fsum((x0 * z1 - x1 * z0) / 2 for x0, z0, x1, z1 in stock.edges())
        if not math.isclose(area, stock.area, rel_tol=1e-7, abs_tol=1e-7):
            raise ValueError("Stock guide boundary is numerically unresolved")
        self.key, self.stock, self.complete = key, stock, complete
        return stock, complete
