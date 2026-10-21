from __future__ import annotations

import json
import re
import warnings
from dataclasses import dataclass, field, fields
from enum import Enum
from pathlib import Path
from typing import Dict, Iterable, Optional, List, Tuple

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "printer_models.json"
ALIAS_PATH = DATA_PATH.with_name("printer_model_aliases.json")

class PrinterModelAliasNormalizer:
    _whitespace_re = re.compile(r"\s+")
    _non_hex_re = re.compile(r"[^0-9A-F]")

    @classmethod
    def normalize_alias_name(cls, value: str) -> str:
        return cls._whitespace_re.sub("", value).upper()

    @classmethod
    def normalize_mac_candidate(cls, value: str) -> str:
        return cls._non_hex_re.sub("", value.upper())


class PrinterModelMatchSource(Enum):
    HEAD_NAME = "head_name"
    MODEL_NO = "model_no"
    ALIAS = "alias"


class PrinterModelAliasKind(Enum):
    HEAD_NAME = "head_name"
    MAC = "mac"


class PrinterModelLookupConflictError(RuntimeError):
    """Raised when a model lookup maps to conflicting model entries."""


@dataclass(frozen=True)
class PrinterModel:
    model_no: str
    model: int
    size: int
    paper_size: int
    print_size: int
    one_length: int
    head_name: str
    can_change_mtu: bool
    dev_dpi: int
    img_print_speed: int
    text_print_speed: int
    img_mtu: int
    new_compress: bool
    paper_num: int
    interval_ms: int
    thin_energy: int
    moderation_energy: int
    deepen_energy: int
    text_energy: int
    has_id: bool
    use_spp: bool
    new_format: bool
    can_print_label: bool
    label_value: str
    back_paper_num: int
    a4xii: bool = False
    add_mor_pix: Optional[bool] = None

    @property
    def width(self) -> int:
        return self.print_size


@dataclass(frozen=True)
class PrinterModelMatch:
    model: PrinterModel
    source: PrinterModelMatchSource
    alias_kind: Optional[PrinterModelAliasKind] = None

    @property
    def used_alias(self) -> bool:
        return self.source is PrinterModelMatchSource.ALIAS


@dataclass(frozen=True)
class PrinterModelAliasMatch:
    target_head_name: str
    kind: PrinterModelAliasKind


@dataclass(frozen=True)
class PrinterModelHeadAlias:
    prefixes: List[str]
    map_model_head_name: str
    _normalized_prefixes: Tuple[str, ...] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        normalized = tuple(
            PrinterModelAliasNormalizer.normalize_alias_name(prefix) for prefix in self.prefixes
        )
        object.__setattr__(self, "_normalized_prefixes", normalized)

    def match_length(self, normalized_name: str) -> int:
        longest = 0
        for prefix in self._normalized_prefixes:
            if normalized_name.startswith(prefix):
                longest = max(longest, len(prefix))
        return longest


@dataclass(frozen=True)
class PrinterModelMacAlias:
    suffixes: List[str]
    map_model_head_name: str
    _normalized_suffixes: Tuple[str, ...] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        normalized = tuple(suffix.upper() for suffix in self.suffixes)
        object.__setattr__(self, "_normalized_suffixes", normalized)

    def matches(self, address: Optional[str]) -> bool:
        if not address:
            return False
        candidates = [address.strip().upper()]
        normalized = PrinterModelAliasNormalizer.normalize_mac_candidate(address)
        if normalized and normalized not in candidates:
            candidates.append(normalized)
        for suffix in self._normalized_suffixes:
            for candidate in candidates:
                if candidate.endswith(suffix):
                    return True
        return False


