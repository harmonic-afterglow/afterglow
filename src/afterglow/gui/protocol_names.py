"""The name a person reads for a code's protocol, in place of its identifier.

The Device page lists the protocols a device uses and the Commands page names the one of
a captured code. Nothing here needs Qt.
"""

from ..i18n import tr


def _protocol_name(protocol, device) -> str:
    """A protocol as a person reads it: a protocol carried from Logitech's database by
    the name Logitech gave it ("NEC1 (Logitech database)"), not its identifier
    "logitech-476-379492f53de8", which said nothing on the Device page."""
    protocol = protocol or ""
    definition = ((device or {}).get("portable_protocol_definitions") or {}).get(protocol)
    if protocol.startswith("structural-"):
        return _read_from_remote(protocol, definition, device)
    if protocol.startswith("irp-") and (definition or {}).get("name"):
        return definition["name"]                    # a typed or Flipper code: "Sony20 (IRP)"
    if not protocol.startswith("logitech-"):
        return protocol
    name = ((definition or {}).get("provenance") or {}).get("source_name")
    return tr("{name} (Logitech database)", name=name) if name else tr("Logitech database")


def _read_from_remote(protocol, definition, device) -> str:
    """Codes a 900 or 1100 import read off the remote's own config: their protocol is
    rebuilt from the timings ("structural-a0bd3b0376bc"), which said nothing on the
    Device page. Named after the protocol every one of them renders back as ("NEC1 (read
    from the remote)"), or by their carrier when not all of them are one Afterglow knows."""
    from .. import ir_protocol, ir_recognise, ir_signal
    try:
        spec = ir_protocol.Protocol(definition or {})
        carrier = spec.carrier_hz
    except (ValueError, TypeError, KeyError):
        return tr("Read from the remote")
    names = set()
    catalog = ir_protocol.catalog()
    for signal in ((device or {}).get("signals") or {}).values():
        if signal.get("protocol") != protocol:
            continue
        try:
            press, _state = spec.transmission(signal.get("parameters") or {}, "press",
                                              sequence=signal.get("transmission"))
            known = ir_recognise.recognise(ir_signal.waveform(press, carrier_hz=carrier))
        except (ValueError, TypeError, KeyError):
            known = None
        if known is None:
            names = set()
            break
        names.add((catalog.get(known["protocol"]) or {}).get("name") or known["protocol"])
    if names:
        return tr("{protocols} (read from the remote)", protocols=" / ".join(sorted(names)))
    return tr("Read from the remote ({frequency} kHz)",
              frequency=round(carrier / 1000)) if carrier else tr("Read from the remote")
