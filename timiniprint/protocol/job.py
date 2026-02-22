from __future__ import annotations

from typing import Iterator, List

from .commands import (
    blackening_cmd,
    dev_state_cmd,
    energy_cmd,
    feed_paper_cmd,
    paper_cmd,
    print_mode_cmd,
)
from .encoding import iter_line_packets
from .types import Raster


def build_print_payload(
    pixels: List[int],
    width: int,
    is_text: bool,
    speed: int,
    energy: int,
    compress: bool,
    lsb_first: bool,
    new_format: bool,
) -> bytes:
    """Build the main payload for a print job (no final feed/state)."""
    return b"".join(
        iter_print_payload(
            pixels,
            width,
            is_text,
            speed,
            energy,
            compress,
            lsb_first,
            new_format,
        )
    )


def iter_print_payload(
    pixels: List[int],
    width: int,
    is_text: bool,
    speed: int,
    energy: int,
    compress: bool,
    lsb_first: bool,
    new_format: bool,
) -> Iterator[bytes]:
    """Yield the main payload for a print job (no final feed/state)."""
    energy_packet = energy_cmd(energy, new_format)
    if energy_packet:
        yield energy_packet
    yield print_mode_cmd(is_text, new_format)
    yield feed_paper_cmd(speed, new_format)
    yield from iter_line_packets(
        pixels,
        width,
        speed,
        compress,
        lsb_first,
        new_format,
        line_feed_every=200,
    )


def build_print_payload_from_raster(
    raster: Raster,
    is_text: bool,
    speed: int,
    energy: int,
    compress: bool,
    lsb_first: bool,
    new_format: bool,
) -> bytes:
    """Build the main payload from a Raster helper object."""
    raster.validate()
    return build_print_payload(
        raster.pixels,
        raster.width,
        is_text,
        speed,
        energy,
        compress,
        lsb_first,
        new_format,
    )


def iter_print_payload_from_raster(
    raster: Raster,
    is_text: bool,
    speed: int,
    energy: int,
    compress: bool,
    lsb_first: bool,
    new_format: bool,
) -> Iterator[bytes]:
    """Yield the main payload from a Raster helper object."""
    raster.validate()
    return iter_print_payload(
        raster.pixels,
        raster.width,
        is_text,
        speed,
        energy,
        compress,
        lsb_first,
        new_format,
    )


def build_job(
    pixels: List[int],
    width: int,
    is_text: bool,
    speed: int,
    energy: int,
    blackening: int,
    compress: bool,
    lsb_first: bool,
    new_format: bool,
    feed_padding: int,
    dev_dpi: int,
) -> bytes:
    """Build a full job payload ready to send to the printer."""
    return b"".join(
        iter_job(
            pixels,
            width,
            is_text,
            speed,
            energy,
            blackening,
            compress,
            lsb_first,
            new_format,
            feed_padding,
            dev_dpi,
        )
    )


def iter_job(
    pixels: List[int],
    width: int,
    is_text: bool,
    speed: int,
    energy: int,
    blackening: int,
    compress: bool,
    lsb_first: bool,
    new_format: bool,
    feed_padding: int,
    dev_dpi: int,
) -> Iterator[bytes]:
    """Yield a full job payload ready to send to the printer."""
    yield blackening_cmd(blackening, new_format)
    yield from iter_print_payload(
        pixels,
        width,
        is_text,
        speed,
        energy,
        compress,
        lsb_first,
        new_format,
    )
    yield feed_paper_cmd(feed_padding, new_format)
    yield paper_cmd(dev_dpi, new_format)
    yield paper_cmd(dev_dpi, new_format)
    yield feed_paper_cmd(feed_padding, new_format)
    yield dev_state_cmd(new_format)


def build_job_from_raster(
    raster: Raster,
    is_text: bool,
    speed: int,
    energy: int,
    blackening: int,
    compress: bool,
    lsb_first: bool,
    new_format: bool,
    feed_padding: int,
    dev_dpi: int,
) -> bytes:
    """Build a full job payload from a Raster helper object."""
    raster.validate()
    return build_job(
        raster.pixels,
        raster.width,
        is_text,
        speed,
        energy,
        blackening,
        compress,
        lsb_first,
        new_format,
        feed_padding,
        dev_dpi,
    )


def iter_job_from_raster(
    raster: Raster,
    is_text: bool,
    speed: int,
    energy: int,
    blackening: int,
    compress: bool,
    lsb_first: bool,
    new_format: bool,
    feed_padding: int,
    dev_dpi: int,
) -> Iterator[bytes]:
    """Yield a full job payload from a Raster helper object."""
    raster.validate()
    return iter_job(
        raster.pixels,
        raster.width,
        is_text,
        speed,
        energy,
        blackening,
        compress,
        lsb_first,
        new_format,
        feed_padding,
        dev_dpi,
    )
