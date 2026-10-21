from __future__ import annotations

import json
import tempfile
import unittest
import warnings
from pathlib import Path

from timiniprint.devices.models import PrinterModelLookupConflictError, PrinterModelRegistry

BASE_MODEL = {
    "model_no": "A200",
    "model": 0,
    "size": 8,
    "paper_size": 1648,
    "print_size": 1664,
    "one_length": 8,
    "head_name": "A200-",
    "can_change_mtu": True,
    "dev_dpi": 200,
    "img_print_speed": 20,
    "text_print_speed": 30,
    "img_mtu": 183,
    "new_compress": False,
    "paper_num": 2,
    "interval_ms": 4,
    "thin_energy": 10500,
    "moderation_energy": 12000,
    "deepen_energy": 12500,
    "text_energy": 12000,
    "has_id": True,
    "use_spp": True,
    "new_format": False,
    "can_print_label": False,
    "label_value": "0",
    "back_paper_num": 0,
    "a4xii": True,
    "add_mor_pix": False,
}


def make_model(model_no: str, head_name: str, **overrides: object) -> dict:
    model = dict(BASE_MODEL)
    model["model_no"] = model_no
    model["head_name"] = head_name
    model.update(overrides)
    return model


class PrinterModelRegistryIntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        PrinterModelRegistry._cache.clear()
        self.addCleanup(PrinterModelRegistry._cache.clear)

    def _load_registry(self, models: list[dict]) -> tuple[PrinterModelRegistry, list[str]]:
        models_path = Path(self._tmp.name) / "printer_models.json"
        models_path.write_text(json.dumps(models), encoding="utf-8")
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            registry = PrinterModelRegistry.load(models_path)
        return registry, [str(item.message) for item in captured]

    def test_duplicate_model_no_uses_first_entry_deterministically(self) -> None:
        registry, warning_messages = self._load_registry(
            [
                make_model("A1", "A1-"),
                make_model("A1", "A1-ALT"),
                make_model("B1", "B1-"),
            ]
        )

        model = registry.get("A1")
        self.assertIsNotNone(model)
        self.assertEqual(model.head_name, "A1-")
        self.assertTrue(any("duplicate model_no" in message and "a1" in message.lower() for message in warning_messages))

    def test_ambiguous_duplicate_model_no_raises_conflict_error(self) -> None:
        registry, _ = self._load_registry(
            [
                make_model("A1", "A1-", interval_ms=4),
                make_model("A1", "A1-ALT", interval_ms=9),
            ]
        )

        with self.assertRaises(PrinterModelLookupConflictError) as error:
            registry.get("A1")

        message = str(error.exception)
        self.assertIn("Ambiguous model_no", message)
        self.assertIn("A1-ALT", message)
        self.assertIn("interval_ms=4", message)
        self.assertIn("interval_ms=9", message)

    def test_head_name_collision_raises_for_lookup_and_detection(self) -> None:
        registry, _ = self._load_registry(
            [
                make_model("A1", "COLLIDE-", print_size=384),
                make_model("B1", "COLLIDE-", print_size=576),
            ]
        )

        with self.assertRaises(PrinterModelLookupConflictError):
            registry.get_by_head_name("COLLIDE-")
        with self.assertRaises(PrinterModelLookupConflictError):
            registry.detect_with_origin("COLLIDE-DEVICE")

    def test_exact_case_lookup_resolves_casefold_conflict(self) -> None:
        registry, _ = self._load_registry(
            [
                make_model("X6H", "X6H-", interval_ms=4),
                make_model("X6h", "X6h-", interval_ms=9),
            ]
        )

        exact = registry.get("X6h")
        self.assertIsNotNone(exact)
        self.assertEqual(exact.head_name, "X6h-")

        with self.assertRaises(PrinterModelLookupConflictError):
            registry.get("x6h")

    def test_detection_uses_exact_case_for_case_variant_head_names(self) -> None:
        registry, _ = self._load_registry(
            [
                make_model("X6H", "X6H-", interval_ms=4),
                make_model("X6h", "X6h-", interval_ms=9),
            ]
        )

        self.assertEqual(registry.detect_with_origin("X6h-AF97").model.model_no, "X6h")
        self.assertEqual(registry.detect_with_origin("X6H-0A1B").model.model_no, "X6H")
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            self.assertIsNone(registry.detect_from_device_name("x6h-0000"))
        self.assertTrue(any("Ambiguous head_name" in str(item.message) for item in captured))

    def test_bundled_registry_detects_x6h_variants(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            registry = PrinterModelRegistry.load()

        self.assertEqual(registry.detect_from_device_name("X6h-AF97").model_no, "X6h")
        self.assertEqual(registry.detect_from_device_name("X6H-0A1B").model_no, "X6H")

    def test_detect_from_device_name_returns_none_on_ambiguous_match(self) -> None:
        registry, _ = self._load_registry(
            [
                make_model("A1", "COLLIDE-", print_size=384),
                make_model("B1", "COLLIDE-", print_size=576),
            ]
        )

        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            model = registry.detect_from_device_name("COLLIDE-DEVICE")

        self.assertIsNone(model)
        self.assertTrue(any("Ambiguous head_name" in str(item.message) for item in captured))


if __name__ == "__main__":
    unittest.main()
