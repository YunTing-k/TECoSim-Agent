# -*- coding: utf-8 -*-
"""
Header information
---------
Shanghai Jiao Tong University, School of Integrated Circuits, SMIL Lab
Author: Yu Huang
Create Date: 2026.5.27
Description: Design, run management and simulator launch/log-read implementations

Revision:
---------
2026.5.27      Yu Huang      1.0      First implementation
2026.6.8       Yu Huang      1.1      Remove simulator params to simulator_param.py & Simulator run management support
2026.6.9       Yu Huang      1.2      Add design and run support for simulator & Revise the highlight of the IO console print
2026.6.11      Yu Huang      1.3      Adopt XML-wrapped pipe-format in read_log_impl via format_file_for_llm
2026.6.14      Yu Huang      1.4      Fix: decode with errors=replace, timeout default guard
2026.7.23      Yu Huang      1.5      Add launch support in arbitrary path
2026.8.15      Yu Huang      1.6      Add drain_after_kill: bounded pipe drain after kill (no infinite block)
2026.9.27      Yu Huang      1.7      Add design status (editing/ready) to gate simulation
2026.9.27      Yu Huang      1.8      Add fork design support: DesignManager.fork_design & fork_design_impl
2026.9.27      Yu Huang      1.9      Add modify design support: DesignManager.modify_design & scratchpad
2026.9.27      Yu Huang      2.0      Add submit design support: completeness check & DesignManager.submit_design
2026.10.18     Yu Huang      2.1      Launch simulator with --log-file (simulator.log), reserve run before launch, capture
                                      only stderr, and add read_log type `simulator`
2026.10.18     Yu Huang      2.2      Strip run.json from design semantics; launch_sim takes video_in_path/cuda_device and
                                      generates a per-run config snapshot with data/video paths under run<id>/; drop global clean.bat

Details:
---------
Core backend for TECoSim simulation toolchain. (1) DesignManager — thread-safe design CRUD with revision tracking
(init/fork/modify/submit/get/list/save/load). A revision is `editing` (not simulatable, edited in its scratchpad) or
`ready`; `modify` allocates an `editing` revision and exposes `design<id>/<rev>.scratchpad` as the only writable folder
inside the read-only session dir, and `submit` validates that scratchpad's configs and promotes them into the formal
revision folder. (2) RunManager — thread-safe run registry with status tracking and JSON persistence; `reserve_run` creates
the run entry and `run<id>/` folder before launch, so the simulator can write `simulator.log` there and the run is visible
while it is running. `run.json` is run-level: design folders/scratchpads exclude it, and `launch_sim` generates it under
`run<id>/` together with fresh `data/` and `video/` output folders, so the global `clean.bat` is no longer needed.
(3) Tool implementations (init_design, launch_sim, read_log) and helper formatting functions for user-facing info strings.
`launch_sim` redirects simulator stdout to DEVNULL and passes `--log-file <run>/simulator.log`; stderr is still captured to
`run<id>/stderr.log`. `read_log` supports `simulator` and `stderr`.
"""
import os
import shutil
import uuid
import json
import logging
import threading
import subprocess

from enum import Enum
from typing import Any, TypedDict
from urllib.parse import urlparse
from rich.console import Console
from src.utility.basic_utils import read_line_with_limit, format_file_for_llm, drain_after_kill
from src.tool.simulator_param import DESIGN_CONFIG_SCHEMAS, DESIGN_CONFIG_REQUIRED, COUPLE_TYPES_WITH_IRD, RunConfig
from src.constants import *

sys_log = logging.getLogger('logger')


def clean_stderr_log(content: str) -> list[str]:
    """remove the redundancy in the input stderr log str"""
    lines = content.splitlines()
    cleaned_lines = []
    for line in lines:
        if not line.strip():
            continue
        if "libx264 @" in line:
            continue
        if "psnr @" in line:
            continue
        if "ssim @" in line:
            continue
        if "vmaf @" in line:
            continue
        if "std::cerr abort_banner" in line:
            continue
        cleaned_lines.append(line)
    # return "\n".join(cleaned_lines)
    return cleaned_lines


def clean_simulator_log(content: str) -> list[str]:
    """remove empty and banner lines from the simulator's own file-sink log

    The simulator log file has the form `[time] [proc] [thd] [src] [level] msg`, so unlike stdout it has no ANSI
    color prefix to strip. Keep the full line (thread/source context is useful for diagnosis); only drop blank lines
    and the decorative banner lines.
    """
    lines = content.splitlines()
    cleaned_lines = []
    for line in lines:
        if not line.strip():
            continue
        if "print_start_banner" in line:
            continue
        if "print_end_banner" in line:
            continue
        if "print_error_banner" in line:
            continue
        if "print_abort_banner" in line:
            continue
        cleaned_lines.append(line)
    return cleaned_lines


class DesignInit(TypedDict):
    """Design information to update into list (initialize a new one)"""
    subject: str
    description: str


class DesignStatus(str, Enum):
    """Design status enum: only a `READY` design can be simulated"""
    EDITING = DESIGN_EDITING_LABEL
    READY = DESIGN_READY_LABEL


class Design(TypedDict):
    """Design information"""
    design_uuid: int  # unique ID
    design_id: int  # different Design can own same design ID
    design_rev: int  # revision ID is different in same design ID
    subject: str
    description: str
    status: DesignStatus  # `EDITING`: can't be simulated; `READY`: can be simulated
    copy_id: int | None
    copy_rev: int | None


class Revision(TypedDict):
    """Revision information"""
    design_id: int
    revision_uuids: dict[int, int]  # {revision ID, unique ID}
    next_rev_id: int  # revision ID


