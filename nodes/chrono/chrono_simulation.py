import FreeCAD as App
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QLabel, QProgressBar, QProgressDialog, QPushButton, QVBoxLayout

from core.nodes_action import ActionNode
from core.nodes_default_node import FCNNodeContentView
from core.nodes_conf import register_node
from nodes_locator import icon


class SimulationContent(FCNNodeContentView):
    def initUI(self):
        super().initUI()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 30, 11, 11)
        self.button = QPushButton("Run Simulation", self)
        self.button.clicked.connect(self.node.request_run)
        layout.addWidget(self.button)
        self.progress = QProgressBar(self)
        self.progress.setValue(0)
        self.progress.setFormat("Idle")
        layout.addWidget(self.progress)
        self.status = QLabel("Ready to run", self)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)


@register_node
class ChronoSimulation(ActionNode):
    icon = icon("nodes_default.png")
    op_title = "Chrono Simulation"
    op_category = "Chrono"
    NodeContent_class = SimulationContent

    def __init__(self, scene):
        super().__init__(scene)
        self.grNode.resize(255, 160)
        for socket in self.inputs + self.outputs:
            socket.setSocketPosition()

    def deserialize(self, data, hashmap=None, restore_id=True, *args, **kwargs):
        if hashmap is None:
            hashmap = {}
        inputs = data["inputs"]
        outputs = data["outputs"]
        if len(outputs) > 1:
            particles, finished = outputs
            hashmap[particles["id"]] = None
            outputs = [{**finished, "index": 0}]
        elif len(inputs) != 1:
            # Graphs predating trigger sockets had a Particles output only.
            for socket in outputs:
                hashmap[socket["id"]] = None
            outputs = []
        if len(inputs) > 1:
            for socket in inputs:
                hashmap[socket["id"]] = None
            inputs = []
        return super().deserialize({**data, "inputs": inputs, "outputs": outputs},
                                   hashmap, restore_id, *args, **kwargs)

    def request_run(self):
        if self.running:
            return
        self.content.button.setEnabled(False)
        bar = self.content.progress
        bar.setRange(0, 100)
        bar.setValue(0)
        bar.setFormat("Queued")
        self.show_status("Waiting to start…")
        super().request_run()

    def run_pending(self, document):
        try:
            super().run_pending(document)
        finally:
            if self in self.scene.nodes:
                self.content.button.setEnabled(True)
                bar = self.content.progress
                if bar.format() in ("Queued", "Running · %p%"):
                    bar.setFormat("Not running")

    def perform(self):
        self.content.progress.setFormat("Running · %p%")
        self.show_status("Preparing Chrono…")
        self.scene.getView().viewport().repaint()
        from freecad.Chrono.objects.ChronoWorld import find_world
        from freecad.Chrono.simulation.ChronoSimulation import (
            apply_frame, get_last_error, refresh_emitted_link_groups,
            run_simulation, save_simulation_cache,
        )

        doc = App.ActiveDocument
        if doc is None:
            raise ValueError("Open a FreeCAD document with a Chrono setup.")
        world = find_world()
        if world is None:
            raise ValueError("The active document has no Chrono System.")

        doc.recompute()
        conditional_stop = getattr(world, "ConditionalStopEnabled", False)
        progress = QProgressDialog("Preparing Chrono…", "Stop", 0, 100,
                                   self.scene.getView().window())
        progress.setWindowModality(Qt.ApplicationModal)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.show()

        def update_progress(done, total, *_):
            if self.content.progress.maximum() == 0:
                self.show_status("Simulation running")
                progress.setLabelText("Running Chrono simulation…")
            self.update_progress(done, total)
            if progress.maximum() != total:
                progress.setMaximum(total)
            progress.setValue(done)
            return not progress.wasCanceled()

        try:
            result = run_simulation(
                callback=update_progress,
                stop_on_contact=getattr(world, "ConditionalStopTarget", None) if conditional_stop else None,
                stop_delay=getattr(world, "ConditionalStopDelay", 0.0),
                stop_body_type=getattr(world, "ConditionalStopBodyType", "Dynamic"),
                cpu_parallel=getattr(world, "EnableCPUParallel", True),
            )
            stopped = progress.wasCanceled()
        finally:
            progress.close()
            progress.deleteLater()

        if not result or not result[0]:
            raise RuntimeError(get_last_error() or "Chrono returned no simulation frames.")
        frames, time_step, speeds = result
        done = len(frames) - 1
        self.update_progress(done, max(done, self.content.progress.maximum()))
        final_frame = frames[-1]
        refresh_emitted_link_groups(final_frame=final_frame, doc=doc)
        apply_frame(final_frame, doc=doc)
        doc.recompute()

        try:
            save_simulation_cache(frames, time_step, speeds, doc=doc)
        except OSError as exc:
            App.Console.PrintWarning(f"Nodes could not save the Chrono playback cache: {exc}\n")
        self.content.progress.setFormat("Stopped at %p%" if stopped else "Finished")
        self.show_status("Stopped" if stopped else "Finished")
        return stopped
