# SPDX-License-Identifier: LGPL-2.0-or-later
"""The stock a turning job starts with: a cylinder exactly round the body.

FreeCAD gives every job a box with an allowance, and its own cylinder is drawn round the corners of the
body's bounding box, 1.41 times too large for a round part. Here the cylinder follows the body until somebody
gives it a size of their own: a typed radius stays, and so do a typed length or a moved stock, which belong
together. It is FreeCAD's cylinder stock in every other way, so the job editor shows and edits it as one.
"""

import functools
import math

import FreeCAD
import Path.Main.Job as PathJob
import Path.Main.Stock as PathStock
import Path.Preferences

from PathTurnScripts import PathTurnAddonHelpers
from PathTurnScripts.PathTurnController import is_turning

SAME = 1e-4  # mm: a size this close to the body's is the body's
HIDDEN = 4  # App::Prop_Hidden
ALLOWANCES = ("ExtXneg", "ExtXpos", "ExtYneg", "ExtYpos", "ExtZneg", "ExtZpos")
DEFAULT_ALLOWANCES = (1.0, 3.175)  # mm: FreeCAD's, for metric and for inch units
ONCE = "TurnStockGiven"  # on the job: it has had its round stock, what it has now is somebody's choice


def round_body(models):
    """Radius, length and the middle of the back of the smallest cylinder along Z round the models, or None."""
    shapes = [model.Shape for model in models if hasattr(model, "Shape") and not model.Shape.isNull()]
    if not shapes:
        return None
    box = FreeCAD.BoundBox()
    for shape in shapes:
        box.add(shape.optimalBoundingBox(False, False))  # BoundBox comes from the display mesh
    x, y = box.Center.x, box.Center.y
    if math.hypot(x, y) <= PathTurnAddonHelpers.STOCK_AXIS_TOLERANCE:
        x = y = 0.0
    radius = max([box.XMax - x, box.YMax - y,
                  *(math.hypot(point.X - x, point.Y - y) for shape in shapes for point in shape.Vertexes)])
    return radius, box.ZLength, FreeCAD.Vector(x, y, box.ZMin)


class StockRoundBody(PathStock.StockCreateCylinder):
    """FreeCAD's cylinder stock, sized from the body until it is given a size.

    BodyRadius, BodyHeight and BodyPlace are what the body gave last. A stock that has something else was
    changed by hand; its BodyRadius or BodyHeight is then 0 and it no longer follows. They are properties so that
    undo takes them back along with the size.
    """

    fitting = False

    def __init__(self, obj, base):
        super().__init__(obj)
        self.fitting = True
        obj.addProperty("App::PropertyLink", "Base", "Base", FreeCAD.Qt.translate(
            "PathTurn", "The base object this stock is derived from"))
        for kind, name in (("Float", "BodyRadius"), ("Float", "BodyHeight"), ("Vector", "BodyPlace")):
            obj.addProperty("App::Property" + kind, name, "Stock", FreeCAD.Qt.translate(
                "PathTurn", "What the body gave this stock last; 0 once it has a size of its own"), HIDDEN)
        obj.Base = base
        radius, height, place = round_body(base.Group)
        obj.Radius, obj.Height, obj.Placement = radius, height, FreeCAD.Placement(place, FreeCAD.Rotation())
        obj.BodyRadius, obj.BodyHeight, obj.BodyPlace = radius, height, place
        self.fitting = False

    def execute(self, obj):
        if self.fitting:
            return
        self.fitting = True
        try:
            self.follow(obj)
        finally:
            self.fitting = False
        super().execute(obj)

    @staticmethod
    def follow(obj):
        """Take the body's present size where the stock still has the one the body gave it."""
        body = round_body(obj.Base.Group) if obj.Base and hasattr(obj.Base, "Group") else None
        if body is None:  # a body being replaced is missing for a moment
            return
        radius, height, place = body

        def given(value, last, now):
            return min(abs(value - last), abs(value - now)) <= SAME

        along_z = obj.Axis == "Z"
        if obj.BodyRadius:
            if along_z and given(obj.Radius.Value, obj.BodyRadius, radius):
                obj.Radius = obj.BodyRadius = radius
            else:
                obj.BodyRadius = 0
        if obj.BodyHeight:
            at = obj.Placement.Base  # the job editor may have moved the stock together with the body
            if (along_z and given(obj.Height.Value, obj.BodyHeight, height)
                    and min(at.distanceToPoint(obj.BodyPlace), at.distanceToPoint(place)) <= SAME
                    and obj.Placement.Rotation.isSame(FreeCAD.Rotation(), 1e-9)):
                obj.Height = obj.BodyHeight = height
                obj.BodyPlace = place
                obj.Placement = FreeCAD.Placement(place, FreeCAD.Rotation())
            else:
                obj.BodyHeight = 0