class DesignManager:
    """Shared, thread-safe simulation design manager for multi-agent coordination."""
    def __init__(self):
        self.session_uuid: str = ""  # don't dump
        self.simulator_path: str = ""  # don't dump
        self._lock = threading.Lock()
        self._designs: dict[int, Design] = {}  # {uuid, Design}
        self._revisions: dict[int, Revision] = {}  # {Design ID, Revision}
        self._next_design_id: int = 1
        self._next_design_uuid: int = 1


    def init_design(self, design_init: DesignInit) -> tuple[bool, int, str]:
        """insert a brand-new design"""
        with self._lock:
            try:
                # create empty revision
                revision = Revision(
                    design_id=self._next_design_id,
                    revision_uuids={},
                    next_rev_id=1
                )
                # create design according to revision
                design = Design(
                    design_uuid=self._next_design_uuid,
                    design_id=self._next_design_id,
                    design_rev=revision["next_rev_id"],
                    subject=design_init["subject"],
                    description=design_init["description"],
                    status=DesignStatus.READY,  # a brand-new design is ready for simulation
                    copy_id=None,
                    copy_rev=None,
                )
                # update revision
                revision["revision_uuids"][design["design_rev"]] = design["design_uuid"]
                revision["next_rev_id"] += 1
                # insert a new design
                self._designs[self._next_design_uuid] = design
                # insert a new revision
                self._revisions[self._next_design_id] = revision
                self._next_design_uuid += 1
                self._next_design_id += 1
                return True, design["design_id"], f"Design with id {design["design_id"]} initialized. Revision start from 1"
            except Exception as e:
                return False, -1, f"Initialize design failed with error: {e}"


    def fork_design(self, design_id: int, design_rev: int, design_init: DesignInit) -> tuple[bool, int, str]:
        """fork a brand-new design from an existing ready design by copying it (new design id, revision start from 1)"""
        with self._lock:
            try:
                # check the source design
                if design_id not in self._revisions:
                    return False, -1, f"Design with id: {design_id} not found"
                uuid_map = self._revisions[design_id]["revision_uuids"]
                if design_rev not in uuid_map:
                    return False, -1, f"Design with id: {design_id} has no revision {design_rev}"
                design_uuid = uuid_map[design_rev]
                if design_uuid not in self._designs:
                    return False, -1, (f"Design (id: {design_uuid}, rev: {design_rev}) logged in revision but not found "
                                       f"in designs")
                source_design = self._designs[design_uuid]
                # only a ready design can be forked
                if source_design["status"] != DesignStatus.READY:
                    return False, -1, (f"Design (id: {design_id}, rev: {design_rev}) is in status "
                                       f"`{source_design['status'].value}`. Only a design in status "
                                       f"`{DESIGN_READY_LABEL}` can be forked")
                # create empty revision
                revision = Revision(
                    design_id=self._next_design_id,
                    revision_uuids={},
                    next_rev_id=1
                )
                # create design according to revision
                design = Design(
                    design_uuid=self._next_design_uuid,
                    design_id=self._next_design_id,
                    design_rev=revision["next_rev_id"],
                    subject=design_init["subject"],
                    description=design_init["description"],
                    status=DesignStatus.READY,  # a forked design is ready for simulation
                    copy_id=design_id,
                    copy_rev=design_rev,
                )
                # update revision
                revision["revision_uuids"][design["design_rev"]] = design["design_uuid"]
                revision["next_rev_id"] += 1
                # insert a new design
                self._designs[self._next_design_uuid] = design
                # insert a new revision
                self._revisions[self._next_design_id] = revision
                self._next_design_uuid += 1
                self._next_design_id += 1
                return True, design["design_id"], (f"Design with id {design['design_id']} forked from design {design_id} "
                                                   f"(rev {design_rev}). Revision start from 1")
            except Exception as e:
                return False, -1, f"Fork design failed with error: {e}"


    def modify_design(self, design_id: int, design_rev: int, design_init: DesignInit) -> tuple[bool, int, str]:
        """modify an existing ready revision into a new revision (editing status) of the same design"""
        with self._lock:
            try:
                # check the source revision
                if design_id not in self._revisions:
                    return False, -1, f"Design with id: {design_id} not found"
                revision = self._revisions[design_id]
                uuid_map = revision["revision_uuids"]
                if design_rev not in uuid_map:
                    return False, -1, f"Design with id: {design_id} has no revision {design_rev}"
                design_uuid = uuid_map[design_rev]
                if design_uuid not in self._designs:
                    return False, -1, (f"Design (id: {design_uuid}, rev: {design_rev}) logged in revision but not found "
                                       f"in designs")
                source_design = self._designs[design_uuid]
                # only a ready design can be modified
                if source_design["status"] != DesignStatus.READY:
                    return False, -1, (f"Design (id: {design_id}, rev: {design_rev}) is in status "
                                       f"`{source_design['status'].value}`. Only a design in status "
                                       f"`{DESIGN_READY_LABEL}` can be modified")
                # create a new revision under the same design id
                design = Design(
                    design_uuid=self._next_design_uuid,
                    design_id=design_id,
                    design_rev=revision["next_rev_id"],
                    subject=design_init["subject"],
                    description=design_init["description"],
                    status=DesignStatus.EDITING,  # a modified revision can't be simulated until it is submitted
                    copy_id=design_id,
                    copy_rev=design_rev,
                )
                # update revision
                revision["revision_uuids"][design["design_rev"]] = design["design_uuid"]
                revision["next_rev_id"] += 1
                # insert a new design
                self._designs[self._next_design_uuid] = design
                self._next_design_uuid += 1
                return True, design["design_rev"], (f"Design with id {design_id} revision {design['design_rev']} "
                                                    f"allocated, modified from revision {design_rev}")
            except Exception as e:
                return False, -1, f"Modify design failed with error: {e}"


    def submit_design(self, design_id: int, design_rev: int) -> tuple[bool, str]:
        """submit an editing revision: mark it ready so that it can be simulated"""
        with self._lock:
            try:
                # check the revision
                if design_id not in self._revisions:
                    return False, f"Design with id: {design_id} not found"
                uuid_map = self._revisions[design_id]["revision_uuids"]
                if design_rev not in uuid_map:
                    return False, f"Design with id: {design_id} has no revision {design_rev}"
                design_uuid = uuid_map[design_rev]
                if design_uuid not in self._designs:
                    return False, (f"Design (id: {design_uuid}, rev: {design_rev}) logged in revision but not found "
                                   f"in designs")
                design = self._designs[design_uuid]
                # only an editing design can be submitted
                if design["status"] != DesignStatus.EDITING:
                    return False, (f"Design (id: {design_id}, rev: {design_rev}) is in status "
                                   f"`{design['status'].value}`. Only a design in status `{DESIGN_EDITING_LABEL}` can "
                                   f"be submitted")
                design["status"] = DesignStatus.READY
                return True, (f"Design (id: {design_id}, rev: {design_rev}) submitted. Its status is "
                              f"`{DESIGN_READY_LABEL}` now")
            except Exception as e:
                return False, f"Submit design failed with error: {e}"


    def list_revisions(self) -> list[Revision]:
        """list all revisions in manager"""
        with self._lock:
            return [revision for revision in self._revisions.values()]


    def list_designs(self) -> list[Design]:
        """list all unstructured designs in manager"""
        with self._lock:
            return [design for design in self._designs.values()]


    def get_design_uuid(self, design_uuid: int) -> tuple[bool, Design | None, str]:
        """get a design by design uuid"""
        with self._lock:
            if design_uuid not in self._designs:
                return False, None, f"Design with uuid: {design_uuid} not found in designs"
            design = self._designs[design_uuid]
            return True, design, SUCCESS_LABEL


    def get_design(self, design_id: int, design_rev: int) -> tuple[bool, Design | None, str]:
        """get a design by design id and revision id"""
        with self._lock:
            if design_id not in self._revisions:
                return False, None, f"Design with id: {design_id} not found"
            if design_rev not in self._revisions[design_id]["revision_uuids"]:
                return False, None, f"Design with id: {design_id} has no revision {design_rev}"
            uuid_map = self._revisions[design_id]["revision_uuids"]
            design_uuid = uuid_map[design_rev]
            if design_uuid not in self._designs:
                return False, None, f"Design (id: {design_uuid}, rev: {design_rev}) logged in revision but not found in designs"
            design = self._designs[design_uuid]
            return True, design, SUCCESS_LABEL


    def list_design_revision(self, design_id: int) -> tuple[bool, list[Design], str]:
        """list all revisions under a design ID"""
        with self._lock:
            if design_id not in self._revisions:
                return False, [], f"Design with id: {design_id} not found"
            designs: list[Design] = []
            uuid_map = self._revisions[design_id]["revision_uuids"]
            for design_uuid in uuid_map.values():
                if design_uuid not in self._designs:
                    continue
                designs.append(self._designs[design_uuid])
            return True, designs, SUCCESS_LABEL


    def list_latest_revisions(self) -> list[Design]:
        """list latest revision of all designs"""
        with self._lock:
            designs: list[Design] = []
            for revision in self._revisions.values():
                latest_revision = revision["next_rev_id"] - 1
                uuid_map = revision["revision_uuids"]
                if latest_revision not in uuid_map:
                    continue
                design_uuid = uuid_map[latest_revision]
                if design_uuid not in self._designs:
                    continue
                designs.append(self._designs[design_uuid])
            return designs


    def is_scratchpad_path(self, in_path: str) -> bool:
        """check if the input path is inside the scratchpad of an editing revision of this manager

        A scratchpad lives at `session/<session_uuid>/design<design_id>/<design_rev>.scratchpad/` and only exists
        while its revision is in status `editing`. This is used as the writable carve-out inside the read-only session
        folder, so the check is derived from the revision registry (no extra state to persist).
        """
        try:
            resolved_root = (AGENT_PATH / SESSION_PATH / self.session_uuid).resolve()
            resolved_path = Path(in_path).resolve()
            if not resolved_path.is_relative_to(resolved_root):
                return False
            parts = resolved_path.relative_to(resolved_root).parts
            if len(parts) < 2:
                return False
            design_part, scratchpad_part = parts[0], parts[1]
            if not design_part.startswith(SIM_DESIGN_NAME) or not scratchpad_part.endswith(SIM_SCRATCHPAD_SUFFIX):
                return False
            design_id = int(design_part[len(SIM_DESIGN_NAME):])
            design_rev = int(scratchpad_part[:-len(SIM_SCRATCHPAD_SUFFIX)])
            with self._lock:
                if design_id not in self._revisions:
                    return False
                uuid_map = self._revisions[design_id]["revision_uuids"]
                if design_rev not in uuid_map:
                    return False
                design_uuid = uuid_map[design_rev]
                if design_uuid not in self._designs:
                    return False
                return self._designs[design_uuid]["status"] == DesignStatus.EDITING
        except Exception as e:
            sys_log.error(f"Failed to check if path {in_path} is a scratchpad path with error: {e}")
            return False


    def save_to_file(self, console: Console, mute: bool = False):
        """save all designs info to a JSON file (this method can't be called in other threads)"""
        with self._lock:
            try:
                uuid_obj = uuid.UUID(self.session_uuid)
                uuid_str = uuid_obj.__str__()
                designs_data = []
                for design in self._designs.values():
                    design_copy = dict(design)
                    designs_data.append(design_copy)
                revisions_data = []
                for revision in self._revisions.values():
                    revision_copy = dict(revision)
                    revisions_data.append(revision_copy)

                data = {
                    "next_design_uuid": self._next_design_uuid,
                    "next_design_id": self._next_design_id,
                    "designs": designs_data,
                    "revisions": revisions_data,
                }
                path = str(AGENT_PATH / SESSION_PATH / uuid_str / DESIGNS_NAME)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                sys_log.debug(f"Designs information of session {self.session_uuid} saved")
                if not mute:
                    console.print(f"[{MAJOR_COLOR2}]Designs information[/{MAJOR_COLOR2}] of session [bright_black]{self.session_uuid}"
                                  f"[/bright_black] saved")
            except Exception as e:
                sys_log.error(f"Failed to save session {self.session_uuid}'s designs information with error: {e}")
                console.print(f"Failed to save session {self.session_uuid}'s designs information with error: {e}",
                              style="bold red")
                raise RuntimeError(e)


    def load_from_file(self, console: Console, mute: bool = False):
        """load designs info from a JSON file (this method can't be called in other threads)"""
        with self._lock:
            try:
                uuid_obj = uuid.UUID(self.session_uuid)
                uuid_str = uuid_obj.__str__()
                path = str(AGENT_PATH / SESSION_PATH / uuid_str / DESIGNS_NAME)
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._designs.clear()
                self._revisions.clear()
                for design_data in data["designs"]:
                    design_data["status"] = DesignStatus(design_data["status"])
                    design = Design(**design_data)
                    self._designs[design["design_uuid"]] = design
                for revision_data in data["revisions"]:
                    revision_copy = dict(revision_data)
                    revision_copy["revision_uuids"] = {int(k): v for k, v in revision_data["revision_uuids"].items()}
                    revision = Revision(**revision_copy)
                    self._revisions[revision["design_id"]] = revision
                self._next_design_uuid = data["next_design_uuid"]
                self._next_design_id = data["next_design_id"]
                sys_log.debug(f"Designs information of session {self.session_uuid} loaded")
                if not mute:
                    console.print(f"[{MAJOR_COLOR2}]Designs information[/{MAJOR_COLOR2}] of session [bright_black]{self.session_uuid}"
                                  f"[/bright_black] loaded")
            except Exception as e:
                sys_log.error(f"Failed to load session {self.session_uuid}'s designs information with error: {e}")
                console.print(f"Failed to load session {self.session_uuid}'s designs information with error: {e}",
                              style="bold red")
                raise RuntimeError(e)


