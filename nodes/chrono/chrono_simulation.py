import FreeCAD as App
from qtpy.QtCore import QCoreApplication, QThread
from qtpy.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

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
        self.pause_button = QPushButton("Pause", self)
        self.pause_button.clicked.connect(self.node.toggle_pause)
        self.stop_button = QPushButton("Stop", self)
        self.stop_button.clicked.connect(self.node.stop)
        self.pause_button.setEnabled(False)
        self.stop_button.setEnabled(False)
        buttons = QHBoxLayout()
        for button in (self.button, self.pause_button, self.stop_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)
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
        self.pause_requested = False
        self.stop_requested = False
        super().__init__(scene)
        self.grNode.resize(315, 160)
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
        self.pause_requested = False
        self.stop_requested = False
        self.content.button.setEnabled(False)
        self.content.pause_button.setEnabled(True)
        self.content.stop_button.setEnabled(True)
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
                self.content.pause_button.setText("Pause")
                self.content.pause_button.setEnabled(False)
                self.content.stop_button.setEnabled(False)
                bar = self.content.progress
                if bar.format() in ("Queued", "Running · %p%", "Paused at %p%", "Stopping"):
                    bar.setFormat("Not running")

    def toggle_pause(self):
        if not self.running or self.stop_requested:
            return
        self.pause_requested = not self.pause_requested
        self.content.pause_button.setText("Continue" if self.pause_requested else "Pause")
        self.show_status("Pausing…" if self.pause_requested else "Simulation running")
        if not self.pause_requested:
            self.content.progress.setFormat("Running · %p%")

    def stop(self):
        if not self.running:
            return
        self.stop_requested = True
        self.pause_requested = False
        self.content.pause_button.setEnabled(False)
        self.content.stop_button.setEnabled(False)
        self.content.progress.setFormat("Stopping")
        self.show_status("Stopping…")

    def refresh_preview(self):
        # Refresh connected geometry readers without publishing a Finished signal.
        output = self.outputs[0]
        for edge in list(output.edges):
            reader = getattr(edge.getOtherSocket(output), "preview_callback", None)
            if reader is not None:
                reader()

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

        def document_is_current():
            return self in self.scene.nodes and App.ActiveDocument == doc

        def show_frame(frame):
            refresh_emitted_link_groups(final_frame=frame, doc=doc)
            apply_frame(frame, doc=doc)
            if document_is_current():
                doc.recompute()

        def update_progress(done, total, frames, _, time_step):
            if not document_is_current():
                return False
            if self.content.progress.maximum() == 0 and not (self.pause_requested or self.stop_requested):
                self.show_status("Simulation running")
            self.update_progress(done, total)
            QCoreApplication.processEvents()
            if not document_is_current() or self.stop_requested:
                return False

            if self.pause_requested:
                self.content.progress.setFormat("Paused at %p%")
                self.show_status(f"Paused at {done * time_step:.3g} s")
                if frames:
                    show_frame(frames[-1])
                    if document_is_current():
                        self.refresh_preview()
                while self.pause_requested and not self.stop_requested and document_is_current():
                    QThread.msleep(15)
                    QCoreApplication.processEvents()
            return document_is_current() and not self.stop_requested

        result = run_simulation(
            callback=update_progress,
            stop_on_contact=getattr(world, "ConditionalStopTarget", None) if conditional_stop else None,
            stop_delay=getattr(world, "ConditionalStopDelay", 0.0),
            stop_body_type=getattr(world, "ConditionalStopBodyType", "Dynamic"),
            cpu_parallel=getattr(world, "EnableCPUParallel", True),
        )
        if self not in self.scene.nodes:
            return True
        if not document_is_current():
            raise RuntimeError("The active document changed during the simulation.")
        if not result or not result[0]:
            raise RuntimeError(get_last_error() or "Chrono returned no simulation frames.")

        self.content.pause_button.setEnabled(False)
        self.content.stop_button.setEnabled(False)
        stopped = self.stop_requested
        frames, time_step, speeds = result
        done = len(frames) - 1
        self.update_progress(done, max(done, self.content.progress.maximum()))
        show_frame(frames[-1])
        if not document_is_current():
            if self not in self.scene.nodes:
                return True
            raise RuntimeError("The active document changed while applying the simulation result.")

        try:
            save_simulation_cache(frames, time_step, speeds, doc=doc)
        except OSError as exc:
            App.Console.PrintWarning(f"Nodes could not save the Chrono playback cache: {exc}\n")
        self.content.progress.setFormat("Stopped at %p%" if stopped else "Finished")
        self.show_status("Stopped" if stopped else "Finished")
        return stopped
