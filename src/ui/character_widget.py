"""Animated desktop character widget with procedural and native SVG companions."""

from __future__ import annotations

import copy
import logging
import math
import random
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from PySide6.QtCore import QByteArray, QElapsedTimer, Qt, QTimer, QPointF, QRectF, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QMovie,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QBrush,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtWidgets import QGraphicsScene, QLabel, QWidget

from src.config import ASSETS_DIR
from src.characters import CHARACTER_BY_ID, DOOM_ROBOT_ID, get_character

_LOGGER = logging.getLogger(__name__)
VALID_STATES = (
    "idle",
    "waving",
    "walking",
    "thinking",
    "talking",
    "happy",
    "excited",
    "curious",
    "error",
    "sleeping",
)

STATE_EXPRESSIONS = {
    "idle": "idle",
    "waving": "happy",
    "walking": "walking",
    "thinking": "working",
    "talking": "working",
    "happy": "happy",
    "excited": "happy",
    "curious": "alert",
    "error": "alert",
    "sleeping": "sleep",
}

CHARACTER_PART_IDS = {
    "kori": {
        "arm_left": "kori-arm-left",
        "arm_right": "kori-arm-right",
        "leg_left": "kori-leg-left",
        "leg_right": "kori-leg-right",
        "tail": "kori-tail",
        "ear_left": "kori-ear-left",
        "ear_right": "kori-ear-right",
    },
    "jellyfish": {
        "arm_left": "jf-arm-left",
        "arm_right": "jf-arm-right",
        "leg_left": "jf-leg-left",
        "leg_right": "jf-leg-right",
    },
    "moss_frog": {
        "arm_left": "arm-l",
        "arm_right": "arm-r",
        "leg_left": "leg-l",
        "leg_right": "leg-r",
    },
    "octopus": {
        "arm_left": "octo-arm-left",
        "arm_right": "octo-arm-right",
        "leg_left": "octo-leg-left",
        "leg_right": "octo-leg-right",
    },
    "owl_scholar": {
        "arm_left": "arm-l",
        "arm_right": "arm-r",
        "leg_left": "leg-l",
        "leg_right": "leg-r",
        "wing": "slateWing",
    },
    "pufferfish": {
        "arm_left": "pf-arm-left",
        "arm_right": "pf-arm-right",
        "leg_left": "pf-leg-left",
        "leg_right": "pf-leg-right",
    },
    "red_panda": {
        "arm_left": "rp-arm-left",
        "arm_right": "rp-arm-right",
        "leg_left": "rp-leg-left",
        "leg_right": "rp-leg-right",
        "tail": "rp-tail",
        "ear_left": "rp-ear-left",
        "ear_right": "rp-ear-right",
    },
    "seahorse": {
        "arm_left": "sr-arm-left",
        "arm_right": "sr-arm-right",
        "leg_left": "sr-leg-left",
        "leg_right": "sr-leg-right",
        "tail": "sr-tail",
    },
    "shiba": {
        "arm_left": "sh-arm-left",
        "arm_right": "sh-arm-right",
        "leg_left": "sh-leg-left",
        "leg_right": "sh-leg-right",
        "tail": "sh-tail",
        "ear_left": "sh-ear-left",
        "ear_right": "sh-ear-right",
    },
    "squirrel": {
        "arm_left": "sq-arm-left",
        "arm_right": "sq-arm-right",
        "leg_left": "sq-leg-left",
        "leg_right": "sq-leg-right",
        "tail": "sq-tail",
        "ear_left": "sq-ear-left",
        "ear_right": "sq-ear-right",
    },
}


@dataclass(frozen=True)
class CharacterMotion:
    bob: float
    speed: float
    walk_bob: float
    arm: float
    leg: float
    tail: float
    ear: float
    phase: float


MOTION_PROFILES = {
    "kori": CharacterMotion(1.8, 1.7, 4.5, 11, 16, 24, 5, 0.2),
    "jellyfish": CharacterMotion(4.0, 1.05, 1.8, 8, 17, 0, 0, 1.1),
    "moss_frog": CharacterMotion(1.3, 2.5, 8.0, 13, 12, 0, 0, 2.3),
    "octopus": CharacterMotion(2.5, 1.45, 3.5, 17, 18, 0, 0, 3.5),
    "owl_scholar": CharacterMotion(1.4, 1.1, 2.5, 12, 7, 0, 4, 4.6),
    "pufferfish": CharacterMotion(3.0, 1.8, 3.0, 15, 10, 0, 0, 5.2),
    "red_panda": CharacterMotion(1.6, 1.6, 4.0, 10, 12, 28, 6, 0.8),
    "seahorse": CharacterMotion(3.5, 1.2, 2.0, 7, 8, 19, 0, 1.8),
    "shiba": CharacterMotion(2.1, 2.35, 6.5, 12, 17, 25, 8, 2.8),
    "squirrel": CharacterMotion(2.8, 2.8, 5.5, 16, 20, 31, 11, 3.9),
}