def design_to_info(design: Design) -> str:
    """convert design to info string"""
    info = ""
    info += f"Subject: {design["subject"]}\n"
    info += f"Description: {design["description"]}\n"
    info += f"Status: {design["status"].value}\n"
    if design["copy_id"] is None:
        info += f"Copy from: (None)"
    else:
        info += f"Copy from: {design['copy_id']} (rev: {design['copy_rev']})"
    return info


def designs_to_info(designs: list[Design]) -> str:
    """convert designs to info string"""
    info = ""
    for design in designs:
        info += f"Design ID: {design["design_id"]} (rev: {design["design_rev"]})\n"
        info += f" - Subject: {design["subject"]}\n"
        info += f" - Status: {design["status"].value}\n"
        # info += f" - Description: {design["description"]}\n"
        if design["copy_id"] is None:
            info += f" - Copy from: (None)\n"
        else:
            info += f" - Copy from: {design['copy_id']} (rev: {design['copy_rev']})\n"
    if len(designs) == 0:
        info = f"(Design list is empty)"
    return info


class RunStatus(str, Enum):
    """Simulation run status enum"""
    PENDING = RUN_PENDING_LABEL
    RUNNING = RUN_RUNNING_LABEL
    CANCELLED = RUN_CANCELLED_LABEL
    TIMEOUT = RUN_TIMEOUT_LABEL
    RUNTIME_ERROR = RUN_RUNTIME_ERROR_LABEL
    DONE = RUN_DONE_LABEL


class RunInsert(TypedDict):
    """Run information to update into list (insert a launched run)"""
    design_id: int
    design_rev: int
    subject: str
    description: str
    status: RunStatus


class Run(TypedDict):
    """Run information"""
    run_id: int
    design_id: int
    design_rev: int
    subject: str
    description: str
    status: RunStatus


class RunManager:
    """Shared, thread-safe simulation run manager for multi-agent coordination.

    can insert run, can't modify one
    """
    def __init__(self):
        self.session_uuid: str = ""  # don't dump
        self.simulator_path: str = ""  # don't dump
        self.time_out: int = 0  # don't dump
        self._lock = threading.Lock()
        self._runs: dict[int, Run] = {}
        self._next_id: int = 1


    def insert_run(self, run_insert: RunInsert) -> tuple[bool, int, str]:
        """insert a given run"""
        with self._lock:
            try:
                run = Run(
                    run_id=self._next_id,
                    design_id=run_insert["design_id"],
                    design_rev=run_insert["design_rev"],
                    subject=run_insert["subject"],
                    description=run_insert["description"],
                    status=run_insert["status"],
                )
                self._runs[self._next_id] = run
                self._next_id += 1
                return True, run["run_id"], f"Run with id {run["run_id"]} inserted"
            except Exception as e:
                return False, -1, f"Run insert failed with error: {e}"

    def reserve_run(self, run_insert: RunInsert) -> tuple[bool, int, str]:
        """reserve a run id and insert its registry entry before the simulator starts

        This makes the run visible (with its reserved `run<id>/` folder) while it is still running. The caller is
        responsible for creating the folder and updating the status via `update_run_status` once the run finishes.
        """
        with self._lock:
            try:
                run = Run(
                    run_id=self._next_id,
                    design_id=run_insert["design_id"],
                    design_rev=run_insert["design_rev"],
                    subject=run_insert["subject"],
                    description=run_insert["description"],
                    status=run_insert["status"],
                )
                self._runs[self._next_id] = run
                self._next_id += 1
                return True, run["run_id"], f"Run with id {run['run_id']} reserved"
            except Exception as e:
                return False, -1, f"Run reserve failed with error: {e}"


    def update_run_status(self, run_id: int, status: RunStatus) -> tuple[bool, str]:
        """update the status of a reserved/inserted run"""
        with self._lock:
            try:
                if run_id not in self._runs:
                    return False, f"Run with id {run_id} not found"
                self._runs[run_id]["status"] = status
                return True, SUCCESS_LABEL
            except Exception as e:
                return False, f"Update run status failed with error: {e}"


    def get_num(self):
        """get the number of runs"""
        with self._lock:
            return len(self._runs)


    def get_run(self, run_id: int) -> tuple[bool, Run | None, str]:
        """get a run from the manager"""
        with self._lock:
            """check if run exists"""
            if run_id not in self._runs:
                return False, None, f"Run with id {run_id} not found"
            """get the run"""
            try:
                run = self._runs[run_id]
                return True, run, SUCCESS_LABEL
            except Exception as e:
                return False, None, f"Get run failed with error: {e}"


    def list_runs(self) -> list[Run]:
        """list all runs in manager"""
        with self._lock:
            return [run for run in self._runs.values()]


    def save_to_file(self, console: Console, mute: bool = False):
        """save all runs info to a JSON file (this method can't be called in other threads)"""
        with self._lock:
            try:
                uuid_obj = uuid.UUID(self.session_uuid)
                uuid_str = uuid_obj.__str__()
                runs_data = []
                for run in self._runs.values():
                    run_copy = dict(run)
                    runs_data.append(run_copy)

                data = {
                    "next_id": self._next_id,
                    "runs": runs_data,
                }
                path = str(AGENT_PATH / SESSION_PATH / uuid_str / RUNS_NAME)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                sys_log.debug(f"Runs information of session {self.session_uuid} saved")
                if not mute:
                    console.print(f"[{MAJOR_COLOR2}]Runs information[/{MAJOR_COLOR2}] of session [bright_black]{self.session_uuid}"
                                  f"[/bright_black] saved")
            except Exception as e:
                sys_log.error(f"Failed to save session {self.session_uuid}'s runs information with error: {e}")
                console.print(f"Failed to save session {self.session_uuid}'s runs information with error: {e}",
                              style="bold red")
                raise RuntimeError(e)


    def load_from_file(self, console: Console, mute: bool = False):
        """load runs info from a JSON file (this method can't be called in other threads)"""
        with self._lock:
            try:
                uuid_obj = uuid.UUID(self.session_uuid)
                uuid_str = uuid_obj.__str__()
                path = str(AGENT_PATH / SESSION_PATH / uuid_str / RUNS_NAME)
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._runs.clear()
                for run_data in data["runs"]:
                    run_data["status"] = RunStatus(run_data["status"])
                    run = Run(**run_data)
                    self._runs[run["run_id"]] = run
                self._next_id = data["next_id"]
                sys_log.debug(f"Runs information of session {self.session_uuid} loaded")
                if not mute:
                    console.print(f"[{MAJOR_COLOR2}]Runs information[/{MAJOR_COLOR2}] of session [bright_black]{self.session_uuid}"
                                  f"[/bright_black] loaded")
            except Exception as e:
                sys_log.error(f"Failed to load session {self.session_uuid}'s runs information with error: {e}")
                console.print(f"Failed to load session {self.session_uuid}'s runs information with error: {e}",
                              style="bold red")
                raise RuntimeError(e)


def run_to_info(run: Run) -> str:
    """convert run to info string"""
    info = ""
    info += f"Input design: {run["design_id"]} (rev {run["design_rev"]})\n"
    info += f"Subject: {run["subject"]}\n"
    info += f"Description: {run["description"]}\n"
    info += f"Status: {run["status"].value}"
    return info


def runs_to_info(runs: list[Run]) -> str:
    """convert runs list to info string"""
    info = ""
    for run in runs:

        info += f"Run ID: {run["run_id"]}\n"
        info += f" - Subject: {run["subject"]}\n"
        # info += f" - Description: {run["description"]}\n"
        info += f" - Status: {run["status"].value}\n"
    if len(runs) == 0:
        info = f"(Run list is empty)"
    return info


def copy_design_configs(src_path: str, dst_path: str):
    """copy a design revision's config files into a destination folder, excluding run.json

    run.json is run-level: it is generated by `launch_sim` for each run, so design folders and scratchpads must not
    contain it. Old designs may still have a leftover run.json; it is ignored here.
    """
    shutil.copytree(src=src_path, dst=dst_path, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(RUN_CONFIG_NAME))