class PrinterModelAliasRegistry:
    def __init__(
        self,
        head_aliases: Iterable[PrinterModelHeadAlias],
        mac_aliases: Iterable[PrinterModelMacAlias],
    ) -> None:
        self._head_aliases = list(head_aliases)
        self._mac_aliases = list(mac_aliases)

    @classmethod
    def load(cls, path: Path) -> "PrinterModelAliasRegistry":
        if not path.exists():
            return cls([], [])
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("Alias file must contain a JSON list")
        head_aliases, mac_aliases = cls._parse(raw)
        return cls(head_aliases, mac_aliases)

    @staticmethod
    def _parse(
        raw: List[object],
    ) -> Tuple[List[PrinterModelHeadAlias], List[PrinterModelMacAlias]]:
        head_aliases: List[PrinterModelHeadAlias] = []
        mac_aliases: List[PrinterModelMacAlias] = []
        for entry in raw:
            if not isinstance(entry, dict):
                raise ValueError("Alias entries must be JSON objects")
            if "head_name" in entry:
                head_name = entry.get("head_name") or {}
                if not isinstance(head_name, dict):
                    raise ValueError("Alias head_name must be a JSON object")
                prefixes = head_name.get("prefixes")
                if prefixes is None:
                    prefix = head_name.get("prefix")
                    if not prefix:
                        raise ValueError("Alias head_name missing prefix")
                    prefixes = [prefix]
                map_model_head_name = entry.get("map_model_head_name") or head_name.get(
                    "map_model_head_name"
                )
                if not map_model_head_name:
                    raise ValueError("Alias entry missing map_model_head_name")
                head_aliases.append(
                    PrinterModelHeadAlias(
                        prefixes=list(prefixes),
                        map_model_head_name=map_model_head_name,
                    )
                )
                continue
            if "mac" in entry:
                mac_entry = entry.get("mac") or {}
                if not isinstance(mac_entry, dict):
                    raise ValueError("Alias mac must be a JSON object")
                suffixes = mac_entry.get("suffixes")
                if suffixes is None:
                    suffix = mac_entry.get("suffix")
                    if not suffix:
                        raise ValueError("Alias mac missing suffix")
                    suffixes = [suffix]
                map_model_head_name = entry.get("map_model_head_name") or mac_entry.get(
                    "map_model_head_name"
                )
                if not map_model_head_name:
                    raise ValueError("Alias entry missing map_model_head_name")
                mac_aliases.append(
                    PrinterModelMacAlias(
                        suffixes=list(suffixes),
                        map_model_head_name=map_model_head_name,
                    )
                )
                continue
            raise ValueError("Alias entry must include head_name or mac")
        return head_aliases, mac_aliases

    def resolve(self, name: str, address: Optional[str]) -> Optional[PrinterModelAliasMatch]:
        if not name or not self._head_aliases:
            return None
        normalized_name = PrinterModelAliasNormalizer.normalize_alias_name(name)
        match = None
        match_prefix_len = 0
        for alias in self._head_aliases:
            prefix_len = alias.match_length(normalized_name)
            if prefix_len > match_prefix_len:
                match = alias
                match_prefix_len = prefix_len
        if not match:
            return None
        target = match.map_model_head_name
        match_kind = PrinterModelAliasKind.HEAD_NAME
        for mac_alias in self._mac_aliases:
            if mac_alias.matches(address):
                target = mac_alias.map_model_head_name
                match_kind = PrinterModelAliasKind.MAC
                break
        return PrinterModelAliasMatch(target_head_name=target, kind=match_kind)


