from PyQt6.QtWidgets import QWidget, QFileDialog, QMessageBox
from PyQt6.QtCore import Qt, QEvent, QFile
from PyQt6.QtGui import QPixmap
from PyQt6 import QtWidgets

from functools import partial
from glob import glob
from PIL import Image
import os

from jomp.ui import AppUI
from jomp.config import (
    DEFAULT_COLORS,
    load_config,
    save_config,
    slot_dirname,
)
from jomp.func import (
    convert_size,
    getModifyDate,
    format_res,
    viewFile,
    showInExplorer,
    isAccepted,
    move_unique,
)


class app(QWidget):
    tags = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "Space", "Enter"]

    keys = [
        Qt.Key.Key_1,
        Qt.Key.Key_2,
        Qt.Key.Key_3,
        Qt.Key.Key_4,
        Qt.Key.Key_5,
        Qt.Key.Key_6,
        Qt.Key.Key_7,
        Qt.Key.Key_8,
        Qt.Key.Key_9,
        Qt.Key.Key_0,
        Qt.Key.Key_Space,
        Qt.Key.Key_Return,
    ]

    image_extensions = [
        "jpg",
        "jpeg",
        "png",
        "jfif",
        "bmp",
        "gif",
        "pbm",
        "pgm",
        "ppm",
        "xbm",
        "xpm",
        "webp",
    ]

    def __init__(self, initial_dir=None):
        super().__init__()
        self.ui = AppUI()
        self.ui.setupUi(self)

        self.image_list, self.folders = [], {}
        self.image_id, self.img_count = 0, 0
        self.image, self.scene = None, None
        self.path, self.image_path = "", ""
        self.initial_dir = initial_dir
        self.undo_stack = []  # {origin, staged, tag}
        self.colors = dict(DEFAULT_COLORS)
        self.staging_enabled = True
        self.staging_root = os.path.expanduser("~/Desktop/.staging")

        self.setChildrenFocusPolicy(Qt.FocusPolicy.ClickFocus)

        self.ui.path_btn.clicked.connect(self.selectFolder)
        self.ui.btn_next.clicked.connect(partial(self.changeImage, 1))
        self.ui.btn_prev.clicked.connect(partial(self.changeImage, -1))
        self.ui.btn_del.clicked.connect(self.deleteImage)
        self.ui.btn_staging.toggled.connect(self.on_staging_toggled)
        self.ui.btn_commit.clicked.connect(self.commit_current_hint)
        self.ui.btn_commit_all.clicked.connect(self.commit_all)
        self.ui.btn_undo.clicked.connect(self.undo_last)
        self.ui.btn_other.clicked.connect(partial(self.move2folder, folder="Other"))
        self.ui.btn_other.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.ui.btn_other.customContextMenuRequested.connect(
            partial(self.move2folder, folder="Other", change=True)
        )

        self.ui.canvas.setMouseTracking(True)
        self.ui.canvas.viewport().installEventFilter(self)

        self.ui.canvas.dropEvent = self.open_dnd
        self.ui.canvas.dragEnterEvent = lambda e: (
            e.accept() if isAccepted(e) else e.ignore()
        )

        self.buttons = [
            self.ui.bt1,
            self.ui.bt2,
            self.ui.bt3,
            self.ui.bt4,
            self.ui.bt5,
            self.ui.bt6,
            self.ui.bt7,
            self.ui.bt8,
            self.ui.bt9,
            self.ui.bt0,
            self.ui.btS,
            self.ui.btE,
        ]

        for btn, tag in zip(self.buttons, self.tags):
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.clicked.connect(partial(self.move2folder, folder=tag))
            btn.customContextMenuRequested.connect(
                partial(self.move2folder, folder=tag, change=True)
            )

        self.load_persisted()
        self.refresh_all_buttons()

        start = initial_dir or self._cfg_last_source
        if start and os.path.isdir(start):
            self.checkPath(start)

    def load_persisted(self):
        cfg = load_config()
        self.staging_enabled = cfg["staging_enabled"]
        self.staging_root = os.path.expanduser(cfg["staging_root"])
        self.colors.update(cfg["colors"])
        self.folders = dict(cfg["folders"])
        self._cfg_last_source = cfg["last_source_dir"]
        if cfg["other_path"]:
            self.folders["Other"] = cfg["other_path"]
        self.ui.btn_staging.setChecked(self.staging_enabled)
        os.makedirs(self.staging_root, exist_ok=True)

    def persist(self):
        save_config(
            folders={k: v for k, v in self.folders.items() if k != "Other"},
            staging_enabled=self.staging_enabled,
            staging_root=self.staging_root,
            last_source_dir=self.path or self._cfg_last_source,
            colors=self.colors,
            other_path=self.folders.get("Other", ""),
        )

    def on_staging_toggled(self, checked):
        self.staging_enabled = checked
        self.persist()
        self.refresh_all_buttons()

    def setChildrenFocusPolicy(self, policy):
        def recursiveSetChildFocusPolicy(parentQWidget):
            for childQWidget in parentQWidget.findChildren(QtWidgets.QWidget):
                childQWidget.setFocusPolicy(policy)
                recursiveSetChildFocusPolicy(childQWidget)

        recursiveSetChildFocusPolicy(self)

    def selectFolder(self):
        self.checkPath(self.pickDirectory())

    def pickDirectory(self, text="Select Directory"):
        start = self.path or self.initial_dir or self._cfg_last_source or ""
        return str(QFileDialog.getExistingDirectory(self, text, start))

    def open_dnd(self, event):
        path = isAccepted(event)
        if path:
            self.checkPath(path)

    def checkPath(self, folder):
        if folder == "":
            return None

        self.path = folder
        self._cfg_last_source = folder
        self.persist()
        patterns = []
        for ext in self.image_extensions:
            patterns.extend(glob(f"{self.path}/*.{ext}"))
            patterns.extend(glob(f"{self.path}/*.{ext.upper()}"))
        # also bare *ext from original (no dot) for parity
        for ext in self.image_extensions:
            patterns.extend(glob(f"{self.path}/*{ext}"))

        self.image_list = sorted(
            {p.replace("\\", "/") for p in patterns if os.path.isfile(p)},
            reverse=True,
        )
        self.img_count, self.image_id = len(self.image_list), 0
        self.ui.path_text.setText(f"path: {self.path} ({self.img_count} photo)")

        if self.img_count == 0:
            return None

        self.displayImg()

    def deleteImage(self):
        if self.img_count > 0:
            if self.image:
                self.image.close()
            del_img = self.image_list.pop(self.image_id)
            self.img_count = len(self.image_list)

            if self.image_id == self.img_count:
                self.image_id -= 1
            if self.img_count > 0:
                self.displayImg()
            else:
                self.clearPreview()

            if (
                QtWidgets.QApplication.keyboardModifiers()
                == Qt.KeyboardModifier.ControlModifier
            ):
                os.remove(del_img)
            else:
                QFile.moveToTrash(del_img)

    def clearPreview(self):
        if self.scene:
            self.scene.clear()
        self.ui.canvas.viewport().update()
        self.ui.path_text.setText(f"File: Null\nPath: {self.path}")
        self.ui.info_text.setText(
            f"Image {self.image_id + 1} / {self.img_count}\n[ all files sorted ]"
        )

    def displayImg(self):
        if self.img_count <= 0:
            return None

        self.image_path = self.image_list[self.image_id]

        if os.path.isfile(self.image_path):
            w, h = self.ui.canvas.width(), self.ui.canvas.height()
            self.scene = QtWidgets.QGraphicsScene(self)
            pixmap = QPixmap(self.image_path)
            scaled_pixmap = pixmap.scaled(
                w,
                h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

            item = QtWidgets.QGraphicsPixmapItem(scaled_pixmap)
            self.scene.addItem(item)
            self.ui.canvas.setScene(self.scene)
            mode = "STAGING" if self.staging_enabled else "DIRECT"
            self.ui.path_text.setText(
                f"File: {os.path.basename(self.image_path)}\n"
                f"Path: {self.path}\n"
                f"Mode: {mode}\n"
                f"Staging: {self.staging_root}"
            )

            try:
                if self.image:
                    self.image.close()
                self.image = Image.open(self.image_path)
                self.ui.info_text.setText(
                    f"Image {self.image_id + 1} / {self.img_count}\n"
                    + f"Res: {' × '.join([str(i) for i in self.image.size])}\n"
                    + f"Size: {convert_size(os.path.getsize(self.image_path))}\n"
                    + f"Date: {getModifyDate(self.image_path)}"
                    + f"\n\nQuality: {format_res(self.image.size, print_name=True)}"
                )
            except OSError:
                self.ui.info_text.setText(
                    f"Image {self.image_id + 1} / {self.img_count}\nRes: Null\n"
                    + f"Size: {convert_size(os.path.getsize(self.image_path))}\nDate: Null\n"
                    + "[ corrupted image file ]"
                )

            self.ui.info_text.setCursor(Qt.CursorShape.IBeamCursor)

    def eventFilter(self, source, event):
        if event.type() == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton:
                viewFile(self.image_path)
            elif event.button() == Qt.MouseButton.RightButton:
                showInExplorer(self.image_path)

        return super().eventFilter(source, event)

    def changeImage(self, order):
        self.image_id += order

        if self.image_id == self.img_count:
            self.image_id = 0
        elif self.image_id < 0:
            self.image_id = self.img_count - 1

        self.displayImg()

    def staging_dir_for(self, tag: str) -> str:
        final = self.folders.get(tag, "")
        name = slot_dirname(final, tag)
        path = os.path.join(self.staging_root, name)
        os.makedirs(path, exist_ok=True)
        return path

    def staged_count(self, tag: str) -> int:
        if tag not in self.folders and tag != "Other":
            return 0
        d = self.staging_dir_for(tag)
        if not os.path.isdir(d):
            return 0
        return sum(1 for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)))

    def refresh_button(self, tag: str):
        color = self.colors.get(tag, "#666666")
        count = self.staged_count(tag) if self.staging_enabled else 0
        final = self.folders.get(tag, "")
        label = os.path.basename(final.rstrip(os.sep)) if final else "(unset)"

        if tag == "Other":
            btn = self.ui.btn_other
            key_label = "O"
        else:
            btn = self.buttons[self.tags.index(tag)]
            key_label = tag

        badge = f" [{count}]" if count else ""
        mode_hint = "→stage" if self.staging_enabled else "→final"
        btn.setText(f"{key_label}: {label}{badge}\n{mode_hint}")

        # Soft tint; stronger border when items are staged
        border = "3px" if count else "2px"
        btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {color}33;
                border: {border} solid {color};
                border-radius: 6px;
                padding: 4px;
                text-align: center;
            }}
            QPushButton:hover {{
                background-color: {color}55;
            }}
            """
        )

    def refresh_all_buttons(self):
        for tag in self.tags:
            self.refresh_button(tag)
        self.refresh_button("Other")
        self.ui.btn_staging.setText(
            "Staging ON" if self.staging_enabled else "Staging OFF"
        )

    def ensure_bound(self, folder: str, change: bool = False) -> bool:
        modifier = QtWidgets.QApplication.keyboardModifiers()
        need_pick = (
            change
            or folder not in self.folders
            or modifier
            in (Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier)
        )
        if need_pick:
            title = (
                "Select Other directory"
                if folder == "Other"
                else "Select target directory"
            )
            path = self.pickDirectory(title)
            if path == "":
                return False
            self.folders[folder] = path
            self.persist()
            self.refresh_button(folder)
        return folder in self.folders

    def move2folder(self, folder, change=False):
        if not self.ensure_bound(folder, change=change):
            return None

        if self.img_count <= 0:
            return None

        if self.image:
            self.image.close()

        img_pth = self.image_list.pop(self.image_id)
        origin_dir = self.path

        if self.staging_enabled:
            dest_dir = self.staging_dir_for(folder)
        else:
            dest_dir = self.folders[folder]

        new_pth = move_unique(img_pth, dest_dir)
        self.undo_stack.append(
            {"origin_dir": origin_dir, "staged": new_pth, "tag": folder}
        )

        self.img_count = len(self.image_list)
        if self.image_id == self.img_count:
            self.image_id -= 1
        if self.img_count > 0:
            self.displayImg()
        else:
            self.clearPreview()

        self.refresh_button(folder)

    def commit_slot(self, tag: str) -> int:
        if tag not in self.folders:
            return 0
        final = self.folders[tag]
        staged = self.staging_dir_for(tag)
        if not os.path.isdir(staged):
            return 0
        moved = 0
        for name in list(os.listdir(staged)):
            src = os.path.join(staged, name)
            if not os.path.isfile(src):
                continue
            move_unique(src, final)
            moved += 1
        self.refresh_button(tag)
        return moved

    def commit_current_hint(self):
        """Commit the most recently used slot, else prompt via last undo tag."""
        if self.undo_stack:
            tag = self.undo_stack[-1]["tag"]
            n = self.commit_slot(tag)
            self._toast(f"Committed {n} file(s) → {self.folders.get(tag, tag)}")
        else:
            # commit any non-empty slots one by one if no undo hint
            total = self.commit_all(silent=True)
            self._toast(f"Committed {total} file(s) total")

    def commit_all(self, silent=False) -> int:
        total = 0
        for tag in list(self.folders.keys()):
            total += self.commit_slot(tag)
        if not silent:
            self._toast(f"Committed {total} file(s) to final folders")
        self.refresh_all_buttons()
        return total

    def undo_last(self):
        if not self.undo_stack:
            self._toast("Nothing to undo")
            return
        op = self.undo_stack.pop()
        staged = op["staged"]
        origin = op["origin_dir"]
        tag = op["tag"]
        if not os.path.isfile(staged):
            self._toast("Undo target missing on disk")
            self.refresh_button(tag)
            return
        restored = move_unique(staged, origin)
        # reinsert into current session if viewing that origin
        if self.path == origin:
            self.image_list.insert(self.image_id, restored)
            self.img_count = len(self.image_list)
            self.displayImg()
        self.refresh_button(tag)
        self._toast(f"Restored {os.path.basename(restored)}")

    def _toast(self, msg: str):
        # lightweight: reuse info footer area without modal spam
        cur = self.ui.info_text.text()
        self.ui.info_text.setText(f"{cur}\n\n• {msg}")

    def keyPressEvent(self, event):
        k = event.key()
        if k == Qt.Key.Key_Delete:
            self.deleteImage()
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_D):
            self.changeImage(1)
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_A):
            self.changeImage(-1)
        elif k == Qt.Key.Key_O:
            self.move2folder("Other")
        elif k == Qt.Key.Key_U:
            self.undo_last()
        elif k == Qt.Key.Key_C and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self.commit_all()
        elif k == Qt.Key.Key_S and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self.ui.btn_staging.toggle()
        elif k in self.keys:
            self.move2folder(self.tags[self.keys.index(k)])
        else:
            QWidget.keyPressEvent(self, event)

    def closeEvent(self, event):
        self.persist()
        pending = sum(self.staged_count(t) for t in self.folders)
        if pending and self.staging_enabled:
            ans = QMessageBox.question(
                self,
                "Staged files remain",
                f"{pending} file(s) still in staging.\nCommit all before quitting?",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel,
            )
            if ans == QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
            if ans == QMessageBox.StandardButton.Yes:
                self.commit_all(silent=True)
        super().closeEvent(event)