def init_design_impl(arguments: dict[str, Any], design_man: DesignManager, console: Console) -> tuple[bool, str, str]:
    """initialize design implementation"""
    func_name = TOOL_NAME_INIT_DESIGN
    try:
        """create design"""
        design = DesignInit(
            subject=arguments["subject"],
            description=arguments["description"],
        )
        if_success, design_id, init_info = design_man.init_design(design)
        if not if_success:
            sys_log.error(f"{func_name} {FAIL_LABEL}: Initialize design failed with error: {init_info}")
            console.print(f"{func_name} {FAIL_LABEL}: Initialize design failed with error: {init_info}", style="bold red")
            return False, FAIL_LABEL, f"Initialize design failed with error: {init_info}"
        path = str(AGENT_PATH / SESSION_PATH / design_man.session_uuid / f"{SIM_DESIGN_NAME}{design_id}" / f"{1}")
        os.makedirs(path, exist_ok=True)
        source_path = design_man.simulator_path + "/config"
        copy_design_configs(source_path, path)
        sys_log.debug(f"{func_name} {SUCCESS_LABEL}: Design with id: {design_id} (rev 1) initialized")
        console.print(f"{func_name} {SUCCESS_LABEL}: Design with id: {design_id} (rev 1) initialized", style="bright_black")
        return True, SUCCESS_LABEL, f"Design with id: {design_id} (rev 1) initialized"
    except Exception as e:
        sys_log.error(f"{func_name} {FAIL_LABEL}: Initialize design failed with error: {e}")
        console.print(f"{func_name} {FAIL_LABEL}: Initialize design failed with error: {e}", style="bold red")
        return False, FAIL_LABEL, e.__str__()


def fork_design_impl(arguments: dict[str, Any], design_man: DesignManager, console: Console) -> tuple[bool, str, str]:
    """fork design implementation"""
    func_name = TOOL_NAME_FORK_DESIGN
    try:
        design_id = arguments["design_id"]
        design_rev = arguments["design_rev"]
        """check the source design"""
        if_success, source_design, get_info = design_man.get_design(design_id, design_rev)
        if not if_success or source_design is None:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                          f"Fork failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                          f"Fork failed", style="bold red")
            return False, FAIL_LABEL, (f"Source design (id: {design_id}, rev: {design_rev}) is not found, "
                                       f"detail: {get_info}. Fork failed")
        if source_design["status"] != DesignStatus.READY:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev}) is in status "
                          f"`{source_design['status'].value}`. Only a design in status `{DESIGN_READY_LABEL}` can be "
                          f"forked. Fork failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev}) is in status "
                          f"`{source_design['status'].value}`. Only a design in status `{DESIGN_READY_LABEL}` can be "
                          f"forked. Fork failed", style="bold red")
            return False, FAIL_LABEL, (f"Source design (id: {design_id}, rev: {design_rev}) is in status "
                                       f"`{source_design['status'].value}`. Only a design in status "
                                       f"`{DESIGN_READY_LABEL}` can be forked. Fork failed")
        """check the source design's path"""
        source_path = str(AGENT_PATH / SESSION_PATH / design_man.session_uuid / f"{SIM_DESIGN_NAME}{design_id}" / f"{design_rev}")
        if not os.path.exists(source_path):
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev})'s path doesn't exist. Fork failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev})'s path doesn't exist. Fork failed",
                          style="bold red")
            return False, FAIL_LABEL, (f"Source design (id: {design_id}, rev: {design_rev})'s path doesn't exist. "
                                       f"Fork failed")
        """fork design"""
        design = DesignInit(
            subject=arguments["subject"],
            description=arguments["description"],
        )
        if_success, new_design_id, fork_info = design_man.fork_design(design_id, design_rev, design)
        if not if_success:
            sys_log.error(f"{func_name} {FAIL_LABEL}: Fork design failed with error: {fork_info}")
            console.print(f"{func_name} {FAIL_LABEL}: Fork design failed with error: {fork_info}", style="bold red")
            return False, FAIL_LABEL, f"Fork design failed with error: {fork_info}"
        """copy the source design's configs to the forked design"""
        path = str(AGENT_PATH / SESSION_PATH / design_man.session_uuid / f"{SIM_DESIGN_NAME}{new_design_id}" / f"{1}")
        copy_design_configs(source_path, path)
        sys_log.debug(f"{func_name} {SUCCESS_LABEL}: Design with id: {new_design_id} (rev 1) forked from design "
                      f"{design_id} (rev {design_rev})")
        console.print(f"{func_name} {SUCCESS_LABEL}: Design with id: {new_design_id} (rev 1) forked from design "
                      f"{design_id} (rev {design_rev})", style="bright_black")
        return True, SUCCESS_LABEL, (f"Design with id: {new_design_id} (rev 1) forked from design {design_id} "
                                     f"(rev {design_rev})")
    except Exception as e:
        sys_log.error(f"{func_name} {FAIL_LABEL}: Fork design failed with error: {e}")
        console.print(f"{func_name} {FAIL_LABEL}: Fork design failed with error: {e}", style="bold red")
        return False, FAIL_LABEL, e.__str__()


def modify_design_impl(arguments: dict[str, Any], design_man: DesignManager, console: Console) -> tuple[bool, str, str]:
    """modify design implementation"""
    func_name = TOOL_NAME_MODIFY_DESIGN
    try:
        design_id = arguments["design_id"]
        design_rev = arguments["design_rev"]
        """check the source design"""
        if_success, source_design, get_info = design_man.get_design(design_id, design_rev)
        if not if_success or source_design is None:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                          f"Modify failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                          f"Modify failed", style="bold red")
            return False, FAIL_LABEL, (f"Source design (id: {design_id}, rev: {design_rev}) is not found, "
                                       f"detail: {get_info}. Modify failed")
        if source_design["status"] != DesignStatus.READY:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev}) is in status "
                          f"`{source_design['status'].value}`. Only a design in status `{DESIGN_READY_LABEL}` can be "
                          f"modified. Modify failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev}) is in status "
                          f"`{source_design['status'].value}`. Only a design in status `{DESIGN_READY_LABEL}` can be "
                          f"modified. Modify failed", style="bold red")
            return False, FAIL_LABEL, (f"Source design (id: {design_id}, rev: {design_rev}) is in status "
                                       f"`{source_design['status'].value}`. Only a design in status "
                                       f"`{DESIGN_READY_LABEL}` can be modified. Modify failed")
        """check the source design's path"""
        source_path = str(AGENT_PATH / SESSION_PATH / design_man.session_uuid / f"{SIM_DESIGN_NAME}{design_id}" / f"{design_rev}")
        if not os.path.exists(source_path):
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev})'s path doesn't exist. Modify failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Source design (id: {design_id}, rev: {design_rev})'s path doesn't exist. Modify failed",
                          style="bold red")
            return False, FAIL_LABEL, (f"Source design (id: {design_id}, rev: {design_rev})'s path doesn't exist. "
                                       f"Modify failed")
        """modify design"""
        design = DesignInit(
            subject=arguments["subject"],
            description=arguments["description"],
        )
        if_success, new_design_rev, modify_info = design_man.modify_design(design_id, design_rev, design)
        if not if_success:
            sys_log.error(f"{func_name} {FAIL_LABEL}: Modify design failed with error: {modify_info}")
            console.print(f"{func_name} {FAIL_LABEL}: Modify design failed with error: {modify_info}", style="bold red")
            return False, FAIL_LABEL, f"Modify design failed with error: {modify_info}"
        """copy the source design's configs to the scratchpad of the new revision"""
        scratchpad_path = str(AGENT_PATH / SESSION_PATH / design_man.session_uuid / f"{SIM_DESIGN_NAME}{design_id}"
                              / f"{new_design_rev}{SIM_SCRATCHPAD_SUFFIX}")
        copy_design_configs(source_path, scratchpad_path)
        sys_log.debug(f"{func_name} {SUCCESS_LABEL}: Design (id: {design_id}, rev: {new_design_rev}) allocated with "
                      f"scratchpad: {scratchpad_path}")
        console.print(f"{func_name} {SUCCESS_LABEL}: Design (id: {design_id}, rev: {new_design_rev}) allocated, "
                      f"modified from revision {design_rev}", style="bright_black")
        return True, SUCCESS_LABEL, (
            f"Design (id: {design_id}, rev: {new_design_rev}) is allocated for modification, modified from revision "
            f"{design_rev}. It can NOT be simulated until it is submitted\n"
            f"Scratchpad folder: {scratchpad_path}\n")
    except Exception as e:
        sys_log.error(f"{func_name} {FAIL_LABEL}: Modify design failed with error: {e}")
        console.print(f"{func_name} {FAIL_LABEL}: Modify design failed with error: {e}", style="bold red")
        return False, FAIL_LABEL, e.__str__()


def load_design_config(design_path: str, config_name: str) -> dict:
    """load one design config file as a JSON object (raises ValueError with a readable message on failure)"""
    with open(os.path.join(design_path, config_name), "r", encoding=SIM_DESIGN_ENCODING_DEFAULT) as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f"`{config_name}` is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise ValueError(f"`{config_name}` is not a JSON object")
    return data