class PrinterModelRegistry:
    _cache: Dict[Tuple[Path, Path], "PrinterModelRegistry"] = {}
    _PROFILE_FIELDS = tuple(
        field_info.name
        for field_info in fields(PrinterModel)
        if field_info.name not in {"model_no", "head_name"}
    )

    def __init__(self, models: Iterable[PrinterModel], alias_registry: PrinterModelAliasRegistry) -> None:
        self._models = list(models)
        self._aliases = alias_registry
        self._model_positions = {id(model): index for index, model in enumerate(self._models)}
        self._models_by_model_no_exact = self._build_exact_index(self._models, "model_no")
        self._models_by_head_name_exact = self._build_exact_index(self._models, "head_name")
        self._models_by_model_no = self._build_index(self._models, "model_no")
        self._models_by_head_name = self._build_index(self._models, "head_name")
        self._duplicate_model_no = self._extract_duplicates(self._models_by_model_no)
        self._duplicate_head_name = self._extract_duplicates(self._models_by_head_name)
        self._ambiguous_model_no = self._extract_ambiguous_groups(self._duplicate_model_no)
        self._ambiguous_head_name = self._extract_ambiguous_groups(self._duplicate_head_name)
        self._warn_on_duplicates("model_no", self._duplicate_model_no, self._ambiguous_model_no)
        self._warn_on_duplicates("head_name", self._duplicate_head_name, self._ambiguous_head_name)

    @classmethod
    def load(cls, path: Path = DATA_PATH) -> "PrinterModelRegistry":
        alias_path = path.with_name(ALIAS_PATH.name)
        key = (path.resolve(), alias_path.resolve())
        cached = cls._cache.get(key)
        if cached:
            return cached
        raw = json.loads(path.read_text(encoding="utf-8"))
        models = [PrinterModel(**item) for item in raw]
        alias_registry = PrinterModelAliasRegistry.load(alias_path)
        registry = cls(models, alias_registry)
        cls._cache[key] = registry
        return registry

    @property
    def models(self) -> List[PrinterModel]:
        return list(self._models)

    def get(self, model_no: str) -> Optional[PrinterModel]:
        if not model_no:
            return None
        exact = self._lookup_exact_key(
            key_name="model_no",
            requested_value=model_no,
            key=model_no.strip(),
            index=self._models_by_model_no_exact,
        )
        if exact:
            return exact
        return self._lookup_key(
            key_name="model_no",
            requested_value=model_no,
            key=self._normalize_lookup_key(model_no),
            index=self._models_by_model_no,
            ambiguous=self._ambiguous_model_no,
        )

    def get_by_head_name(self, head_name: str) -> Optional[PrinterModel]:
        if not head_name:
            return None
        exact_key = head_name.strip()
        by_head_exact = self._lookup_exact_key(
            key_name="head_name",
            requested_value=head_name,
            key=exact_key,
            index=self._models_by_head_name_exact,
        )
        if by_head_exact:
            return by_head_exact
        by_model_exact = self._lookup_exact_key(
            key_name="model_no",
            requested_value=head_name,
            key=exact_key,
            index=self._models_by_model_no_exact,
        )
        if by_model_exact:
            return by_model_exact
        target = self._normalize_lookup_key(head_name)
        by_head_name = self._lookup_key(
            key_name="head_name",
            requested_value=head_name,
            key=target,
            index=self._models_by_head_name,
            ambiguous=self._ambiguous_head_name,
        )
        if by_head_name:
            return by_head_name
        return self._lookup_key(
            key_name="model_no",
            requested_value=head_name,
            key=target,
            index=self._models_by_model_no,
            ambiguous=self._ambiguous_model_no,
        )

    def detect_from_device_name(self, name: str, address: Optional[str] = None) -> Optional[PrinterModel]:
        try:
            match = self.detect_with_origin(name, address)
        except PrinterModelLookupConflictError as exc:
            warnings.warn(str(exc), RuntimeWarning, stacklevel=2)
            return None
        if not match:
            return None
        return match.model

    def detect_with_origin(self, name: str, address: Optional[str] = None) -> Optional[PrinterModelMatch]:
        if not name:
            return None
        name_lower = name.lower().strip()
        head_name_key = self._best_prefix_key(name_lower, self._models_by_head_name)
        if head_name_key is not None:
            model = self._lookup_detected_key(
                key_name="head_name",
                device_name=name,
                key=head_name_key,
                index=self._models_by_head_name,
                ambiguous=self._ambiguous_head_name,
            )
            if model:
                return PrinterModelMatch(model=model, source=PrinterModelMatchSource.HEAD_NAME)
        model_no_key = self._best_prefix_key(name_lower, self._models_by_model_no)
        if model_no_key is not None:
            model = self._lookup_detected_key(
                key_name="model_no",
                device_name=name,
                key=model_no_key,
                index=self._models_by_model_no,
                ambiguous=self._ambiguous_model_no,
            )
            if model:
                return PrinterModelMatch(model=model, source=PrinterModelMatchSource.MODEL_NO)
        return self._detect_from_alias(name, address)

    def _lookup_detected_key(
        self,
        key_name: str,
        device_name: str,
        key: str,
        index: Dict[str, List[PrinterModel]],
        ambiguous: Dict[str, List[PrinterModel]],
    ) -> Optional[PrinterModel]:
        if key in ambiguous:
            # Case variants such as "X6H-" and "X6h-" are distinct printers with their
            # own profiles: the exact-case prefix of the advertised name selects one.
            stripped_name = device_name.strip()
            exact = [
                model
                for model in index[key]
                if stripped_name.startswith((getattr(model, key_name, "") or "").strip())
            ]
            if exact and not self._entries_are_ambiguous(exact):
                return exact[0]
        return self._lookup_key(
            key_name=key_name,
            requested_value=device_name,
            key=key,
            index=index,
            ambiguous=ambiguous,
        )

    def _detect_from_alias(self, name: str, address: Optional[str]) -> Optional[PrinterModelMatch]:
        alias_match = self._aliases.resolve(name, address)
        if not alias_match:
            return None
        model = self.get_by_head_name(alias_match.target_head_name)
        if not model:
            return None
        return PrinterModelMatch(
            model=model,
            source=PrinterModelMatchSource.ALIAS,
            alias_kind=alias_match.kind,
        )

    @staticmethod
    def _normalize_lookup_key(value: str) -> str:
        return value.strip().lower()

    @classmethod
    def _build_index(
        cls,
        models: Iterable[PrinterModel],
        attr_name: str,
    ) -> Dict[str, List[PrinterModel]]:
        index: Dict[str, List[PrinterModel]] = {}
        for model in models:
            value = getattr(model, attr_name, "")
            normalized = cls._normalize_lookup_key(value)
            if not normalized:
                continue
            index.setdefault(normalized, []).append(model)
        return index

    @staticmethod
    def _build_exact_index(
        models: Iterable[PrinterModel],
        attr_name: str,
    ) -> Dict[str, List[PrinterModel]]:
        index: Dict[str, List[PrinterModel]] = {}
        for model in models:
            value = (getattr(model, attr_name, "") or "").strip()
            if not value:
                continue
            index.setdefault(value, []).append(model)
        return index

    @staticmethod
    def _extract_duplicates(index: Dict[str, List[PrinterModel]]) -> Dict[str, List[PrinterModel]]:
        return {key: entries for key, entries in index.items() if len(entries) > 1}

    @classmethod
    def _profile_signature(cls, model: PrinterModel) -> Tuple[object, ...]:
        return tuple(getattr(model, field_name) for field_name in cls._PROFILE_FIELDS)

    @classmethod
    def _extract_ambiguous_groups(
        cls,
        duplicates: Dict[str, List[PrinterModel]],
    ) -> Dict[str, List[PrinterModel]]:
        ambiguous: Dict[str, List[PrinterModel]] = {}
        for key, entries in duplicates.items():
            signatures = {cls._profile_signature(model) for model in entries}
            if len(signatures) > 1:
                ambiguous[key] = entries
        return ambiguous

    def _warn_on_duplicates(
        self,
        key_name: str,
        duplicates: Dict[str, List[PrinterModel]],
        ambiguous: Dict[str, List[PrinterModel]],
    ) -> None:
        if not duplicates:
            return
        lines = [f"Detected duplicate {key_name} entries in printer model registry."]
        for key, entries in duplicates.items():
            resolution = (
                "case-insensitive lookup for this key is blocked (conflicting profiles); "
                "exact-case lookup still works when unique"
                if key in ambiguous
                else "first entry is used deterministically"
            )
            lines.append(
                f"- {key_name} '{key}': {self._format_conflict_entries(entries)} -> {resolution}"
            )
        warnings.warn("\n".join(lines), RuntimeWarning, stacklevel=3)

    @classmethod
    def _entries_are_ambiguous(cls, entries: List[PrinterModel]) -> bool:
        signatures = {cls._profile_signature(model) for model in entries}
        return len(signatures) > 1

    def _lookup_exact_key(
        self,
        key_name: str,
        requested_value: str,
        key: str,
        index: Dict[str, List[PrinterModel]],
    ) -> Optional[PrinterModel]:
        if not key:
            return None
        entries = index.get(key)
        if not entries:
            return None
        if len(entries) > 1 and self._entries_are_ambiguous(entries):
            raise PrinterModelLookupConflictError(
                f"Ambiguous {key_name} '{requested_value}'. Conflicting entries: "
                f"{self._format_conflict_entries(entries)}."
            )
        return entries[0]

    def _lookup_key(
        self,
        key_name: str,
        requested_value: str,
        key: str,
        index: Dict[str, List[PrinterModel]],
        ambiguous: Dict[str, List[PrinterModel]],
    ) -> Optional[PrinterModel]:
        if not key:
            return None
        entries = index.get(key)
        if not entries:
            return None
        if key in ambiguous:
            raise PrinterModelLookupConflictError(
                f"Ambiguous {key_name} '{requested_value}'. Conflicting entries: "
                f"{self._format_conflict_entries(entries)}."
            )
        return entries[0]

    @staticmethod
    def _best_prefix_key(name_lower: str, index: Dict[str, List[PrinterModel]]) -> Optional[str]:
        best_match: Optional[str] = None
        best_length = 0
        for key in index:
            if name_lower.startswith(key) and len(key) > best_length:
                best_match = key
                best_length = len(key)
        return best_match

    def _format_conflict_entries(self, entries: List[PrinterModel]) -> str:
        parts = []
        for model in entries:
            position = self._model_positions.get(id(model), -1)
            parts.append(
                f"#{position} model_no='{model.model_no.strip()}' head_name='{model.head_name.strip()}' "
                f"print_size={model.print_size} dpi={model.dev_dpi} img_mtu={model.img_mtu} interval_ms={model.interval_ms}"
            )
        return "; ".join(parts)