def create(job):
    """A cylinder stock that follows the job's models. The job still has the one it had."""
    stock = job.Document.addObject("Part::FeaturePython", "Stock")
    StockRoundBody(stock, job.Model)
    PathStock.SetupStockObject(stock, PathStock.StockType.CreateCylinder)
    stock.Proxy.execute(stock)
    stock.purgeTouched()
    return stock


def is_lathe(machine):
    """True for a machine with an X and a Z axis and no Y."""
    axes = getattr(machine, "linear_axes", None) or {}
    return "X" in axes and "Z" in axes and "Y" not in axes


def is_lathe_job(job):
    """True when the job's machine is a lathe, or one of its tools is a turning tool."""
    get_machine = getattr(getattr(job, "Proxy", None), "getMachine", None)
    if is_lathe(get_machine() if get_machine else None):
        return True
    return any(is_turning(controller) for controller in getattr(getattr(job, "Tools", None), "Group", []))


def only_lathes():
    """True when this computer has machines saved and every one of them is a lathe.

    A job has no machine until one is chosen in its editor. Where there are only lathes to choose from, a new
    job is a lathe job already.
    """
    from Machine.models.machine import MachineFactory

    try:
        files = MachineFactory.list_configuration_files()
        return bool(files) and all(is_lathe(MachineFactory.load_configuration(name)) for _, name in files)
    except Exception as error:  # noqa: BLE001  a machine file FreeCAD cannot read: then nothing is known
        FreeCAD.Console.PrintLog(f"Turning Addon: the saved machines could not be read: {error}\n")
        return False


def only_machine():
    """The name of the one machine saved on this computer, as a job holds it; empty when there are none or several."""
    from Machine.models.machine import MachineFactory

    try:
        files = MachineFactory.list_configuration_files()
    except Exception as error:  # noqa: BLE001  as above
        FreeCAD.Console.PrintLog(f"Turning Addon: the saved machines could not be listed: {error}\n")
        return ""
    return files[0][0] if len(files) == 1 else ""


def is_default_box(job):
    """True for the box FreeCAD gives a new job, as it made it."""
    stock = job.Stock
    if not isinstance(getattr(stock, "Proxy", None), PathStock.StockFromBase) or Path.Preferences.defaultStockTemplate():
        return False
    given = [getattr(stock, name).Value for name in ALLOWANCES]
    if not any(all(abs(value - default) < 1e-6 for value in given) for default in DEFAULT_ALLOWANCES):
        return False
    body = round_body(job.Model.Group)
    if body is None:
        return False
    # In X and Y FreeCAD's bounding box can be millimetres too wide, so its corner says nothing; the back is true.
    return (abs(stock.Placement.Base.z - body[2].z) <= PathTurnAddonHelpers.BOUNDING_BOX_NOISE
            and stock.Placement.Rotation.isSame(FreeCAD.Rotation(), 1e-9))