def check_design_completeness(design_path: str) -> tuple[bool, str]:
    """check if the design configs under the given path are complete

    (1) every config file that the simulator will load must exist. The unconditional files are `DESIGN_CONFIG_REQUIRED`;
        the conditional ones are decided by the design's own `panel_param.json` (`extra_hcontact` -> `heat_contact.json`,
        `extra_hflux` -> `heat_flux.json`) and `simulation_param.json` (`couple_type` -> `pdn_injection.json`).
    (2) every required config file must contain all fields defined by its schema in `simulator_param.py`.
    Field types and field values are NOT checked. Returns (True, "") if complete, otherwise (False, detail)
    """
    try:
        # (1) the unconditional config files must exist
        missing = [name for name in DESIGN_CONFIG_REQUIRED
                   if not os.path.isfile(os.path.join(design_path, name))]
        if missing:
            return False, f"Required config file(s) missing: {', '.join(missing)}"
        # (2) the conditional config files are decided by the design's own parameters
        panel_param = load_design_config(design_path, "panel_param.json")
        simulation_param = load_design_config(design_path, "simulation_param.json")
        required = list(DESIGN_CONFIG_REQUIRED)
        if panel_param.get("extra_hcontact"):
            required.append("heat_contact.json")
        if panel_param.get("extra_hflux"):
            required.append("heat_flux.json")
        if simulation_param.get("couple_type") in COUPLE_TYPES_WITH_IRD:
            required.append("pdn_injection.json")
        missing = [name for name in required if not os.path.isfile(os.path.join(design_path, name))]
        if missing:
            return False, (f"Required config file(s) missing: {', '.join(missing)}, which are enabled by the design's "
                           f"`panel_param.json` / `simulation_param.json`")
        # (3) every required config file must contain all fields defined by its schema
        problems: list[str] = []
        for name in required:
            data = load_design_config(design_path, name)
            missing_fields = sorted(DESIGN_CONFIG_SCHEMAS[name].__required_keys__ - set(data.keys()))
            if missing_fields:
                problems.append(f"{name} -> {', '.join(missing_fields)}")
        if problems:
            return False, "Config field(s) missing: " + "; ".join(problems)
        return True, ""
    except ValueError as e:
        return False, f"Invalid config file, {e}"
    except Exception as e:
        return False, f"Check design configs failed with error: {e}"


def submit_design_impl(arguments: dict[str, Any], design_man: DesignManager, console: Console) -> tuple[bool, str, str]:
    """submit design implementation"""
    func_name = TOOL_NAME_SUBMIT_DESIGN
    try:
        design_id = arguments["design_id"]
        design_rev = arguments["design_rev"]
        """check the design"""
        if_success, design, get_info = design_man.get_design(design_id, design_rev)
        if not if_success or design is None:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                          f"Submit failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                          f"Submit failed", style="bold red")
            return False, FAIL_LABEL, (f"Design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                                       f"Submit failed")
        if design["status"] != DesignStatus.EDITING:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev}) is in status `{design['status'].value}`. Only a "
                          f"design in status `{DESIGN_EDITING_LABEL}` can be submitted. Submit failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev}) is in status `{design['status'].value}`. Only a "
                          f"design in status `{DESIGN_EDITING_LABEL}` can be submitted. Submit failed", style="bold red")
            return False, FAIL_LABEL, (f"Design (id: {design_id}, rev: {design_rev}) is in status "
                                       f"`{design['status'].value}`. Only a design in status `{DESIGN_EDITING_LABEL}` "
                                       f"can be submitted. Submit failed")
        """check the scratchpad"""
        scratchpad_path = str(AGENT_PATH / SESSION_PATH / design_man.session_uuid / f"{SIM_DESIGN_NAME}{design_id}"
                              / f"{design_rev}{SIM_SCRATCHPAD_SUFFIX}")
        if not os.path.exists(scratchpad_path):
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev})'s scratchpad path doesn't exist. Submit failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev})'s scratchpad path doesn't exist. Submit failed",
                          style="bold red")
            return False, FAIL_LABEL, (f"Design (id: {design_id}, rev: {design_rev})'s scratchpad path doesn't exist. "
                                       f"Submit failed")
        """check the completeness of the design configs in the scratchpad"""
        configs_complete, check_info = check_design_completeness(scratchpad_path)
        if not configs_complete:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev})'s configs are incomplete. {check_info}. "
                          f"Submit failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev})'s configs are incomplete. {check_info}. "
                          f"Submit failed", style="bold red")
            return False, FAIL_LABEL, (f"Design (id: {design_id}, rev: {design_rev})'s configs are incomplete. "
                                       f"{check_info}. Submit failed")
        """copy the design config files from the scratchpad into the formal revision folder"""
        design_path = str(AGENT_PATH / SESSION_PATH / design_man.session_uuid / f"{SIM_DESIGN_NAME}{design_id}" / f"{design_rev}")
        os.makedirs(design_path, exist_ok=True)
        copied_configs: list[str] = []
        for config_name in DESIGN_CONFIG_SCHEMAS:
            scratchpad_config_path = os.path.join(scratchpad_path, config_name)
            if os.path.isfile(scratchpad_config_path):
                shutil.copy2(scratchpad_config_path, os.path.join(design_path, config_name))
                copied_configs.append(config_name)
        """submit design"""
        if_success, submit_info = design_man.submit_design(design_id, design_rev)
        if not if_success:
            sys_log.error(f"{func_name} {FAIL_LABEL}: Submit design failed with error: {submit_info}")
            console.print(f"{func_name} {FAIL_LABEL}: Submit design failed with error: {submit_info}", style="bold red")
            return False, FAIL_LABEL, f"Submit design failed with error: {submit_info}"
        sys_log.debug(f"{func_name} {SUCCESS_LABEL}: Design (id: {design_id}, rev: {design_rev}) submitted, copied "
                      f"config(s): {', '.join(copied_configs)} to: {design_path}")
        console.print(f"{func_name} {SUCCESS_LABEL}: Design (id: {design_id}, rev: {design_rev}) submitted", style="bright_black")
        return True, SUCCESS_LABEL, (
            f"Design (id: {design_id}, rev: {design_rev}) is submitted and it can be simulated. "
            f"The scratchpad folder is kept and is read-only now")
    except Exception as e:
        sys_log.error(f"{func_name} {FAIL_LABEL}: Submit design failed with error: {e}")
        console.print(f"{func_name} {FAIL_LABEL}: Submit design failed with error: {e}", style="bold red")
        return False, FAIL_LABEL, e.__str__()


def normalize_video_in_path(video_in_path: Any) -> tuple[bool, str, str]:
    """validate/normalize the run's video input path

    Streaming URLs (any scheme with a netloc, e.g. http/https/rtsp) are kept as-is. Local paths are expanded to an
    absolute path and must exist as a regular file, so a typo fails before a run is reserved.
    """
    if not isinstance(video_in_path, str) or not video_in_path.strip():
        return False, "", "`video_in_path` is required and must be a non-empty string"
    value = video_in_path.strip()
    parsed = urlparse(value)
    if parsed.scheme and parsed.netloc:
        return True, value, ""
    path = os.path.abspath(os.path.expanduser(value)).replace("\\", "/")
    if not os.path.isfile(path):
        return False, "", f"`video_in_path` does not exist or is not a file: {path}"
    return True, path, ""


def validate_cuda_device(cuda_device: Any) -> tuple[bool, int, str]:
    """validate the run's CUDA device index"""
    if isinstance(cuda_device, bool) or not isinstance(cuda_device, int):
        return False, -1, "`cuda_device` is required and must be a non-negative integer"
    if cuda_device < 0:
        return False, -1, "`cuda_device` must be >= 0"
    return True, cuda_device, ""


def prepare_run_config(run_path: str, design_path: str, video_in_path: str, cuda_device: int) -> tuple[bool, str, str]:
    """create the per-run config snapshot and generated run.json

    The run folder itself is the config folder passed to the simulator: design config files are copied into it
    (excluding run.json) and run.json is generated with run-level output paths:

        run<id>/run.json          # generated run-level config
        run<id>/model_param.json  # copied from design
        run<id>/panel_param.json
        run<id>/simulation_param.json
        run<id>/data/             # simulator data_path
        run<id>/video/output.mp4  # simulator video_out_path
    """
    try:
        data_path = os.path.join(run_path, SIM_RUN_DATA_DIR_NAME)
        video_dir = os.path.join(run_path, SIM_RUN_VIDEO_DIR_NAME)
        os.makedirs(data_path, exist_ok=True)
        os.makedirs(video_dir, exist_ok=True)
        copy_design_configs(design_path, run_path)
        video_out_path = os.path.join(video_dir, SIM_RUN_VIDEO_FILE_NAME).replace("\\", "/")
        data_path_str = data_path.replace("\\", "/")
        if not data_path_str.endswith("/"):
            data_path_str += "/"
        run_cfg = RunConfig(
            video_in_path=video_in_path,
            video_out_path=video_out_path,
            data_path=data_path_str,
            cuda_device=cuda_device,
        )
        with open(os.path.join(run_path, RUN_CONFIG_NAME), "w", encoding=SIM_DESIGN_ENCODING_DEFAULT) as f:
            json.dump(run_cfg, f, indent=2, ensure_ascii=False)
        configs = run_path if run_path.endswith("/") else run_path + "/"
        return True, configs, ""
    except Exception as e:
        return False, "", f"Prepare run config failed with error: {e}"