class CharacterWidget(QWidget):
    """Renders an expressive animated companion character.

    Custom companions use native Qt SVG layers and timed part transforms; Doom's
    robot uses a frame-rate-aware procedural QPainter character with optional GIFs.
    """

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(128, 128)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)

        self._state: str = "idle"
        self._character_id = DOOM_ROBOT_ID
        self._character_scene: QGraphicsScene | None = None
        self._character_viewbox = QRectF()
        self._character_renderers: dict[str, QSvgRenderer] = {}
        self._parts_renderer: QSvgRenderer | None = None
        self._base_svg_item: QGraphicsSvgItem | None = None
        self._part_items: dict[str, QGraphicsSvgItem] = {}
        self._active_expression = "idle"
        self._facing: int = 1  # 1 = right, -1 = left
        self._facing_offset: float = 3.0
        self._hover_amount: float = 0.0
        self._hovered: bool = False
        self._eye_target_x: float = 0.0
        self._eye_target_y: float = 0.0
        self._eye_look_x: float = 0.0
        self._eye_look_y: float = 0.0
        self._zzz_timer: float = 0.0
        self._tick: float = 0.0
        self._blink_timer: float = 0.0
        self._next_blink_at: float = random.uniform(2.8, 5.0)
        self._blink_length: float = 0.14
        self._is_blinking: bool = False
        self._reduced_motion: bool = False
        self._particles: list[dict] = []
        self._pop_energy: float = 0.0
        self._frame_clock = QElapsedTimer()
        self._frame_clock.start()

        # Reusable painter assets to avoid per-frame allocations
        self._body_grad = QLinearGradient(0, -30, 0, 30)
        self._body_grad.setColorAt(0.0, QColor("#3B82F6"))
        self._body_grad.setColorAt(1.0, QColor("#1D4ED8"))
        self._body_pen = QPen(QColor("#93C5FD"), 2.0)
        self._arm_pen = QPen(QColor("#60A5FA"), 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        self._hand_pen = QPen(QColor("#93C5FD"), 1.5)
        self._hand_brush = QColor("#E2E8F0")

        # Optional GIF support
        self._gif_label = QLabel(self)
        self._gif_label.setFixedSize(128, 128)
        self._gif_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._gif_label.hide()
        self._movies: dict[str, QMovie] = {}
        self._load_asset_gifs()

        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._on_tick)
        self._anim_timer.start(50)

    @property
    def character_id(self) -> str:
        return self._character_id

    def set_character(self, character_id: str) -> bool:
        """Select a profile and load its native Qt artwork, if it has custom art."""
        if character_id not in CHARACTER_BY_ID:
            return False

        profile = get_character(character_id)
        scene_data = None
        if profile.asset_folder is not None:
            scene_data = self._build_character_scene(character_id)
            if scene_data is None:
                return False

        for movie in self._movies.values():
            movie.stop()
        self._gif_label.hide()
        self._clear_character_scene()
        self._character_id = character_id
        if scene_data is not None:
            (
                self._character_scene,
                self._character_viewbox,
                self._character_renderers,
                self._parts_renderer,
                self._base_svg_item,
                self._part_items,
            ) = scene_data
            self._set_character_expression(STATE_EXPRESSIONS[self._state])
            self._update_character_pose(0.0)

        if self.isVisible() and not self._reduced_motion:
            self._frame_clock.restart()
            self._anim_timer.setInterval(50 if self._state in ("idle", "sleeping") else 25)
            self._anim_timer.start()
        else:
            self._anim_timer.stop()
        self.update()
        return True

    @staticmethod
    def _sanitize_css(css: str) -> str:
        css = re.sub(r"@import\b[^;]*;", "", css, flags=re.IGNORECASE)

        def keep_local_url(match: re.Match[str]) -> str:
            target = match.group(1).strip().strip("\"'")
            return match.group(0) if target.startswith("#") else "none"

        css = re.sub(r"url\(([^)]*)\)", keep_local_url, css, flags=re.IGNORECASE)
        return css.replace("<", r"\3c ")

    @classmethod
    def _sanitize_svg(cls, svg: str) -> str | None:
        svg = re.sub(r"\shidden(?=[\s>])", ' hidden="hidden"', svg)
        try:
            root = ET.fromstring(svg)
        except ET.ParseError:
            return None

        blocked_tags = {"script", "foreignobject", "image", "iframe"}
        for parent in root.iter():
            for child in list(parent):
                if child.tag.rsplit("}", 1)[-1].lower() in blocked_tags:
                    parent.remove(child)

        for element in root.iter():
            for name, value in list(element.attrib.items()):
                local_name = name.rsplit("}", 1)[-1].lower()
                if local_name.startswith("on"):
                    del element.attrib[name]
                elif local_name == "href" and not value.startswith("#"):
                    del element.attrib[name]
                elif local_name == "style":
                    element.attrib[name] = cls._sanitize_css(value)
            if element.tag.rsplit("}", 1)[-1].lower() == "style":
                element.text = cls._sanitize_css(element.text or "")
        serialized = ET.tostring(root, encoding="unicode")
        namespace_prefix = re.match(r"<([A-Za-z0-9_]+):svg\b", serialized)
        if namespace_prefix:
            prefix = namespace_prefix.group(1)
            serialized = re.sub(
                rf"<(/?){re.escape(prefix)}:",
                r"<\1",
                serialized,
            )
            serialized = serialized.replace(f"xmlns:{prefix}=", "xmlns=")
        return serialized

    def _build_character_scene(
        self, character_id: str
    ) -> tuple[
        QGraphicsScene,
        QRectF,
        dict[str, QSvgRenderer],
        QSvgRenderer,
        QGraphicsSvgItem,
        dict[str, QGraphicsSvgItem],
    ] | None:
        profile = get_character(character_id)
        if profile.asset_folder is None:
            return None

        svg_path = ASSETS_DIR / "characters" / profile.asset_folder / "artwork.svg"
        if not svg_path.is_file():
            _LOGGER.warning("Character SVG artwork is missing: %s", svg_path)
            return None

        sanitized_svg = self._sanitize_svg(svg_path.read_text(encoding="utf-8"))
        if sanitized_svg is None:
            _LOGGER.warning("Character SVG is invalid: %s", svg_path)
            return None

        try:
            root = ET.fromstring(sanitized_svg)
        except ET.ParseError:
            _LOGGER.warning("Character SVG could not be parsed: %s", svg_path)
            return None

        parts = CHARACTER_PART_IDS[character_id]
        element_ids = {
            element.attrib["id"]
            for element in root.iter()
            if "id" in element.attrib
        }
        missing_parts = set(parts.values()) - element_ids
        missing_faces = (
            {f"face-{name}" for name in set(STATE_EXPRESSIONS.values())}
            - element_ids
        )
        if missing_parts or missing_faces:
            _LOGGER.warning(
                "Character SVG is missing elements (%s): parts=%s faces=%s",
                character_id,
                sorted(missing_parts),
                sorted(missing_faces),
            )
            return None

        svg = ET.tostring(root, encoding="utf-8")
        parts_renderer = QSvgRenderer(QByteArray(svg))
        if not parts_renderer.isValid():
            _LOGGER.warning("Qt could not render character SVG: %s", svg_path)
            return None

        renderers: dict[str, QSvgRenderer] = {}
        for expression in set(STATE_EXPRESSIONS.values()):
            expression_root = copy.deepcopy(root)
            active_face = f"face-{expression}"
            for element in expression_root.iter():
                element_id = element.attrib.get("id", "")
                if element_id in parts.values():
                    element.set("display", "none")
                elif element_id.startswith("face-"):
                    element.attrib.pop("hidden", None)
                    if element_id == active_face:
                        element.attrib.pop("display", None)
                    else:
                        element.set("display", "none")

            renderer = QSvgRenderer(
                QByteArray(ET.tostring(expression_root, encoding="utf-8")),
            )
            if not renderer.isValid():
                _LOGGER.warning(
                    "Qt could not render %s expression for %s",
                    expression,
                    character_id,
                )
                return None
            renderers[expression] = renderer

        viewbox = parts_renderer.viewBoxF()
        if viewbox.isEmpty():
            _LOGGER.warning("Character SVG has an empty viewBox: %s", svg_path)
            return None

        scene = QGraphicsScene(self)
        base_item = QGraphicsSvgItem()
        base_item.setSharedRenderer(renderers[STATE_EXPRESSIONS[self._state]])
        base_item.setZValue(0)
        scene.addItem(base_item)

        part_items: dict[str, QGraphicsSvgItem] = {}
        for role, element_id in parts.items():
            bounds = parts_renderer.boundsOnElement(element_id)
            if bounds.isEmpty():
                _LOGGER.warning(
                    "Character part has empty bounds: %s (%s)",
                    element_id,
                    character_id,
                )
                scene.clear()
                scene.deleteLater()
                return None

            item = QGraphicsSvgItem()
            item.setSharedRenderer(parts_renderer)
            item.setElementId(element_id)
            item.setPos(bounds.topLeft())
            item.setTransformOriginPoint(self._part_pivot(role, item.boundingRect()))
            is_behind_body = role.startswith(("leg_", "ear_")) or role in ("tail", "wing")
            item.setZValue(-1 if is_behind_body else 1)
            scene.addItem(item)
            part_items[role] = item

        scene.setSceneRect(viewbox)
        return scene, viewbox, renderers, parts_renderer, base_item, part_items

    @staticmethod
    def _part_pivot(role: str, bounds: QRectF) -> QPointF:
        if role.endswith("_left"):
            x = bounds.width() * 0.92
        elif role.endswith("_right"):
            x = bounds.width() * 0.08
        else:
            x = bounds.width() * 0.12
        if role.startswith("ear_"):
            y = bounds.height() * 0.88
        elif role == "tail":
            y = bounds.height() * 0.34
        elif role == "wing":
            y = bounds.height() * 0.18
        else:
            y = bounds.height() * 0.14
        return QPointF(x, y)

    def _set_character_expression(self, expression: str) -> None:
        renderer = self._character_renderers.get(expression)
        if renderer is None or self._base_svg_item is None:
            return
        self._base_svg_item.setSharedRenderer(renderer)
        self._active_expression = expression

    def _clear_character_scene(self) -> None:
        if self._character_scene is not None:
            self._character_scene.clear()
            self._character_scene.deleteLater()
        self._character_scene = None
        self._character_viewbox = QRectF()
        self._character_renderers = {}
        self._parts_renderer = None
        self._base_svg_item = None
        self._part_items = {}

    def _load_asset_gifs(self) -> None:
        if not ASSETS_DIR.exists():
            return
        for state in VALID_STATES:
            gif_path = ASSETS_DIR / f"{state}.gif"
            if gif_path.exists():
                movie = QMovie(str(gif_path))
                movie.setScaledSize(self.size())
                self._movies[state] = movie

    @property
    def state(self) -> str:
        return self._state

    def set_facing(self, direction: int) -> None:
        self._facing = 1 if direction >= 0 else -1
        self.update()

    def set_reduced_motion(self, enabled: bool) -> None:
        """Pause character movement and reset custom artwork to its neutral pose."""
        self._reduced_motion = enabled
        if enabled:
            self._anim_timer.stop()
            self._particles.clear()
            self._update_character_pose(0.0)
            self.update()
        elif self.isVisible() and not self._anim_timer.isActive():
            self._frame_clock.restart()
            self._anim_timer.start(50 if self._state in ("idle", "sleeping") else 25)

    def stop_animation(self) -> None:
        """Stop animation timer and any active GIFs."""
        self._anim_timer.stop()
        for m in self._movies.values():
            m.stop()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._reduced_motion and not self._anim_timer.isActive():
            self._frame_clock.restart()
            self._anim_timer.start(50 if self._state in ("idle", "sleeping") else 25)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._anim_timer.stop()
        super().hideEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        if self._state == "sleeping":
            self.set_state("idle")
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._eye_target_x = 0.0
        self._eye_target_y = 0.0
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        self._eye_target_x = max(-2.2, min(2.2, (pos.x() - 64.0) / 22.0))
        self._eye_target_y = max(-1.8, min(1.8, (pos.y() - 64.0) / 22.0))
        super().mouseMoveEvent(event)

    def set_state(self, state: str) -> None:
        """Change the character animation state."""
        if state not in VALID_STATES:
            state = "idle"
        if state == self._state:
            return
        self._state = state
        self._set_character_expression(STATE_EXPRESSIONS[state])
        self._tick = 0.0
        self._pop_energy = 1.0
        if self._reduced_motion:
            self._anim_timer.stop()
        elif self.isVisible():
            self._anim_timer.setInterval(50 if state in ("idle", "sleeping") else 25)
            if not self._anim_timer.isActive():
                self._anim_timer.start()

        if self._character_id != DOOM_ROBOT_ID:
            self._particles.clear()
            self._gif_label.hide()
            self._update_character_pose(0.0)
            self.update()
            return

        # Spawn celebratory or error particles on state entry
        if state in ("happy", "excited"):
            particle_count = 20 if state == "excited" else 10
            colors = ["#FFD166", "#06D6A0", "#4CC9F0", "#FACC15", "#60A5FA"]
            for _ in range(particle_count):
                self._particles.append(
                    {
                        "x": 64 + random.uniform(-22, 22),
                        "y": 52 + random.uniform(-10, 10),
                        "vx": random.uniform(-2.0, 2.0),
                        "vy": random.uniform(-3.0, -0.8),
                        "life": 1.0,
                        "color": random.choice(colors),
                    }
                )
            self._particles = self._particles[-32:]
        elif state == "error":
            for _ in range(6):
                self._particles.append(
                    {
                        "x": 64 + random.uniform(-16, 16),
                        "y": 48,
                        "vx": random.uniform(-1.4, 1.4),
                        "vy": random.uniform(-2.0, -0.6),
                        "life": 0.9,
                        "color": "#FF595E",
                    }
                )
            self._particles = self._particles[-32:]

        # Switch to GIF if available for this state
        for m in self._movies.values():
            m.stop()
        if self._character_id == DOOM_ROBOT_ID and state in self._movies:
            self._gif_label.setMovie(self._movies[state])
            self._movies[state].start()
            self._gif_label.show()
        else:
            self._gif_label.hide()

        self.update()

    def _update_character_pose(self, t: float) -> None:
        if not self._part_items:
            return
        if self._reduced_motion:
            for item in self._part_items.values():
                item.setRotation(0.0)
            return

        profile = MOTION_PROFILES[self._character_id]
        beat = t * profile.speed + profile.phase
        walking = self._state == "walking"
        lively = self._state in ("happy", "excited")
        for role, item in self._part_items.items():
            side_phase = math.pi if role.endswith("_left") else 0.0
            angle = 0.0
            if role.startswith("arm_"):
                if self._state == "waving" and role == "arm_right":
                    angle = -62.0 + math.sin(t * 8.0 + profile.phase) * 19.0
                elif self._state == "waving" and role == "arm_left":
                    angle = 8.0 + math.sin(beat * 1.4) * profile.arm * 0.35
                elif self._state == "thinking" and role == "arm_left":
                    angle = 28.0 + math.sin(beat) * 5.0
                elif walking or lively or self._state == "error":
                    multiplier = 1.45 if lively else 1.0
                    angle = profile.arm * multiplier * math.sin(
                        beat * (2.2 if walking else 1.3) + side_phase
                    )
                else:
                    angle = profile.arm * 0.12 * math.sin(beat * 0.7 + side_phase)
            elif role.startswith("leg_"):
                if walking:
                    angle = profile.leg * math.sin(beat * 2.2 + side_phase)
                elif lively:
                    angle = profile.leg * 0.24 * math.sin(beat * 2.0 + side_phase)
                else:
                    angle = profile.leg * 0.04 * math.sin(beat * 0.6 + side_phase)
            elif role == "tail":
                tail_rate = 2.3 if walking or lively else 0.8
                angle = profile.tail * math.sin(beat * tail_rate)
                if self._state == "sleeping":
                    angle *= 0.2
            elif role.startswith("ear_"):
                angle = profile.ear * math.sin(beat * (2.5 if lively else 1.2) + side_phase)
            elif role == "wing":
                angle = profile.arm * 0.7 * math.sin(beat * (2.0 if lively else 0.8))
            item.setRotation(angle)

    def _character_body_pose(self, t: float) -> tuple[float, float, float]:
        profile = MOTION_PROFILES[self._character_id]
        if self._reduced_motion:
            return 0.0, 0.0, 1.0

        beat = t * profile.speed + profile.phase
        bob = math.sin(beat) * profile.bob
        tilt = 0.0
        scale_y = 1.0
        if self._state == "walking":
            stride = math.sin(beat * 2.2)
            bob = -abs(stride) * profile.walk_bob
            tilt = stride * 4.0 * self._facing
        elif self._state == "waving":
            bob *= 1.5
            tilt = math.sin(beat * 1.5) * 2.5
        elif self._state == "thinking":
            bob *= 0.55
            tilt = math.sin(beat * 0.7) * 2.0 + 2.0
        elif self._state == "talking":
            bob *= 0.4
            scale_y += math.sin(beat * 4.0) * 0.018
        elif self._state in ("happy", "excited"):
            bounce = abs(math.sin(beat * (2.4 if self._state == "excited" else 1.8)))
            bob = -bounce * (profile.walk_bob + profile.bob)
            tilt = math.sin(beat * 2.0) * (5.0 if self._state == "excited" else 3.0)
            scale_y += bounce * 0.025
        elif self._state == "curious":
            bob *= 0.6
            tilt = -7.0 + math.sin(beat * 0.6) * 1.5
        elif self._state == "error":
            bob = 1.0
            tilt = math.sin(t * 25.0) * 4.0
        elif self._state == "sleeping":
            bob = math.sin(beat * 0.35) * profile.bob * 0.45 + 1.5
            tilt = math.sin(beat * 0.35) * 1.5
        return bob, tilt, scale_y

    def _on_tick(self) -> None:
        if not self.isVisible():
            return
        elapsed_ms = self._frame_clock.restart()
        dt = max(0.008, min(0.05, elapsed_ms / 1000.0)) if elapsed_ms > 0 else 0.033
        self._tick += dt
        if self._character_id != DOOM_ROBOT_ID:
            self._update_character_pose(self._tick)
            self.update()
            return

        # Smoothly ease face direction, hover glow, and eye cursor tracking
        target_offset = self._facing * 3.0
        self._facing_offset += (target_offset - self._facing_offset) * min(1.0, dt * 14.0)
        hover_target = 1.0 if self._hovered else 0.0
        self._hover_amount += (hover_target - self._hover_amount) * min(1.0, dt * 10.0)
        self._eye_look_x += (self._eye_target_x - self._eye_look_x) * min(1.0, dt * 12.0)
        self._eye_look_y += (self._eye_target_y - self._eye_look_y) * min(1.0, dt * 12.0)

        # Sleep Zzz particles
        if self._state == "sleeping":
            self._zzz_timer += dt
            if self._zzz_timer > 1.1:
                self._zzz_timer = 0.0
                self._particles.append(
                    {
                        "x": 86.0,
                        "y": 40.0,
                        "vx": 0.35,
                        "vy": -0.75,
                        "life": 1.0,
                        "color": "#93C5FD",
                        "text": "Z",
                    }
                )

        # Natural blinking every 3-5 seconds
        self._blink_timer += dt
        if not self._is_blinking and self._blink_timer >= self._next_blink_at:
            self._is_blinking = True
            self._blink_timer = 0.0
        elif self._is_blinking and self._blink_timer >= self._blink_length:
            self._is_blinking = False
            self._blink_timer = 0.0
            self._next_blink_at = random.uniform(2.8, 5.0)
            self._blink_length = random.uniform(0.1, 0.17)

        # Update particles
        alive = []
        decay = 0.025 * (dt / 0.016)
        for p in self._particles:
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["life"] -= decay
            if p["life"] > 0:
                alive.append(p)
        self._particles = alive

        if self._pop_energy > 0.0:
            self._pop_energy = max(0.0, self._pop_energy - dt * 5.0)

        # Walking dust puffs
        if self._state == "walking" and random.random() < 0.15:
            self._particles.append(
                {
                    "x": 64 - self._facing * 18,
                    "y": 108 + random.uniform(-3, 3),
                    "vx": -self._facing * random.uniform(0.4, 1.0),
                    "vy": random.uniform(-0.6, -0.1),
                    "life": 0.6,
                    "color": "#CBD5E1",
                }
            )

        if not self._gif_label.isVisible():
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        event.accept()
        if self._gif_label.isVisible():
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._character_scene is not None:
            bob, tilt, scale_y = self._character_body_pose(self._tick)
            painter.save()
            painter.translate(64.0, 64.0 + bob)
            painter.rotate(tilt)
            painter.scale(float(self._facing), scale_y)
            painter.translate(-64.0, -64.0)
            self._character_scene.render(
                painter,
                QRectF(0.0, 0.0, float(self.width()), float(self.height())),
                self._character_viewbox,
            )
            painter.restore()
            painter.end()
            return

        t = self._tick
        cx = 64.0
        cy = 68.0

        # State-specific motion offsets
        bob = math.sin(t * 2.8) * 2.5
        tilt = 0.0
        scale_y = 1.0

        if self._state == "walking":
            bob = -abs(math.sin(t * 9.0)) * 6.0
            tilt = math.sin(t * 9.0) * 4.5 * self._facing
        elif self._state == "waving":
            bob = math.sin(t * 5.0) * 3.0
            tilt = math.sin(t * 6.0) * 4.0
        elif self._state == "thinking":
            bob = math.sin(t * 3.5) * 3.5 - 3.0
            tilt = math.sin(t * 2.0) * 3.0
        elif self._state == "talking":
            bob = math.sin(t * 10.0) * 2.0
            scale_y = 1.0 + math.sin(t * 12.0) * 0.03
        elif self._state == "happy":
            bob = -abs(math.sin(t * 8.0)) * 11.0
            tilt = math.sin(t * 8.0) * 6.0
        elif self._state == "excited":
            bob = -abs(math.sin(t * 11.0)) * 13.0
            tilt = math.sin(t * 11.0) * 8.0
            scale_y = 1.0 + abs(math.sin(t * 11.0)) * 0.04
        elif self._state == "curious":
            bob = math.sin(t * 2.2) * 2.0 - 2.0
            tilt = math.sin(t * 1.5) * 5.0 - 7.0
        elif self._state == "error":
            cx += math.sin(t * 28.0) * 3.5
            bob = 2.0
        elif self._state == "sleeping":
            bob = math.sin(t * 1.4) * 1.8 + 2.0
            tilt = math.sin(t * 1.4) * 2.0
            scale_y = 1.0 + math.sin(t * 1.4) * 0.02

        # Aura color by state
        aura_colors = {
            "idle": QColor(59, 130, 246, 70),
            "waving": QColor(56, 189, 248, 95),
            "walking": QColor(56, 189, 248, 80),
            "thinking": QColor(96, 165, 250, 100),
            "talking": QColor(52, 211, 153, 95),
            "happy": QColor(250, 204, 21, 105),
            "excited": QColor(250, 204, 21, 120),
            "curious": QColor(34, 211, 238, 95),
            "error": QColor(248, 113, 113, 105),
            "sleeping": QColor(59, 130, 246, 45),
        }
        base_aura = QColor(aura_colors.get(self._state, QColor(59, 130, 246, 70)))
        if self._hover_amount > 0.01:
            base_aura.setAlpha(min(180, int(base_aura.alpha() + self._hover_amount * 45)))
        aura = QRadialGradient(cx, cy + bob, 48 + self._hover_amount * 5.0)
        aura.setColorAt(0.0, base_aura)
        aura.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(aura))
        painter.drawEllipse(QPointF(cx, cy + bob), 48 + self._hover_amount * 5.0, 48 + self._hover_amount * 5.0)

        # Ground shadow
        shadow_w = 28 - abs(bob) * 0.6
        painter.setBrush(QColor(15, 23, 42, 75))
        painter.drawEllipse(QPointF(cx, 112), max(12.0, shadow_w), 6.0)

        # Draw particles behind/around character
        for p in self._particles:
            c = QColor(p["color"])
            c.setAlphaF(max(0.0, min(1.0, p["life"])))
            if "text" in p:
                painter.setPen(c)
                painter.setFont(QFont("Noto Sans", int(9 + (1.0 - p["life"]) * 4), QFont.Weight.Bold))
                painter.drawText(QPointF(p["x"], p["y"]), p["text"])
                painter.setPen(Qt.PenStyle.NoPen)
            else:
                painter.setBrush(c)
                painter.drawEllipse(QPointF(p["x"], p["y"]), 3.5 * p["life"] + 1.0, 3.5 * p["life"] + 1.0)

        painter.save()
        painter.translate(cx, cy + bob)
        painter.rotate(tilt)
        pop = math.sin(self._pop_energy * math.pi) * 0.08
        painter.scale(1.0 + pop, scale_y - pop * 0.6)

        # Little feet (animated when walking)
        foot_l = math.sin(t * 9.0) * 6.0 if self._state == "walking" else 0.0
        foot_r = -foot_l
        painter.setBrush(QColor("#334155"))
        painter.setPen(QPen(QColor("#1E293B"), 1.5))
        painter.drawRoundedRect(QRectF(-16 + foot_l, 26, 12, 9), 4, 4)
        painter.drawRoundedRect(QRectF(4 + foot_r, 26, 12, 9), 4, 4)

        # Antenna
        ant_wiggle = (
            math.sin(t * 5.0) * 3.0
            if self._state in ("thinking", "happy", "excited", "curious")
            else math.sin(t * 2.0) * 1.0
        )
        painter.setPen(QPen(QColor("#94A3B8"), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(0, -28), QPointF(ant_wiggle, -41))
        tip_color = QColor("#FACC15") if self._state in ("happy", "excited") else (
            QColor("#93C5FD") if self._state in ("thinking", "curious") else (
                QColor("#F87171") if self._state == "error" else QColor("#38BDF8")
            )
        )
        # Antenna glow + tip
        glow_c = QColor(tip_color)
        glow_c.setAlpha(95)
        painter.setBrush(glow_c)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(ant_wiggle, -43), 8.5, 8.5)
        painter.setBrush(tip_color)
        painter.drawEllipse(QPointF(ant_wiggle, -43), 5.0, 5.0)

        # Main cute rounded body
        painter.setBrush(QBrush(self._body_grad))
        painter.setPen(self._body_pen)
        painter.drawRoundedRect(QRectF(-30, -28, 60, 56), 24, 24)

        # Expressive arms and hands
        self._draw_hands(painter, t)

        # Visor / Face plate
        face_shift = self._facing_offset
        painter.setBrush(QColor("#0F172A"))
        painter.setPen(QPen(QColor("#38BDF8"), 1.5))
        painter.drawRoundedRect(QRectF(-22 + face_shift, -15, 44, 28), 12, 12)
        # Subtle visor reflection
        painter.setPen(QPen(QColor(255, 255, 255, 32), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(-15 + face_shift, -11), QPointF(8 + face_shift, -11))

        # Rosy cheeks
        painter.setPen(Qt.PenStyle.NoPen)
        cheek_alpha = 140 if self._state in ("happy", "waving", "talking") else 80
        painter.setBrush(QColor(251, 146, 60, cheek_alpha))
        painter.drawEllipse(QPointF(-15.0 + face_shift, 4.0), 3.6, 2.2)
        painter.drawEllipse(QPointF(15.0 + face_shift, 4.0), 3.6, 2.2)

        # Eyes
        eye_y = -3.0
        left_x = -9.0 + face_shift
        right_x = 9.0 + face_shift

        if self._state in ("happy", "waving", "excited"):
            # Happy ^ ^ arcs
            painter.setPen(QPen(QColor("#38BDF8"), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for ex in (left_x, right_x):
                path = QPainterPath()
                path.moveTo(ex - 5, eye_y + 2)
                path.quadTo(ex, eye_y - 5, ex + 5, eye_y + 2)
                painter.drawPath(path)
        elif self._state == "error":
            # X X eyes
            painter.setPen(QPen(QColor("#F87171"), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for ex in (left_x, right_x):
                painter.drawLine(QPointF(ex - 4, eye_y - 4), QPointF(ex + 4, eye_y + 4))
                painter.drawLine(QPointF(ex + 4, eye_y - 4), QPointF(ex - 4, eye_y + 4))
        elif self._state == "sleeping" or self._is_blinking:
            painter.setPen(QPen(QColor("#38BDF8" if self._is_blinking else "#7DD3FC"), 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(left_x - 4, eye_y + 1), QPointF(left_x + 4, eye_y + 1))
            painter.drawLine(QPointF(right_x - 4, eye_y + 1), QPointF(right_x + 4, eye_y + 1))
        else:
            eye_color = QColor("#93C5FD") if self._state in ("thinking", "curious") else QColor("#38BDF8")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(eye_color)
            look_x = self._eye_look_x if self._hovered else (math.sin(t * 0.9) * 1.1 if self._state == "idle" else 0.0)
            look_y = self._eye_look_y if self._hovered else (
                -2.0 if self._state in ("thinking", "curious") else 0.0
            )
            painter.drawEllipse(QPointF(left_x + look_x, eye_y + look_y), 4.2, 5.2)
            painter.drawEllipse(QPointF(right_x + look_x, eye_y + look_y), 4.2, 5.2)
            # Eye shine
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawEllipse(QPointF(left_x + look_x - 1.2, eye_y + look_y - 1.5), 1.4, 1.4)
            painter.drawEllipse(QPointF(right_x + look_x - 1.2, eye_y + look_y - 1.5), 1.4, 1.4)

            # Subtle eyebrows
            painter.setPen(QPen(QColor("#7DD3FC"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            brow_tilt = 2.5 if self._state == "curious" else (
                1.8 if self._state == "thinking" else 0.0
            )
            painter.drawLine(QPointF(left_x - 4, eye_y - 8), QPointF(left_x + 4, eye_y - 8 - brow_tilt))
            painter.drawLine(QPointF(right_x - 4, eye_y - 8 + brow_tilt), QPointF(right_x + 4, eye_y - 8))

        # Mouth
        mouth_y = 7.0
        painter.setPen(QPen(QColor("#38BDF8"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self._state == "talking":
            mouth_h = 2.0 + abs(math.sin(t * 16.0)) * 5.0
            painter.setBrush(QColor("#38BDF8"))
            painter.drawEllipse(QPointF(face_shift, mouth_y), 5.0, mouth_h)
        elif self._state in ("happy", "waving", "excited"):
            path = QPainterPath()
            path.moveTo(face_shift - 6, mouth_y - 1)
            path.quadTo(face_shift, mouth_y + 6, face_shift + 6, mouth_y - 1)
            painter.drawPath(path)
        elif self._state == "curious":
            painter.setBrush(QColor("#38BDF8"))
            painter.drawEllipse(QPointF(face_shift, mouth_y + 1), 3.0, 4.0)
        elif self._state == "error":
            path = QPainterPath()
            path.moveTo(face_shift - 5, mouth_y + 3)
            path.quadTo(face_shift, mouth_y - 2, face_shift + 5, mouth_y + 3)
            painter.drawPath(path)
        elif self._state == "thinking":
            # Thinking dots above head
            for idx in range(3):
                dy = math.sin(t * 5.0 - idx * 0.9) * 2.5
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#E9D5FF"))
                painter.drawEllipse(QPointF(16 + idx * 8, -34 + dy), 2.5, 2.5)
        else:
            painter.drawLine(QPointF(face_shift - 4, mouth_y), QPointF(face_shift + 4, mouth_y))

        painter.restore()

    def _draw_hands(self, painter: QPainter, t: float) -> None:
        """Draw animated left and right arms/hands based on the current state."""
        arm_pen = self._arm_pen
        hand_pen = self._hand_pen
        hand_brush = self._hand_brush

        # Default resting hand positions
        lx, ly = -37.0, 10.0 + math.sin(t * 2.8) * 2.0
        rx, ry = 37.0, 10.0 + math.sin(t * 2.8 + 0.8) * 2.0

        if self._state == "waving":
            # Right hand raised high and waving back & forth!
            rx = 40.0 + math.sin(t * 11.0) * 8.0
            ry = -22.0 + math.cos(t * 11.0) * 4.0
        elif self._state == "walking":
            swing = math.sin(t * 9.0) * 8.0
            lx, ly = -36.0, 8.0 + swing
            rx, ry = 36.0, 8.0 - swing
        elif self._state in ("thinking", "curious"):
            # One hand raised near chin
            rx, ry = 20.0, 14.0 + math.sin(t * 3.0) * 1.5
        elif self._state == "talking":
            lx, ly = -38.0, 4.0 + math.sin(t * 10.0) * 5.0
            rx, ry = 38.0, 4.0 + math.cos(t * 10.0) * 5.0
        elif self._state in ("happy", "excited"):
            lx, ly = -38.0, -18.0 + math.sin(t * 8.0) * 4.0
            rx, ry = 38.0, -18.0 + math.sin(t * 8.0) * 4.0
            if self._state == "excited":
                lx -= math.sin(t * 11.0) * 3.0
                rx += math.sin(t * 11.0) * 3.0
                ly -= abs(math.sin(t * 11.0)) * 5.0
                ry -= abs(math.sin(t * 11.0)) * 5.0
        elif self._state == "error":
            lx, ly = -40.0, -6.0 + math.sin(t * 24.0) * 3.0
            rx, ry = 40.0, -6.0 - math.sin(t * 24.0) * 3.0
        elif self._state == "sleeping":
            lx, ly = -33.0, 14.0 + math.sin(t * 1.4) * 1.0
            rx, ry = 33.0, 14.0 + math.sin(t * 1.4) * 1.0

        painter.setPen(arm_pen)
        painter.drawLine(QPointF(-29, 2), QPointF(lx, ly))
        painter.drawLine(QPointF(29, 2), QPointF(rx, ry))

        painter.setPen(hand_pen)
        painter.setBrush(hand_brush)
        painter.drawEllipse(QPointF(lx, ly), 5.5, 5.5)
        painter.drawEllipse(QPointF(rx, ry), 5.5, 5.5)