def give_round_stock(job):
    """Put a round stock in the place of FreeCAD's default box in a lathe job with no operations yet, once."""
    if (job is None or not getattr(job, "Stock", None) or getattr(job, ONCE, False)
            or job.Operations.Group or not is_lathe_job(job) or not is_default_box(job)):
        return False
    box, stock = job.Stock, create(job)
    if hasattr(box, "ShapeMaterial"):
        stock.ShapeMaterial = box.ShapeMaterial
    job.Stock = stock
    job.Document.removeObject(box.Name)
    stock.Label = "Stock"
    _given(job)
    if stock.ViewObject:
        from Path.Main.Gui import Job as PathJobGui

        PathStock.ApplyStockViewDefaults(stock)
        stock.ViewObject.Proxy.onEdit(PathJobGui._OpenCloseResourceEditor)
    return True


def _given(job):
    """Remember that the job has had its round stock: what it has from now on is somebody's choice."""
    if not hasattr(job, ONCE):
        job.addProperty("App::PropertyBool", ONCE, "Base", FreeCAD.Qt.translate(
            "PathTurn", "The default stock was replaced by a cylinder round the body"), HIDDEN)
    setattr(job, ONCE, True)


def new_job(job):
    """What a job that is being made gets before FreeCAD gives it a stock. True when it got its stock here.

    Its machine, where there is only one to choose: nobody means the legacy post processor then. And a lathe job
    its round stock, at once. A lathe job is one whose machine is a lathe, also where a template named it, or
    one that can only become one, because every saved machine is a lathe. A stock from the template, or a
    default stock set in FreeCAD's preferences, is left to FreeCAD.
    """
    if job is None or getattr(job, "Stock", None):
        return False
    if hasattr(job, "Machine") and not job.Machine:
        name = only_machine()
        if name:
            job.Machine = name
    if not (is_lathe_job(job) or (not getattr(job, "Machine", "") and only_lathes())):
        return False
    if Path.Preferences.defaultStockTemplate() or round_body(job.Model.Group) is None:
        return False
    job.Stock = create(job)
    job.Stock.Label = "Stock"
    _given(job)
    return True


def before_stock(native):
    """FreeCAD's own step that gives a new job its stock, with new_job() before it."""
    @functools.wraps(native)
    def setup_stock(self, obj):
        try:
            new_job(obj)
        except Exception as error:  # noqa: BLE001  the job is made whatever happens here
            FreeCAD.Console.PrintWarning(f"Turning Addon: the new job is left as FreeCAD makes it: {error}\n")
        return native(self, obj)

    setup_stock._turning = True
    return setup_stock


def install():
    """Have FreeCAD's own cylinder stock fit a lathe job's body, and a lathe job start with a round stock.

    A job made in FreeCAD's GUI gets its machine, where only one is saved, and its round stock when it is made: see
    new_job. Otherwise it gets the stock when a lathe is chosen in its editor.
    """
    if FreeCAD.GuiUp and not getattr(PathJob.ObjectJob.setupStock, "_turning", False):
        PathJob.ObjectJob.setupStock = before_stock(PathJob.ObjectJob.setupStock)

    if not getattr(PathStock.CreateCylinder, "_turning", False):
        original = PathStock.CreateCylinder

        @functools.wraps(original)
        def create_cylinder(job, radius=None, height=None, placement=None, axis=None):
            if (not (radius or height or placement) and axis in (None, "Z") and getattr(job, "Model", None)
                    and is_lathe_job(job) and round_body(job.Model.Group)):
                return create(job)
            return original(job, radius, height, placement, axis)

        create_cylinder._turning = True
        PathStock.CreateCylinder = create_cylinder

    if FreeCAD.GuiUp:
        from Path.Main.Gui import Job as PathJobGui

        panel = PathJobGui.TaskPanel
        if not getattr(panel.machineChanged, "_turning", False):
            changed = panel.machineChanged

            def machine_changed(self):  # a Qt slot: no other arguments, or Qt hands it the signal's value
                changed(self)
                if give_round_stock(self.obj):
                    self.updateStockEditor(-1)

            machine_changed._turning = True
            panel.machineChanged = machine_changed