def save_simulator_stderr(run_path: str, stderr: bytes | None):
    """save the simulator stderr log

    stdout is no longer captured: the simulator writes its complete log to `<run_path>/simulator.log` via the
    `--log-file` argument. stderr is kept because FFmpeg/abort/uncaught-exception messages may only appear there.
    """
    stderr_bytes = stderr or b""
    stderr_str = stderr_bytes.decode('utf-8', errors='replace')
    with open(run_path + "/stderr.log", "w", encoding="utf-8", newline='') as f:
        if stderr_str.strip():
            f.write(stderr_str)
        else:
            f.write("(stderr is empty)")


def terminate_simulator(proc: subprocess.Popen) -> bytes | None:
    """terminate the simulator and return whatever stderr was collected

    stdout is redirected to DEVNULL, so `communicate()` returns `None` for it; only stderr is relevant here.
    """
    try:
        proc.terminate()
    except Exception as e:
        sys_log.warning(f"Terminate simulator failed with error: {e}")
        # the process may have exited between communicate() and terminate()
        pass
    try:
        _, stderr = proc.communicate(timeout=1)
    except subprocess.TimeoutExpired:
        proc.kill()
        _, stderr = drain_after_kill(proc)
    return stderr


def launch_sim_impl(arguments: dict[str, Any], design_man: DesignManager, run_man: RunManager, console: Console)\
        -> tuple[bool, str, str]:
    """launch simulator implementation"""
    func_name = TOOL_NAME_LAUNCH_SIM
    run_id: int = -1
    run_path: str = ""
    try:
        design_id = arguments["design_id"]
        design_rev = arguments["design_rev"]
        """check the design"""
        if_success, design, get_info = design_man.get_design(design_id, design_rev)
        if not if_success or design is None:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                          f"`{SIM_RUN_NAME}` is not created. Launch failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                          f"`{SIM_RUN_NAME}` is not created. Launch failed", style="bold red")
            return False, FAIL_LABEL, (f"Design (id: {design_id}, rev: {design_rev}) is not found, detail: {get_info}. "
                                       f"`{SIM_RUN_NAME}` is not created. Launch failed")
        if design["status"] != DesignStatus.READY:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev}) is in status `{design['status'].value}`. Only a design in "
                          f"status `{DESIGN_READY_LABEL}` can be simulated. `{SIM_RUN_NAME}` is not created. Launch failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev}) is in status `{design['status'].value}`. Only a design in "
                          f"status `{DESIGN_READY_LABEL}` can be simulated. `{SIM_RUN_NAME}` is not created. Launch failed",
                          style="bold red")
            return False, FAIL_LABEL, (f"Design (id: {design_id}, rev: {design_rev}) is in status `{design['status'].value}`. Only a "
                                       f"design in status `{DESIGN_READY_LABEL}` can be simulated. `{SIM_RUN_NAME}` is not created. "
                                       f"Launch failed")
        design_path = str(AGENT_PATH / SESSION_PATH / run_man.session_uuid / f"{SIM_DESIGN_NAME}{design_id}" / f"{design_rev}")
        if not os.path.exists(design_path):
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev})'s path doesn't exist. `{SIM_RUN_NAME}` is not created. "
                          f"Launch failed")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Design (id: {design_id}, rev: {design_rev})'s path doesn't exist. `{SIM_RUN_NAME}` is not created. "
                          f"Launch failed", style="bold red")
            return False, FAIL_LABEL, (f"Design (id: {design_id}, rev: {design_rev})'s path doesn't exist. `{SIM_RUN_NAME}` "
                                       f"is not created. Launch failed")
        """validate run-level parameters"""
        if_success, video_in_path, video_info = normalize_video_in_path(arguments.get("video_in_path"))
        if not if_success:
            sys_log.error(f"{func_name} {FAIL_LABEL}: {video_info}. `{SIM_RUN_NAME}` is not created. Launch failed")
            console.print(f"{func_name} {FAIL_LABEL}: {video_info}. `{SIM_RUN_NAME}` is not created. Launch failed",
                          style="bold red")
            return False, FAIL_LABEL, f"{video_info}. `{SIM_RUN_NAME}` is not created. Launch failed"
        if_success, cuda_device, cuda_info = validate_cuda_device(arguments.get("cuda_device"))
        if not if_success:
            sys_log.error(f"{func_name} {FAIL_LABEL}: {cuda_info}. `{SIM_RUN_NAME}` is not created. Launch failed")
            console.print(f"{func_name} {FAIL_LABEL}: {cuda_info}. `{SIM_RUN_NAME}` is not created. Launch failed",
                          style="bold red")
            return False, FAIL_LABEL, f"{cuda_info}. `{SIM_RUN_NAME}` is not created. Launch failed"
        """reserve run before launch so its log folder exists and the run is visible while running"""
        run = RunInsert(
            design_id=design_id,
            design_rev=design_rev,
            subject=arguments["subject"],
            description=arguments["description"],
            status=RunStatus.PENDING
        )
        if_success, run_id, reserve_info = run_man.reserve_run(run)
        if not if_success:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run with design (id: {design_id}, rev: {design_rev}) could not be reserved. "
                          f"Launch failed. Manage run failed with error: {reserve_info}")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run with design (id: {design_id}, rev: {design_rev}) could not be reserved. "
                          f"Launch failed. Manage run failed with error: {reserve_info}", style="bold red")
            return False, FAIL_LABEL, (f"Simulation run with design (id: {design_id}, rev: {design_rev}) could not be "
                                       f"reserved. Launch failed. Manage run failed with error: {reserve_info}")
        run_path = str(AGENT_PATH / SESSION_PATH / run_man.session_uuid / f"{SIM_RUN_NAME}{run_id}")
        os.makedirs(run_path, exist_ok=True)
        simulator_log_path = os.path.join(run_path, "simulator.log")
        if_success, configs, config_info = prepare_run_config(run_path, design_path, video_in_path, cuda_device)
        if not if_success:
            run_man.update_run_status(run_id, RunStatus.RUNTIME_ERROR)
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) could not "
                          f"prepare its run config. Launch failed. Detail: {config_info}")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) could not "
                          f"prepare its run config. Launch failed. Detail: {config_info}", style="bold red")
            return False, FAIL_LABEL, (f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) "
                                       f"could not prepare its run config. Launch failed. Detail: {config_info}")
        if_success, update_info = run_man.update_run_status(run_id, RunStatus.RUNNING)
        if not if_success:
            run_man.update_run_status(run_id, RunStatus.RUNTIME_ERROR)
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) could not "
                          f"enter RUNNING state. Launch failed. Manage run failed with error: {update_info}")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) could not "
                          f"enter RUNNING state. Launch failed. Manage run failed with error: {update_info}",
                          style="bold red")
            return False, FAIL_LABEL, (f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: "
                                       f"{design_rev}) could not enter RUNNING state. Launch failed. Manage run failed "
                                       f"with error: {update_info}")
        sys_log.debug(f"{func_name}: {SIM_RUN_NAME} {run_id} reserved, simulator log: {simulator_log_path}")
        console.print(f"{func_name}: {SIM_RUN_NAME} {run_id} reserved, simulator log: {simulator_log_path}",
                      style="bright_black")
        """launch simulation"""
        sys_log.debug(f"{func_name}: simulation with design (id: {design_id}, rev: {design_rev}) start")
        console.print(f"{func_name}: simulation with design (id: {design_id}, rev: {design_rev}) start", style="bright_black")
        proc = subprocess.Popen([run_man.simulator_path + '/TECoSim', configs, "--log-file", simulator_log_path],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        try:
            _, stderr = proc.communicate(timeout=run_man.time_out if run_man.time_out > 0 else SIMULATOR_TIMEOUT_DEFAULT_S)
            sim_re = subprocess.CompletedProcess(proc.args, proc.returncode, None, stderr)
        # user cancel simulation
        # only dump the log (if run reserved)
        except KeyboardInterrupt:
            stderr = terminate_simulator(proc)
            if_success, update_info = run_man.update_run_status(run_id, RunStatus.CANCELLED)
            if not if_success:
                sys_log.error(f"{func_name} {CANCELLED_LABEL}: "
                              f"Simulation run with design (id: {design_id}, rev: {design_rev}) is cancelled "
                              f"by user. Simulator interrupted. Manage run failed with error: {update_info}")
                console.print(f"{func_name} {CANCELLED_LABEL}: "
                              f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) is cancelled "
                              f"by user. Simulator interrupted. Manage run failed with error: {update_info}", style="bold red")
                return False, CANCELLED_LABEL, (f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) "
                                                f"is cancelled by user. Simulator interrupted. Manage run failed with error: {update_info}")
            save_simulator_stderr(run_path, stderr)
            sys_log.error(f"{func_name} {CANCELLED_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) is cancelled "
                          f"by user. Simulator interrupted")
            console.print(f"{func_name} {CANCELLED_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) is cancelled "
                          f"by user. Simulator interrupted", style="bold red")
            return False, CANCELLED_LABEL, (f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) "
                                            f"is cancelled by user. Simulator interrupted")
        # simulation time out
        # 1) dump the log (if run reserved)
        # 2) TODO: manage other raw data (if run reserved)
        except subprocess.TimeoutExpired:
            stderr = terminate_simulator(proc)
            if_success, update_info = run_man.update_run_status(run_id, RunStatus.TIMEOUT)
            if not if_success:
                sys_log.error(f"{func_name} {TIMEOUT_LABEL}: "
                              f"Simulation run with design (id: {design_id}, rev: {design_rev}) is timeout > {run_man.time_out} s. "
                              f"Simulator interrupted. Manage run failed with error: {update_info}")
                console.print(f"{func_name} {TIMEOUT_LABEL}: "
                              f"Simulation run with design (id: {design_id}, rev: {design_rev}) is timeout > {run_man.time_out} s. "
                              f"Simulator interrupted. Manage run failed with error: {update_info}", style="bold red")
                return False, TIMEOUT_LABEL, (f"Simulation run with design (id: {design_id}, rev: {design_rev}) is timeout > "
                                              f"{run_man.time_out} s. Simulator interrupted. Manage run failed with error: {update_info}")
            save_simulator_stderr(run_path, stderr)
            sys_log.error(f"{func_name} {TIMEOUT_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) is timeout > "
                          f"{run_man.time_out} s. Simulator interrupted")
            console.print(f"{func_name} {TIMEOUT_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) is timeout > "
                          f"{run_man.time_out} s. Simulator interrupted", style="bold red")
            return False, TIMEOUT_LABEL, (f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) "
                                          f"is timeout > {run_man.time_out} s. Simulator interrupted")
        # python wrapper runtime error
        # 1) dump the log (if run reserved)
        # 2) TODO: manage other raw data (if run reserved)
        except Exception as e:
            stderr = terminate_simulator(proc)
            if_success, update_info = run_man.update_run_status(run_id, RunStatus.RUNTIME_ERROR)
            if not if_success:
                sys_log.error(f"{func_name} {FAIL_LABEL}: "
                              f"Simulation run with design (id: {design_id}, rev: {design_rev}) failed with python wrapper "
                              f"runtime error {e}. Simulator interrupted. Manage run failed with error: {update_info}")
                console.print(f"{func_name} {FAIL_LABEL}: "
                              f"Simulation run with design (id: {design_id}, rev: {design_rev}) failed with python wrapper "
                              f"runtime error {e}. Simulator interrupted. Manage run failed with error: {update_info}", style="bold red")
                return False, FAIL_LABEL, (f"Simulation run with design (id: {design_id}, rev: {design_rev}) failed with "
                                           f"python wrapper runtime error {e}. Simulator interrupted. Manage run failed "
                                           f"with error: {update_info}")
            save_simulator_stderr(run_path, stderr)
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) failed with "
                          f"python wrapper runtime error {e}. Simulator interrupted")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) failed with "
                          f"python wrapper runtime error {e}. Simulator interrupted", style="bold red")
            return False, FAIL_LABEL, (f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) "
                                       f"failed with python wrapper runtime error {e}. Simulator interrupted")
        """check status"""
        sys_log.debug(f"{func_name}: Simulation run with design (id: {design_id}, rev: {design_rev}) end")
        console.print(f"{func_name}: Simulation run with design (id: {design_id}, rev: {design_rev}) end", style="bright_black")
        # simulator runtime error
        # 1) dump the log (if run reserved)
        # 2) TODO: manage other raw data (if run reserved)
        if sim_re.returncode != 0:
            if_success, update_info = run_man.update_run_status(run_id, RunStatus.RUNTIME_ERROR)
            if not if_success:
                sys_log.error(f"{func_name} {FAIL_LABEL}: "
                              f"Simulation run with design (id: {design_id}, rev: {design_rev}) failed with simulator "
                              f"runtime error. Simulator interrupted. Manage run failed with error: {update_info}")
                console.print(f"{func_name} {FAIL_LABEL}: "
                              f"Simulation run with design (id: {design_id}, rev: {design_rev}) failed with simulator "
                              f"runtime error. Simulator interrupted. Manage run failed with error: {update_info}", style="bold red")
                return False, FAIL_LABEL, (f"Simulation run with design (id: {design_id}, rev: {design_rev}) failed with "
                                           f"simulator runtime error. Simulator interrupted. Manage run failed with error: {update_info}")
            save_simulator_stderr(run_path, stderr)
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) failed with "
                          f"simulator runtime error. Simulator interrupted")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) failed with "
                          f"simulator runtime error. Simulator interrupted", style="bold red")
            return False, FAIL_LABEL, (f"Simulation run (id: {run_id}) with design (id: {design_id}, rev: {design_rev}) "
                                       f"failed with simulator runtime error. Simulator interrupted")
        # no error
        # 1) dump the log (if run reserved)
        # 2) TODO: manage other raw data (if run reserved)
        if_success, update_info = run_man.update_run_status(run_id, RunStatus.DONE)
        if not if_success:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run with design (id: {design_id}, rev: {design_rev}) exits without error. Manage "
                          f"run failed with error: {update_info}")
            console.print(f"{func_name} {FAIL_LABEL}: "
                          f"Simulation run with design (id: {design_id}, rev: {design_rev}) exits without error. Manage "
                          f"run failed with error: {update_info}", style="bold red")
            return False, FAIL_LABEL, (f"Simulation run with design (id: {design_id}, rev: {design_rev}) exits without error. "
                                       f"Manage run failed with error: {update_info}")
        save_simulator_stderr(run_path, stderr)
        sys_log.debug(f"{func_name} {SUCCESS_LABEL}: "
                      f"Simulation run with design (id: {design_id}, rev: {design_rev}) exits without error")
        console.print(f"{func_name} {SUCCESS_LABEL}: "
                      f"Simulation run with design (id: {design_id}, rev: {design_rev}) exits without error", style="bright_black")
        return True, SUCCESS_LABEL, f"Simulation run with design (id: {design_id}, rev: {design_rev}) exits without error"

    except Exception as e:
        if run_id > 0:
            if_success, run, _ = run_man.get_run(run_id)
            if if_success and run is not None and run["status"] in (RunStatus.PENDING, RunStatus.RUNNING):
                run_man.update_run_status(run_id, RunStatus.RUNTIME_ERROR)
                if run_path:
                    try:
                        save_simulator_stderr(run_path, b"")
                    except Exception as save_error:
                        sys_log.error(f"{func_name} {FAIL_LABEL}: Failed to save stderr log of run {run_id} with "
                                      f"error: {save_error}")
        sys_log.error(f"{func_name} {FAIL_LABEL}: Launch simulator failed with error: {e}")
        console.print(f"{func_name} {FAIL_LABEL}: Launch simulator failed with error: {e}", style="bold red")
        return False, FAIL_LABEL, e.__str__()


def read_log_impl(arguments: dict[str, Any], run_man: RunManager, file_mb_limit: int, llm_kb_limit: int, console: Console)\
        -> tuple[bool, str, str, int, str]:
    """implementation of reading log of simulator run"""
    func_name = TOOL_NAME_READ_LOG
    try:
        """check the run"""
        run_id = arguments["run_id"]
        if_success, run, get_info = run_man.get_run(run_id)
        if not if_success or run is None:
            sys_log.error(f"{func_name} {FAIL_LABEL}: Run with id: {run_id} doesn't exist, detail: {get_info}")
            console.print(f"{func_name} {FAIL_LABEL}: Run with id: {run_id} doesn't exist, detail: {get_info}",
                          style="bold red")
            return False, FAIL_LABEL, f"Run with id: {run_id} doesn't exist", -1, "(None)"
        run_path = str(AGENT_PATH / SESSION_PATH / run_man.session_uuid / f"{SIM_RUN_NAME}{run_id}")
        if not os.path.exists(run_path):
            sys_log.error(f"{func_name} {FAIL_LABEL}: Run with id: {run_id} exists, but its path doesn't exist")
            console.print(f"{func_name} {FAIL_LABEL}: Run with id: {run_id} exists, but its path doesn't exist", style="bold red")
            return False, FAIL_LABEL, f"Run with id: {run_id} exists, but its path doesn't exist", -1, "(None)"
        """resolve and validate the log type before touching the filesystem"""
        log_type = str(arguments["log_type"]).lower()
        log_files = {
            "simulator": "simulator.log",
            "stderr": "stderr.log",
        }
        if log_type not in log_files:
            sys_log.error(f"{func_name} {FAIL_LABEL}: Invalid log type: {log_type}")
            console.print(f"{func_name} {FAIL_LABEL}: Invalid log type: {log_type}", style="bold red")
            return False, FAIL_LABEL, f"Invalid log type: {log_type}", -1, "(None)"
        log_path = os.path.join(run_path, log_files[log_type])
        if not os.path.isfile(log_path):
            if log_type == "simulator":
                detail = (f"Simulator log for run {run_id} is not available. The simulator may have failed to create "
                          f"the extra log file; check the run status and stderr log")
            else:
                detail = f"Log with type: {log_type} for run {run_id} is not available"
            sys_log.error(f"{func_name} {FAIL_LABEL}: {detail}")
            console.print(f"{func_name} {FAIL_LABEL}: {detail}", style="bold red")
            return False, FAIL_LABEL, detail, -1, "(None)"
        """check the file size"""
        file_size = os.path.getsize(log_path)
        if file_size > file_mb_limit * 1024 * 1024:
            sys_log.error(f"{func_name} {FAIL_LABEL}: "
                          f"Log with type: {log_type} is larger than {file_mb_limit} MB, please modify the `READ_FILE_MB_LIMIT` "
                          f"in {str(AGENT_PATH / AGENT_CONFIGS_PATH)}")
            console.print(f"{func_name} {FAIL_LABEL}:"
                          f"Log with type: {log_type} is larger than {file_mb_limit} MB, please modify the `READ_FILE_MB_LIMIT` "
                          f"in {str(AGENT_PATH / AGENT_CONFIGS_PATH)}", style="bold red")
            return False, FAIL_LABEL, (f"Log with type: {log_type} is larger than {file_mb_limit} MB, user should modify the "
                                       f"`READ_FILE_MB_LIMIT` in {str(AGENT_PATH / AGENT_CONFIGS_PATH)}"), -1, "(None)"
        """read the log"""
        with open(log_path, 'r', encoding=READ_LOG_ENCODING_DEFAULT) as f:
            log_content = f.read()
        if log_type == "simulator":
            clean_line = clean_simulator_log(log_content)
        else:
            clean_line = clean_stderr_log(log_content)
        total_line_num = len(clean_line)
        """prepare the content"""
        read_line_num: int | None = arguments.get("line_num")
        if read_line_num is not None and read_line_num > READ_LOG_MAX_LINE:
            sys_log.error(f"{func_name} {FAIL_LABEL}: Invalid line num: {read_line_num} > {READ_LOG_MAX_LINE}")
            console.print(f"{func_name} {FAIL_LABEL}: Invalid line num: {read_line_num} > {READ_LOG_MAX_LINE}",
                          style="bold red")
            return False, FAIL_LABEL, f"Invalid line num: {read_line_num} > {READ_LOG_MAX_LINE}", -1, "(None)"
        offset_line_num = arguments.get("offset", 0)
        method = str(arguments["method"]).lower()
        byte_limit = llm_kb_limit * 1024
        start_line = 1
        line_truncated = False
        if method == "from_top":
            if read_line_num is None:
                sys_log.error(f"{func_name} {FAIL_LABEL}: Line num can't be empty")
                console.print(f"{func_name} {FAIL_LABEL}: Line num can't be empty", style="bold red")
                return False, FAIL_LABEL, f"Line num can't be empty", -1, "(None)"
            if read_line_num < 1:
                sys_log.error(f"{func_name} {FAIL_LABEL}: Invalid line num: {read_line_num} < 1")
                console.print(f"{func_name} {FAIL_LABEL}: Invalid line num: {read_line_num} < 1", style="bold red")
                return False, FAIL_LABEL, f"Invalid line num: {read_line_num} < 1", -1, "(None)"
            start_line = 1
            if total_line_num > read_line_num:
                line_truncated = True
            end_idx = min(read_line_num, total_line_num) - 1
            log_str, byte_truncated, read_lines = read_line_with_limit(clean_line, 0, end_idx, byte_limit, 'utf-8')
        elif method == "from_bottom":
            if read_line_num is None:
                sys_log.error(f"{func_name} {FAIL_LABEL}: Line num can't be empty")
                console.print(f"{func_name} {FAIL_LABEL}: Line num can't be empty", style="bold red")
                return False, FAIL_LABEL, f"Line num can't be empty", -1, "(None)"
            if read_line_num < 1:
                sys_log.error(f"{func_name} {FAIL_LABEL}: Invalid line num: {read_line_num} < 1")
                console.print(f"{func_name} {FAIL_LABEL}: Invalid line num: {read_line_num} < 1", style="bold red")
                return False, FAIL_LABEL, f"Invalid line num: {read_line_num} < 1", -1, "(None)"
            if total_line_num <= read_line_num:
                start_line = 1
                end_idx = total_line_num - 1
            else:
                start_line = total_line_num - read_line_num + 1
                end_idx = total_line_num - 1
                line_truncated = True
            log_str, byte_truncated, read_lines = read_line_with_limit(clean_line, start_line - 1, end_idx, byte_limit, 'utf-8')
        elif method == "offset":
            if read_line_num is None:
                sys_log.error(f"{func_name} {FAIL_LABEL}: Line num can't be empty")
                console.print(f"{func_name} {FAIL_LABEL}: Line num can't be empty", style="bold red")
                return False, FAIL_LABEL, f"Line num can't be empty", -1, "(None)"
            if read_line_num < 1:
                sys_log.error(f"{func_name} {FAIL_LABEL}: Invalid line num: {read_line_num} < 1")
                console.print(f"{func_name} {FAIL_LABEL}: Invalid line num: {read_line_num} < 1", style="bold red")
                return False, FAIL_LABEL, f"Invalid line num: {read_line_num} < 1", -1, "(None)"
            if offset_line_num < 1:
                sys_log.error(f"{func_name} {FAIL_LABEL}: Invalid offset: {offset_line_num} < 1")
                console.print(f"{func_name} {FAIL_LABEL}: Invalid offset: {offset_line_num} < 1", style="bold red")
                return False, FAIL_LABEL, f"Invalid offset: {offset_line_num} < 1", -1, "(None)"
            if offset_line_num > total_line_num:
                sys_log.error(f"{func_name} {FAIL_LABEL}: Invalid offset: {offset_line_num} > total line num {total_line_num}")
                console.print(f"{func_name} {FAIL_LABEL}: Invalid offset: {offset_line_num} > total line num {total_line_num}",
                              style="bold red")
                return False, FAIL_LABEL, f"Invalid offset: {offset_line_num} > total line num {total_line_num}", -1, "(None)"
            start_line = offset_line_num
            end_idx = min(offset_line_num - 1 + read_line_num, total_line_num) - 1
            if end_idx < total_line_num - 1:
                line_truncated = True
            log_str, byte_truncated, read_lines = read_line_with_limit(clean_line, start_line - 1, end_idx, byte_limit, 'utf-8')
        elif method == "all":
            log_str, byte_truncated, read_lines = read_line_with_limit(clean_line, 0, total_line_num - 1, byte_limit, 'utf-8')
        else:
            return False, FAIL_LABEL, f"Invalid method type: {method}", -1, "(None)"

        truncated = byte_truncated or line_truncated
        # TODO: log path is hidden to LLM because maybe manage simulation to avoid the concept of this session?
        formatted = format_file_for_llm(clean_line, "(Hidden)", start_line, read_lines, total_line_num, truncated)
        if not byte_truncated:
            sys_log.debug(f"{func_name} {SUCCESS_LABEL}: Run id: {run_id} "
                          f"type: {log_type}, method: {method}, total line: {total_line_num}, read-in line: {read_line_num}, "
                          f"offset: {offset_line_num}")
            console.print(f"{func_name} {SUCCESS_LABEL}: Run id: {run_id} "
                                   f"Type: {log_type}, method: {method}, total line: {total_line_num}, read-in line: {read_line_num}, "
                                   f"offset: {offset_line_num}", style="bright_black")
            return True, SUCCESS_LABEL, "", total_line_num, formatted
        else:
            sys_log.warning(f"{func_name} {TRUNCATED_LABEL}: Run id: {run_id} "
                            f"type: {log_type}, method: {method}, total line: {total_line_num}, read-in line: {read_line_num}, "
                            f"offset: {offset_line_num}, actual read-in line: {read_lines}. Target read-in part is larger than "
                            f"{llm_kb_limit} KB and truncated, please modify the `READ_FILE_LLM_KB_LIMIT` "
                            f"in {str(AGENT_PATH / AGENT_CONFIGS_PATH)}")
            console.print(f"{func_name} {TRUNCATED_LABEL}: Run id: {run_id} "
                          f"Type: {log_type}, method: {method}, total line: {total_line_num}, read-in line: {read_line_num}, "
                          f"offset: {offset_line_num}, actual read-in line: {read_lines}. Target read-in part is "
                          f"larger than {llm_kb_limit} KB and truncated, please modify the `READ_FILE_LLM_KB_LIMIT` "
                          f"in {str(AGENT_PATH / AGENT_CONFIGS_PATH)}", style="bold yellow")
            return True, TRUNCATED_LABEL, (f"Target read-in part is larger than {llm_kb_limit} KB and truncated, user should "
                                           f"modify the `READ_FILE_LLM_KB_LIMIT` in {str(AGENT_PATH / AGENT_CONFIGS_PATH)}"), read_lines, formatted
    except Exception as e:
        sys_log.error(f"{func_name} {FAIL_LABEL}: Read log failed with error: {e}")
        console.print(f"{func_name} {FAIL_LABEL}: Read log failed with error: {e}", style="bold red")
        return False, FAIL_LABEL, e.__str__(), -1, "(None)"
